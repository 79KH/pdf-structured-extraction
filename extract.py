import argparse
import hashlib
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import tempfile

from dotenv import load_dotenv
from langchain.prompts import SystemMessagePromptTemplate, ChatPromptTemplate, HumanMessagePromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field
from typing import Optional, Literal, List, Tuple

from unstract.llmwhisperer import LLMWhispererClientV2
from unstract.llmwhisperer.client_v2 import LLMWhispererClientException


# ---------------------------
# Schema
# ---------------------------
class ContractExtraction(BaseModel):
    SupplierName: str = Field(description="The full name of the service provider.")
    OrderID: Optional[str] = None
    AccountNumber: Optional[str] = None
    ContractID: Optional[str] = None
    CustomerServiceAddress: Optional[str] = None
    Product: Optional[Literal[
        "Telecom (internet, voice, etc)", "Mobile Wireless", "Software", "Hardware",
        "Data Center", "Equipment Services", "Professional Services", "Other"
    ]] = None
    ServiceName: str
    ServiceDescription: Optional[str] = None
    Quantity: Optional[int] = None
    BillingPlanType: Optional[Literal["Annual", "Monthly", "Quarterly", "Bi-weekly", "One Time"]] = None
    ContractTermMonths: Optional[int] = None
    MRCMonthlyCharge: Optional[float] = None
    NRCOneTimeCharge: Optional[float] = None
    AnnualCharge: Optional[float] = None
    ContractValue: Optional[float] = None
    ContractSignedDate: Optional[str] = None
    ContractStartDate: Optional[str] = None
    ContractEndDate: Optional[str] = None
    NoticePeriodDays: Optional[int] = None
    AutoRenew: Optional[Literal["Yes", "No"]] = None
    KeyContractTermLanguage: Optional[str] = None


# ---------------------------
# Utilities
# ---------------------------
def error_exit(msg: str):
    print(msg, file=sys.stderr)
    sys.exit(1)


