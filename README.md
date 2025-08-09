# 📄 Structured Contract Metadata Extraction

Trích xuất **metadata hợp đồng** từ file **PDF** bằng OCR (**Unstract LLM
Whisperer**) và LLM (**Google Gemini** qua LangChain). Kết quả được chuẩn hoá
theo **schema Pydantic** và lưu thành `*.pdf.json`.

> Ví dụ nhanh:
>
> ```bash
> python extract.py assets/files/AlertMedia_Contract.pdf
> ```

---

## 📑 Mục lục

- [1) Tổng quan](#1-tổng-quan)
- [2) Sơ đồ Flow (Mermaid)](#2-sơ-đồ-flow-mermaid)
- [3) Kiến trúc & Thành phần](#3-kiến-trúc--thành-phần)
- [4) Yêu cầu](#4-yêu-cầu)
- [5) Cài đặt](#5-cài-đặt)
- [6) Cấu hình môi trường (`.env`)](#6-cấu-hình-môi-trường-env)
- [7) Cách chạy](#7-cách-chạy)
- [8) Đầu ra (schema)](#8-đầu-ra-schema)
- [9) Cache & hiệu năng](#9-cache--hiệu-năng)
- [10) Xử lý lỗi & khắc phục](#10-xử-lý-lỗi--khắc-phục)
- [11) Tuỳ biến nhanh](#11-tùy-biến-nhanh)
- [12) Cấu trúc thư mục](#12-cấu-trúc-thư-mục)
- [13) Ghi chú bảo mật](#13-ghi-chú-bảo-mật)
- [14) Lộ trình / Roadmap](#14-lộ-trình--roadmap)

---

## 1) Tổng quan

Luồng xử lý 5 bước:

1. **OCR**: Chuyển PDF → text bằng **Unstract LLM Whisperer**.
2. **LLM Extraction**: Dùng **Google Gemini** qua LangChain để điền dữ liệu vào
   schema `ContractExtraction` (Pydantic).
3. **Chuẩn hoá**: Ép kiểu số/t iền, giữ nguyên định dạng ngày trong tài liệu.
4. **Ghi JSON**: Tạo `<tên_file>.pdf.json` cạnh file gốc.
5. **Cache**: Lưu text OCR ở thư mục tạm để lần sau không OCR lại.

---

## 2) Sơ đồ Flow (Mermaid)

### 2.1. Flow tổng quan (quy trình người dùng)

```mermaid
flowchart TD
    A[Người dùng chỉ định<br/>đường dẫn: file hoặc thư mục] --> B{Là file .pdf?}
    B -- Có --> C[Kiểm tra cache OCR]
    B -- Là thư mục --> B1[Liệt kê .pdf (1 cấp hoặc đệ quy*)] --> C

    C -- Cache tồn tại --> D[Đọc text từ cache]
    C -- Không có cache --> E[OCR với Unstract LLM Whisperer]
    E --> F[Ghi text OCR vào cache] --> D

    D --> G[Chuẩn bị prompt & schema Pydantic]
    G --> H[Gọi LLM: Gemini via LangChain]
    H --> I{Kết quả là JSON hợp lệ?}

    I -- Có --> J[Coercion hậu xử lý<br/>(tiền tệ → float, số nguyên, v.v.)]
    I -- Không --> I1[Thử strip code fences /<br/>bắt JSON cuối bằng regex] --> I

    J --> K[Viết file<br/>&lt;tên_file&gt;.pdf.json]
    K --> L[In tóm tắt/nhật ký tiến trình]
    L --> M[Hoàn tất]

    note over B1: *Tuỳ bản: có thể duyệt đệ quy (rglob) theo cấu hình
```

### 2.2. Data Flow & điểm ràng buộc

```mermaid
flowchart LR
    PDF[PDF Input] -->|Unstract| OCR[Text (UTF-8)]
    subgraph Post-OCR
        OCR --> Cache[Cache @ OS tempdir]
        Cache --> OCR
    end
    OCR -->|Prompt + Schema| LLM[Gemini (LangChain)]
    LLM -->|Raw JSON string| Parse[Pydantic Validation]
    Parse -->|ok| Normalize[Coercion số & tiền]
    Normalize --> Output[<original>.pdf.json]
    Parse -->|fail| Fallback[Strip fences + regex]
    Fallback --> Parse
```

---

## 3) Kiến trúc & Thành phần

- **`extract.py`**: Entrypoint chính (đọc PDF, OCR, gọi LLM, chuẩn hoá, ghi
  JSON).
- **Schema**: `ContractExtraction` (Pydantic).
- **OCR**: `LLMWhispererClientV2` (Unstract).
- **LLM**: `ChatGoogleGenerativeAI` (mặc định `gemini-1.5-flash`,
  `temperature=0`).
- **Cache**: lưu tại `tempfile.gettempdir()`; tên file dựa trên MD5 block
  đầu/cuối (và có thể kèm size/mtime tuỳ bản code của bạn).

---

## 4) Yêu cầu

- **Python 3.10+** (khuyến nghị 3.11).
- API keys:

  - **Google Generative AI** → `GOOGLE_API_KEY`
  - **Unstract LLM Whisperer** → `UNSTRACT_API_KEY` (hoặc biến tên tương đương
    tuỳ SDK)

- Thư viện: xem `requirements.txt`.

---

## 5) Cài đặt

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

## 6) Cấu hình môi trường (`.env`)

Tạo file `.env` ở thư mục gốc:

```env
# Google Gemini
GOOGLE_API_KEY=your_google_api_key

# Unstract LLM Whisperer
UNSTRACT_API_KEY=your_unstract_api_key
# (Tuỳ chọn) nếu tổ chức có endpoint riêng:
UNSTRACT_BASE_URL=https://api.unstract.com
```

> Lưu ý: Một số SDK dùng biến khác như `LLMWHISPERER_API_KEY`,
> `LLMWHISPERER_BASE_URL`. Hãy kiểm tra tài liệu SDK bạn dùng để đặt đúng tên
> biến.

---

## 7) Cách chạy

### 7.1. 1 file PDF

```bash
python extract.py assets/files/AlertMedia_Contract.pdf
```

### 7.2. Cả thư mục

```bash
python extract.py assets/files
```

> Bản mặc định duyệt **1 cấp** (không đệ quy). Nếu bạn đã bật đệ quy, ghi chú
> trong `extract.py`.

### 7.3. Flags gợi ý (nếu bản code của bạn hỗ trợ)

```bash
# Giới hạn log OCR (tránh lộ dữ liệu)
python extract.py assets/files/AlertMedia_Contract.pdf --preview-chars 1000

# Chạy song song N tác vụ
python extract.py assets/files --workers 4
```

---

## 8) Đầu ra (schema)

Ví dụ:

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

**Quy ước**

- Số tiền: **float** (bỏ `$`, `,`).
- Ngày: **string** y nguyên như tài liệu.
- Không đoán nếu không có: dùng **`null`**.

---

## 9) Cache & hiệu năng

- Mặc định chỉ xử lý PDF **≥ 4KB** (file quá nhỏ thường không hợp lệ).
- Cache OCR ở **thư mục tạm của OS** để tiết kiệm thời gian/chi phí cho lần chạy
  sau.
- Xoá cache:

  - Dọn thư mục tạm của hệ điều hành (cân nhắc).
  - Hoặc thay đổi nội dung file để tạo cache key mới.

- (Tuỳ chọn) Chạy song song bằng `--workers N` nếu code đã hỗ trợ.

---

## 10) Xử lý lỗi & khắc phục

- `Usage: python extract.py <file_or_directory>` → Thiếu đường dẫn, truyền file
  hoặc thư mục.
- `File too small to process.` → PDF < 4KB. Kiểm tra lại input.
- `... is not a valid file or directory.` → Sai path hoặc không phải `.pdf`.
- `OCR failed: ...` → Kiểm tra mạng, `UNSTRACT_API_KEY`, endpoint.
- `Could not validate JSON. Returning raw output.` → LLM trả JSON chưa chuẩn;
  file vẫn lưu raw để kiểm tra. Có thể thử model **`gemini-1.5-pro`**.

---

## 11) Tuỳ biến nhanh

- Đổi model:

```python
llm = ChatGoogleGenerativeAI(model="gemini-1.5-pro", temperature=0)
```

- Thêm field mới → cập nhật `ContractExtraction` (Pydantic) + mô tả.
- Chuẩn hoá kiểu số/tiền → thêm key vào `_coerce_money_to_number()` hoặc
  `_coerce_int()`.

---

## 12) Cấu trúc thư mục

```
structured-extraction/
├── assets/
│   └── files/               # PDF đầu vào
├── venv/                    # môi trường ảo
├── .env                     # API keys (không commit)
├── .gitignore
├── extract.py
├── README.md
└── requirements.txt
```

---

## 13) Ghi chú bảo mật

- Hạn chế in **toàn bộ text OCR** trong log; chỉ in **preview**.
- Không commit `.env`/API keys.
- Với tài liệu nhạy cảm, chạy trong môi trường cách ly và đảm bảo chính sách
  data retention của nhà cung cấp dịch vụ.
