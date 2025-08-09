import hashlib
import json
import os
import re
import sys
from pathlib import Path
import tempfile

from dotenv import load_dotenv
from langchain.prompts import SystemMessagePromptTemplate, ChatPromptTemplate, HumanMessagePromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field
from typing import Optional, Literal

from unstract.llmwhisperer import LLMWhispererClientV2
from unstract.llmwhisperer.client_v2 import LLMWhispererClientException

class ContractExtraction(BaseModel):
    SupplierName: str = Field(description="The full name of the service provider.")
    OrderID: Optional[str] = Field(description="Customer's Order ID (if available)")
    AccountNumber: Optional[str] = Field(description="Customer's Account Number or ID (if available)")
    ContractID: Optional[str] = Field(description="Customer's Contract number or ID (if available)")
    CustomerServiceAddress: Optional[str] = Field(description="Customer's address")
    Product: Optional[Literal["Telecom (internet, voice, etc)", "Mobile Wireless", "Software", "Hardware", "Data Center", "Equipment Services", "Professional Services", "Other", None]] = Field(description="Type of Product (ie, Hardware, Software, etc)")
    ServiceName: str = Field(description="Name of the Product or Service")
    ServiceDescription: Optional[str] = Field(description="More detail description of what the service is")
    Quantity: Optional[int] = Field(description="Number of units of the product or service")
    BillingPlanType: Optional[Literal["Annual", "Monthly", "Quarterly", "Bi-weekly", "One Time", None]] = Field(description="Billing Type")
    ContractTermMonths: int = Field(description="Contract Term Length shown in number of Months")
    MRCMonthlyCharge: Optional[float] = Field(description="Monthly Recurring Charge fee (if applicable)")
    NRCOneTimeCharge: Optional[float] = Field(description="Non-Recurring Charge fee (is also called One Time Fee or Installation Charge, etc)")
    AnnualCharge: Optional[float] = Field(description="The Annual fee of the service (in $)")
    ContractValue: float = Field(description="Total contract value in dollar amount.")
    ContractSignedDate: str = Field(description="Date the contract was signed")
    ContractStartDate: str = Field(description="The Contract Start Date (sometime different than the signature date)")
    ContractEndDate: str = Field(description="Contract End Date")
    NoticePeriodDays: int = Field(description="This is the contract notice period in days")
    AutoRenew: Optional[Literal["Yes", "No", None]] = Field(description="Is there an Auto-Renew language (Yes or No)")
    KeyContractTermLanguage: Optional[str] = Field(description="Key language regarding the contract Term or Termination")

def make_llm_whisperer_call(file_path: str) -> str:
    print(f"Processing file:{file_path}...")
    client = LLMWhispererClientV2()
    try:
        result = client.whisper(file_path=file_path, wait_for_completion=True, wait_timeout=200)
        return result["extraction"]["result_text"]
    except LLMWhispererClientException as e:
        error_exit(f"OCR failed: {e.message} (status {e.status_code})")

def generate_cache_file_name(file_path: str) -> str:
    if os.path.getsize(file_path) < 4096:
        error_exit("File too small to process.")
    with open(file_path, "rb") as f:
        first_block = f.read(4096)
        f.seek(-4096, os.SEEK_END)
        last_block = f.read(4096)
    first_md5 = hashlib.md5(first_block).hexdigest()
    last_md5 = hashlib.md5(last_block).hexdigest()
    return os.path.join(tempfile.gettempdir(), f"{first_md5}_{last_md5}.txt")

def is_file_cached(file_path: str) -> bool:
    return Path(generate_cache_file_name(file_path)).is_file()

def extract_text(file_path: str) -> str:
    cache_file = generate_cache_file_name(file_path)
    if is_file_cached(file_path):
        with open(cache_file, "r", encoding="utf-8") as f:
            return f.read()
    else:
        data = make_llm_whisperer_call(file_path)
        with open(cache_file, "w", encoding="utf-8") as f:
            f.write(data)
        return data

def error_exit(msg: str):
    print(msg)
    sys.exit(1)

def enumerate_pdf_files(path: str) -> list[str]:
    if os.path.isfile(path) and path.lower().endswith(".pdf"):
        return [path]
    elif os.path.isdir(path):
        return [os.path.join(path, f) for f in os.listdir(path) if f.lower().endswith(".pdf")]
    else:
        error_exit(f"{path} is not a valid file or directory.")

def _strip_code_fences(s: str) -> str:
    # Loại toàn bộ ```...``` dù có json hay không
    s = s.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.IGNORECASE | re.MULTILINE)
    s = re.sub(r"\s*```$", "", s, flags=re.MULTILINE)
    return s.strip()

def _coerce_money_to_number(d: dict, keys: list[str]):
    for k in keys:
        if k in d and isinstance(d[k], str) and d[k] is not None:
            try:
                d[k] = float(re.sub(r"[$,]", "", d[k]).strip())
            except Exception:
                pass

def extract_values_from_file(raw_text: str) -> str:
    preamble = """
    You are extracting structured contract metadata. Use ONLY the provided context.
    Fill every field in the schema; return null when truly not stated.
    Return numbers as plain numbers (no commas or currency symbols).
    Keep dates as strings exactly as shown. Do not add extra keys.
    """
    postamble = "Do not include any explanation. Return ONLY a valid JSON object for the schema."

    system_prompt = SystemMessagePromptTemplate.from_template("{preamble}")
    human_prompt = HumanMessagePromptTemplate.from_template("{format_instructions}\n{raw_file_data}\n{postamble}")

    parser = PydanticOutputParser(pydantic_object=ContractExtraction)
    chat_prompt = ChatPromptTemplate.from_messages([system_prompt, human_prompt])
    messages = chat_prompt.format_messages(
        preamble=preamble,
        format_instructions=parser.get_format_instructions(),
        raw_file_data=raw_text,
        postamble=postamble
    )

    llm = ChatGoogleGenerativeAI(
        model="gemini-1.5-flash",  # hoặc "gemini-1.5-pro" nếu bạn cần
        temperature=0,
        max_tokens=None
    )

    print("Querying Gemini...")
    result = llm.invoke(messages)
    raw = _strip_code_fences(result.content)
    try:
        m = re.search(r"\{.*\}\s*$", raw, flags=re.DOTALL)
        if m:
            raw = m.group(0)
        obj = ContractExtraction.model_validate_json(raw).model_dump()
        _coerce_money_to_number(obj, ["MRCMonthlyCharge", "NRCOneTimeCharge", "AnnualCharge", "ContractValue"])
        return json.dumps(obj, ensure_ascii=False, indent=2)
    except Exception as e:
        print("WARNING: Could not validate JSON. Returning raw output.")
        print("Validation error:", e)
        return raw

def process_pdf_files(files: list[str]):
    for file in files:
        raw_text = extract_text(file)
        print(f"Extracted OCR text for {file}:")
        print(raw_text)
        result_json = extract_values_from_file(raw_text)
        with open(f"{file}.json", "w", encoding="utf-8") as f:
            f.write(result_json)
        print(f"Wrote: {file}.json")

def main():
    load_dotenv()
    if len(sys.argv) < 2:
        error_exit("Usage: python script.py <file_or_directory>")
    files = enumerate_pdf_files(sys.argv[1])
    process_pdf_files(files)

if __name__ == "__main__":
    main()