def _strip_code_fences(s: str) -> str:
    s = s.strip()
    s = re.sub(r"^\s*```(?:json)?\s*\n?", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\n?```\s*$", "", s)
    return s.strip()


def _coerce_money_to_number(d: dict, keys: List[str]):
    for k in keys:
        v = d.get(k)
        if v is None:
            continue
        if isinstance(v, (int, float)):
            d[k] = float(v)
            continue
        if isinstance(v, str):
            try:
                # giữ lại số, dấu chấm và dấu âm
                d[k] = float(re.sub(r"[^\d.\-]", "", v))
            except Exception:
                pass


def _coerce_int(d: dict, keys: List[str]):
    for k in keys:
        v = d.get(k)
        if v is None:
            continue
        if isinstance(v, (int, float)):
            d[k] = int(v)
            continue
        if isinstance(v, str):
            m = re.search(r"\d+", v.replace(",", ""))
            if m:
                d[k] = int(m.group(0))


# ---------------------------
# OCR / Cache
# ---------------------------
def make_llm_whisperer_call(file_path: str) -> str:
    print(f"[OCR] Processing file: {file_path} ...")
    client = LLMWhispererClientV2()
    try:
        result = client.whisper(file_path=file_path, wait_for_completion=True, wait_timeout=200)
        return result["extraction"]["result_text"]
    except LLMWhispererClientException as e:
        raise RuntimeError(f"OCR failed: {e.message} (status {e.status_code})")


def generate_cache_file_name(file_path: str) -> str:
    st = os.stat(file_path)
    size = st.st_size
    mtime = int(st.st_mtime)

    # Đọc 2 block 4096 đầu/cuối nếu đủ lớn
    with open(file_path, "rb") as f:
        if size >= 4096:
            first_block = f.read(4096)
            f.seek(-4096, os.SEEK_END)
            last_block = f.read(4096)
            first_md5 = hashlib.md5(first_block).hexdigest()
            last_md5 = hashlib.md5(last_block).hexdigest()
            stem = f"{first_md5}_{last_md5}_{size}_{mtime}"
        else:
            # file nhỏ: dùng inode/size/mtime để cache
            stem = f"SMALL_{st.st_ino}_{size}_{mtime}"

    return os.path.join(tempfile.gettempdir(), f"{stem}.txt")


def extract_text(file_path: str) -> str:
    cache_file = generate_cache_file_name(file_path)
    p = Path(cache_file)
    if p.is_file():
        return p.read_text(encoding="utf-8")

    data = make_llm_whisperer_call(file_path)
    p.write_text(data, encoding="utf-8")
    return data


# ---------------------------
# LLM extraction
# ---------------------------
def extract_values_from_file(raw_text: str) -> str:
    preamble = (
        "You extract structured contract metadata from ONLY the given text. "
        "Output STRICTLY one raw JSON object (no markdown, no code fences, no comments). "
        "If a field is not explicitly present, use null. Do not guess. "
        "Numbers must be plain numbers; dates must be strings exactly as in text. "
        "Do not add keys; use the schema exactly."
    )
    postamble = "Return ONLY the JSON. No extra text."

    system_prompt = SystemMessagePromptTemplate.from_template("{preamble}")
    human_prompt = HumanMessagePromptTemplate.from_template(
        "{format_instructions}\n{raw_file_data}\n{postamble}"
    )

    parser = PydanticOutputParser(pydantic_object=ContractExtraction)
    chat_prompt = ChatPromptTemplate.from_messages([system_prompt, human_prompt])
    messages = chat_prompt.format_messages(
        preamble=preamble,
        format_instructions=parser.get_format_instructions(),
        raw_file_data=raw_text,
        postamble=postamble
    )

    llm = ChatGoogleGenerativeAI(
        model="gemini-1.5-flash",
        temperature=0,
        max_output_tokens=2048,  # quan trọng: đúng tham số
    )

    print("[LLM] Querying Gemini...")
    result = llm.invoke(messages)
    raw = _strip_code_fences(result.content)

    try:
        obj = ContractExtraction.model_validate_json(raw).model_dump()
    except Exception:
        m = re.search(r"\{.*\}\s*$", raw, flags=re.DOTALL)
        if not m:
            print("[LLM] WARNING: Could not validate JSON, returning raw output.")
            return raw
        obj = ContractExtraction.model_validate_json(m.group(0)).model_dump()

    _coerce_money_to_number(obj, ["MRCMonthlyCharge", "NRCOneTimeCharge", "AnnualCharge", "ContractValue"])
    _coerce_int(obj, ["Quantity", "NoticePeriodDays", "ContractTermMonths"])

    return json.dumps(obj, ensure_ascii=False, indent=2)


# ---------------------------
# Batch processing
# ---------------------------
def enumerate_pdf_files(path: str) -> List[str]:
    p = Path(path)
    if p.is_file() and p.suffix.lower() == ".pdf":
        return [str(p)]
    if p.is_dir():
        return sorted(str(fp) for fp in p.rglob("*.pdf"))
    raise FileNotFoundError(f"{path} is not a valid file or directory.")


def process_one_file(file: str, ocr_preview_chars: int = 1500) -> Tuple[str, Optional[str]]:
    """
    Returns: (file, error_message or None)
    """
    try:
        raw_text = extract_text(file)
        print(f"[OK] OCR for {file} (preview):\n{raw_text[:ocr_preview_chars]}\n---")
        result_json = extract_values_from_file(raw_text)
        out_path = f"{file}.json"
        Path(out_path).write_text(result_json, encoding="utf-8")
        print(f"[WRITE] {out_path}")
        return (file, None)
    except Exception as e:
        return (file, str(e))


def process_pdf_files(files: List[str], workers: int = 1):
    failures = []
    if workers <= 1:
        for f in files:
            file, err = process_one_file(f)
            if err:
                print(f"[FAIL] {file}: {err}")
                failures.append((file, err))
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            fut_map = {ex.submit(process_one_file, f): f for f in files}
            for fut in as_completed(fut_map):
                file, err = fut.result()
                if err:
                    print(f"[FAIL] {file}: {err}")
                    failures.append((file, err))

    if failures:
        print("\n=== SUMMARY: Some files failed ===")
        for f, msg in failures:
            print(f"- {f}: {msg}")
    else:
        print("\n=== SUMMARY: All files processed successfully ===")


# ---------------------------
# CLI
# ---------------------------
def require_env(keys: List[str]):
    missing = [k for k in keys if not os.getenv(k)]
    if missing:
        error_exit(f"Missing required environment variables: {', '.join(missing)}")


def main():
    load_dotenv()

    parser = argparse.ArgumentParser(description="Extract contract metadata from PDFs.")
    parser.add_argument("path", help="PDF file or directory containing PDFs (recursively).")
    parser.add_argument("--workers", type=int, default=1, help="Number of parallel workers (default: 1).")
    parser.add_argument("--preview-chars", type=int, default=1500, help="Logged OCR preview length.")
    args = parser.parse_args()

    require_env(["GOOGLE_API_KEY"])  # ví dụ: ["GOOGLE_API_KEY"]

    try:
        files = enumerate_pdf_files(args.path)
        if not files:
            error_exit("No PDF files found.")
    except Exception as e:
        error_exit(str(e))

    print(f"[INFO] Found {len(files)} PDF(s). Workers={args.workers}")
    process_pdf_files(files, workers=args.workers)


if __name__ == "__main__":
    main()