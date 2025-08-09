# 📄 Structured Contract Metadata Extraction

Extract **contract metadata** from **PDF** files using OCR (**Unstract LLM
Whisperer**) and LLM (**Google Gemini** via LangChain). The output is normalized
according to a **Pydantic schema** and saved as `*.pdf.json`.

> Quick example:
>
> ```bash
> python extract.py assets/files/AlertMedia_Contract.pdf
> ```

---

## 📑 Table of Contents

- [1) Overview](#1-overview)
- [2) Flow Diagram (Mermaid)](#2-flow-diagram-mermaid)
- [3) Architecture & Components](#3-architecture--components)
- [4) Requirements](#4-requirements)
- [5) Installation](#5-installation)
- [6) Environment Configuration (`.env`)](#6-environment-configuration-env)
- [7) How to Run](#7-how-to-run)
- [8) Output (schema)](#8-output-schema)
- [9) Cache & Performance](#9-cache--performance)
- [10) Error Handling & Troubleshooting](#10-error-handling--troubleshooting)
- [11) Quick Customization](#11-quick-customization)
- [12) Directory Structure](#12-directory-structure)
- [13) Security Notes](#13-security-notes)
- [14) Roadmap](#14-roadmap)

---

## 1) Overview

Processing flow in 5 steps:

1. **OCR**: Convert PDF → text using **Unstract LLM Whisperer**.
2. **LLM Extraction**: Use **Google Gemini** via LangChain to fill data into the
   `ContractExtraction` schema (Pydantic).
3. **Normalization**: Coerce numeric/currency fields, preserve date formats
   exactly as in the document.
4. **Write JSON**: Create `<file_name>.pdf.json` next to the original file.
5. **Cache**: Save OCR text in a temp directory to avoid re-processing the same
   file.

---

## 2) Flow Diagram (Mermaid)

### 2.1. High-level flow (user process)

```mermaid
flowchart TD
    A["Select path (file / folder)"] --> B{Is it a .pdf file?}
    B -- "Yes" --> C["Check OCR cache"]
    B -- "Folder" --> B1["List .pdf files"] --> C

    C -- "Cache exists" --> D["Read text from cache"]
    C -- "No cache" --> E["OCR (Unstract LLM Whisperer)"] --> F["Write text to cache"] --> D

    D --> G["Prepare prompt + Pydantic schema"]
    G --> H["Call Gemini LLM (LangChain)"]
    H --> I{Valid JSON?}

    I -- "Yes" --> J["Post-process (currency / numbers coercion)"]
    I -- "No" --> I1["Strip code fences + regex last JSON"] --> I

    J --> K["Write <file_name>.pdf.json"]
    K --> L["Log summary"]
    L --> M["Done"]
```

### 2.2. Data Flow & Constraints

```mermaid
flowchart LR
    PDF[PDF Input] --> OCR["OCR\n(Unstract LLM Whisperer)"]
    OCR --> TXT["Text (UTF-8)"]

    %% Cache read/write around text
    TXT -->|write| CACHE[("Cache @ OS tempdir")]
    CACHE -.->|read| TXT

    %% LLM & parse
    TXT --> LLM["LLM: Gemini via LangChain"]
    LLM --> PARSE{"Valid JSON?"}
    PARSE -- "Yes" --> NORM["Coerce currency/numbers"]
    NORM --> OUT["<original>.pdf.json"]

    PARSE -- "No" --> FALL["Strip code fences / extract last JSON"]
    FALL --> PARSE
```

---

## 3) Architecture & Components

- **`extract.py`**: Main entrypoint (read PDF, OCR, call LLM, normalize, write
  JSON).
- **Schema**: `ContractExtraction` (Pydantic).
- **OCR**: `LLMWhispererClientV2` (Unstract).
- **LLM**: `ChatGoogleGenerativeAI` (default `gemini-1.5-flash`,
  `temperature=0`).
- **Cache**: Stored in `tempfile.gettempdir()`; file name based on MD5 of first
  & last blocks (optionally including size/mtime depending on your code
  version).

---

## 4) Requirements

- **Python 3.10+** (3.11 recommended)
- API keys:

  - **Google Generative AI** → `GOOGLE_API_KEY`
  - **Unstract LLM Whisperer** → `UNSTRACT_API_KEY` (or equivalent variable name
    depending on SDK)

- Dependencies: see `requirements.txt`.

---

## 5) Installation

### macOS / Linux

```bash
git clone https://github.com/your-org/structured-extraction.git
cd structured-extraction

python3 -m venv venv
source venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt
```

### Windows (PowerShell)

```powershell
git clone https://github.com/your-org/structured-extraction.git
cd structured-extraction

python -m venv venv
.\venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt
```

---

## 6) Environment Configuration (`.env`)

Create a `.env` file in the project root:

```env
# Google Gemini
GOOGLE_API_KEY=your_google_api_key

# Unstract LLM Whisperer
UNSTRACT_API_KEY=your_unstract_api_key
# (Optional) if your org has a private endpoint:
UNSTRACT_BASE_URL=https://api.unstract.com
```

> Note: Some SDKs use different variable names such as `LLMWHISPERER_API_KEY`,
> `LLMWHISPERER_BASE_URL`. Check your SDK docs to set them correctly.

---

## 7) How to Run

### 7.1. Single PDF

```bash
python extract.py assets/files/AlertMedia_Contract.pdf
```

### 7.2. Entire folder

```bash
python extract.py assets/files
```

> Default scans **1 level** deep (non-recursive). If you enabled recursion,
> document that in `extract.py`.

### 7.3. Suggested flags (if supported in your code)

```bash
# Limit OCR log output (avoid exposing sensitive text)
python extract.py assets/files/AlertMedia_Contract.pdf --preview-chars 1000

# Run multiple tasks in parallel
python extract.py assets/files --workers 4
```

---

## 8) Output (schema)

Example:

```json
{
  "SupplierName": "ACME Inc.",
  "OrderID": null,
  "AccountNumber": null,
  "ContractID": "C-12345",
  "CustomerServiceAddress": "123 Main St, NY",
  "Product": "Software",
  "ServiceName": "Platform Subscription",
  "ServiceDescription": "Enterprise plan",
  "Quantity": 100,
  "BillingPlanType": "Annual",
  "ContractTermMonths": 12,
  "MRCMonthlyCharge": 1200.0,
  "NRCOneTimeCharge": 0.0,
  "AnnualCharge": 14400.0,
  "ContractValue": 14400.0,
  "ContractSignedDate": "2024-06-12",
  "ContractStartDate": "2024-07-01",
  "ContractEndDate": "2025-06-30",
  "NoticePeriodDays": 30,
  "AutoRenew": "Yes",
  "KeyContractTermLanguage": "Auto-renews annually unless cancelled 30 days prior."
}
```

**Conventions**:

- Currency → **float** (strip `$`, `,`).
- Dates → **string** exactly as in document.
- If absent, set to **`null`** (do not guess).

---

## 9) Cache & Performance

- Only process PDF **≥ 4KB** (very small files are often invalid).
- OCR cache stored in **OS temp directory** to save time/cost for repeated runs.
- Clear cache by:

  - Deleting the OS temp folder (with caution).
  - Modifying the file to produce a new cache key.

- (Optional) Use `--workers N` for parallel processing if supported.

---

## 10) Error Handling & Troubleshooting

- `Usage: python extract.py <file_or_directory>` → Missing path, provide file or
  folder.
- `File too small to process.` → PDF < 4KB. Check input file.
- `... is not a valid file or directory.` → Invalid path or not a `.pdf`.
- `OCR failed: ...` → Check network, `UNSTRACT_API_KEY`, endpoint.
- `Could not validate JSON. Returning raw output.` → LLM returned malformed
  JSON; raw is still saved for inspection. Try using **`gemini-1.5-pro`** for
  higher accuracy.

---

## 11) Quick Customization

- Change model:

```python
llm = ChatGoogleGenerativeAI(model="gemini-1.5-pro", temperature=0)
```

- Add new fields → update `ContractExtraction` (Pydantic) + description.
- Normalize new currency fields → add keys to `_coerce_money_to_number()` or
  `_coerce_int()`.

---

## 12) Directory Structure

```
structured-extraction/
├── assets/
│   └── files/               # PDF inputs
├── venv/                    # virtual environment
├── .env                     # API keys (do not commit)
├── .gitignore
├── extract.py
├── README.md
└── requirements.txt
```

---

## 13) Security Notes

- Avoid logging **full OCR text**; log **only previews**.
- Never commit `.env`/API keys.
- For sensitive documents, run in an isolated environment and comply with your
  provider’s data retention policy.

---

## 14) Roadmap

- [ ] Recursive folder scan (`rglob`).
- [ ] Retry with exponential backoff for OCR/LLM network errors.
- [ ] Structured output (function/schema mode) to remove regex fallback.
- [ ] Full CLI flags: `--recursive`, `--workers`, `--model`, `--no-cache`.
- [ ] Test suite (pytest) for coercion & pipeline.
