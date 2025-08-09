import hashlib
import json
import os
import re
import sys
from pathlib import Path
import tempfile

from dotenv import load_dotenv
from langchain.prompts import SystemMessagePromptTemplate, ChatPromptTemplate, HumanMessagePromptTemplate
from langchain_ollama import ChatOllama
from langchain.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field
from typing import Optional, Literal

from unstract.llmwhisperer import LLMWhispererClientV2
from unstract.llmwhisperer.client_v2 import LLMWhispererClientException


# =========================
# SCHEMA (theo yêu cầu)
# =========================
class ContractExtraction(BaseModel):
    SupplierName: str = Field(description="The full name of the service provider.")
    OrderID: Optional[str] = Field(description="Customer's Order ID (if available)")
    AccountNumber: Optional[str] = Field(description="Customer's Account Number or ID (if available)")
    ContractID: Optional[str] = Field(description="Customer's Contract number or ID (if available)")
    CustomerServiceAddress: Optional[str] = Field(description="Customer's address")
    Product: Optional[
        Literal[
            "Telecom (internet, voice, etc)",
            "Mobile Wireless",
            "Software",
            "Hardware",
            "Data Center",
            "Equipment Services",
            "Professional Services",
            "Other",
            None,
        ]
    ] = Field(description="Type of Product (ie, Hardware, Software, etc)")
    ServiceName: str = Field(description="Name of the Product or Service")
    ServiceDescription: Optional[str] = Field(description="More detail description of what the service is")
    Quantity: Optional[int] = Field(description="Number of units of the product or service")
    BillingPlanType: Optional[
        Literal["Annual", "Monthly", "Quarterly", "Bi-weekly", "One Time", None]
    ] = Field(description="Billing Type")
    ContractTermMonths: int = Field(description="Contract Term Length shown in number of Months")
    MRCMonthlyCharge: Optional[float] = Field(description="Monthly Recurring Charge fee (if applicable)")
    NRCOneTimeCharge: Optional[float] = Field(description="Non-Recurring Charge fee (is also called One Time Fee or Installation Charge, etc)")
    AnnualCharge: Optional[float] = Field(description="The Annual fee of the service (in $)")
    ContractValue: float = Field(description="Total contract value in dollar amount.")
    ContractSignedDate: str = Field(description="Date the contract was signed")
    ContractStartDate: str = Field(description="The Contract Start Date (sometime different than the signature date)")
    ContractEndDate: str = Field(description="Contract End Date (sometimes it's not listed, but can be calculated based on The Contract Date + the Contract Term length to determine the End Date)")
    NoticePeriodDays: int = Field(description="This is the contract notice period in days")
    AutoRenew: Optional[Literal["Yes", "No", None]] = Field(description="Is there an Auto-Renew language (Yes or No)")
    KeyContractTermLanguage: Optional[str] = Field(description="Key language regarding the contract Term or Termination")


# =========================
# OCR via LLMWhisperer
# =========================
def make_llm_whisperer_call(file_path: str) -> str:
    print(f"Processing file:{file_path}...")
    client = LLMWhispererClientV2()
    try:
        result = client.whisper(
            file_path=file_path,
            wait_for_completion=True,
            wait_timeout=200
        )
        # V2 sync: text trong result["extraction"]["result_text"]
        return result["extraction"]["result_text"]
    except LLMWhispererClientException as e:
        error_exit(f"OCR failed: {e.message} (status {e.status_code})")


# =========================
# Cache theo fingerprint PDF
# =========================
def generate_cache_file_name(file_path: str) -> str:
    if os.path.getsize(file_path) < 4096:
        error_exit("File too small to process.")
    with open(file_path, "rb") as f:
        first_block = f.read(4096)
        f.seek(-4096, os.SEEK_END)
        last_block = f.read(4096)

    first_md5_hash = hashlib.md5(first_block).hexdigest()
    last_md5_hash = hashlib.md5(last_block).hexdigest()
    cache_dir = tempfile.gettempdir()  # đúng cho mọi OS
    return os.path.join(cache_dir, f"{first_md5_hash}_{last_md5_hash}.txt")


def is_file_cached(file_path: str) -> bool:
    cache_file_name = generate_cache_file_name(file_path)
    return Path(cache_file_name).is_file()


def extract_text(file_path: str) -> str:
    if is_file_cached(file_path):
        print(f"Info: File {file_path} is already cached.")
        cache_file_name = generate_cache_file_name(file_path)
        with open(cache_file_name, "r", encoding="utf-8") as f:
            return f.read()
    else:
        data = make_llm_whisperer_call(file_path)
        cache_file_name = generate_cache_file_name(file_path)
        with open(cache_file_name, "w", encoding="utf-8") as f:
            f.write(data)
        return data


# =========================
# Utils
# =========================
def error_exit(error_message: str):
    print(error_message)
    sys.exit(1)


def show_usage_and_exit():
    error_exit("Please pass name of directory or file to process.")


def enumerate_pdf_files(file_path: str) -> list[str]:
    files_to_process = []
    if os.path.isfile(file_path):
        if os.path.splitext(file_path)[1][1:].strip().lower() == 'pdf':
            files_to_process.append(file_path)
    elif os.path.isdir(file_path):
        files = os.listdir(file_path)
        for file_name in files:
            full_file_path = os.path.join(file_path, file_name)
            if os.path.isfile(full_file_path):
                if os.path.splitext(file_name)[1][1:].strip().lower() == 'pdf':
                    files_to_process.append(full_file_path)
    else:
        error_exit(f"Error. {file_path} should be a file or a directory.")
    return files_to_process


def _strip_code_fences(s: str) -> str:
    # Loại ```json ... ``` hoặc ``` ... ```
    s = s.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


def _coerce_money_to_number(d: dict, keys: list[str]):
    # Hậu xử lý nhẹ: "$1,234.56" -> 1234.56 (nếu có)
    for k in keys:
        if k in d and isinstance(d[k], str) and d[k] is not None:
            cleaned = re.sub(r"[$,]", "", d[k]).strip()
            try:
                d[k] = float(cleaned)
            except Exception:
                pass


# =========================
# Gọi LLM để trích theo schema
# =========================
def extract_values_from_file(raw_file_data: str) -> str:
    preamble = (
        "\nYou are extracting structured contract metadata. Use ONLY the provided context. "
        "Fill every field in the schema; return null when truly not stated. "
        "Return numbers as plain numbers (no commas or currency symbols). "
        "Keep dates as strings exactly as shown. Do not add extra keys.\n"
    )
    postamble = "Do not include any explanation. Return ONLY a valid JSON object for the schema."

    system_message_prompt = SystemMessagePromptTemplate.from_template("{preamble}")
    human_message_prompt = HumanMessagePromptTemplate.from_template(
        "{format_instructions}\n{raw_file_data}\n{postamble}"
    )

    parser = PydanticOutputParser(pydantic_object=ContractExtraction)
    print(parser.get_format_instructions())

    chat_prompt = ChatPromptTemplate.from_messages([system_message_prompt, human_message_prompt])
    messages = chat_prompt.format_messages(
        preamble=preamble,
        format_instructions=parser.get_format_instructions(),
        raw_file_data=raw_file_data,
        postamble=postamble
    )

    model = ChatOllama(
        model="llama3.2",
        temperature=0,
        # Nếu cần context lớn hơn, có thể thêm num_ctx (tùy model Ollama hỗ trợ):
        # num_ctx=8192,
    )

    print("Querying model...")
    result = model.invoke(messages)  # Chat model: nhận list[BaseMessage] OK
    raw = result.content
    print("Response from model:")
    print(raw)

    # Làm sạch + validate Pydantic
    raw = _strip_code_fences(raw)
    try:
        # nếu model trả thêm text linh tinh, cố gắng tìm JSON object
        m = re.search(r"\{.*\}\s*$", raw, flags=re.DOTALL)
        if m:
            raw = m.group(0)

        # validate & chuẩn hóa bằng Pydantic
        obj = ContractExtraction.model_validate_json(raw).model_dump()

        # hậu xử lý số tiền
        _coerce_money_to_number(
            obj,
            ["MRCMonthlyCharge", "NRCOneTimeCharge", "AnnualCharge", "ContractValue"]
        )

        # Trả JSON pretty
        return json.dumps(obj, ensure_ascii=False, indent=2)
    except Exception as e:
        print("WARNING: Could not validate JSON with schema. Returning raw model output.")
        print("Validation error:", e)
        return raw


# =========================
# Orchestration
# =========================
def process_pdf_files(file_list: list[str]):
    for file_path in file_list:
        raw_file_data = extract_text(file_path)
        print(f"Extracted text for file {file_path}:\n{raw_file_data}")
        extracted_json = extract_values_from_file(raw_file_data)
        json_file_path = f"{file_path}.json"
        with open(json_file_path, "w", encoding="utf-8") as f:
            f.write(extracted_json)
        print(f"Wrote: {json_file_path}")


def main():
    load_dotenv()
    if len(sys.argv) < 2:
        show_usage_and_exit()

    print(f"Processing path {sys.argv[1]}...")
    file_list = enumerate_pdf_files(sys.argv[1])
    if not file_list:
        error_exit("No PDF files found.")
    print(f"Processing {len(file_list)} files...")
    print(f"Processing first file: {file_list[0]}...")
    process_pdf_files(file_list)


if __name__ == '__main__':
    main()
