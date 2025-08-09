## 1) Tổng quan

Repo này trích xuất **metadata hợp đồng** từ file **PDF**. Luồng xử lý:

1. **OCR** / chuyển đổi PDF → text bằng **Unstract LLM Whisperer**.
2. Dùng **Gemini (Google Generative AI)** qua LangChain để **điền dữ liệu** vào
   schema `ContractExtraction` (Pydantic).
3. Chuẩn hoá kết quả và **ghi ra `<tên_file>.pdf.json`** cạnh file gốc.
4. Có **cache tạm** theo nội dung file để tránh OCR lại cho lần chạy sau.

> Ví dụ chạy: `python extract.py assets/files/AlertMedia_Contract.pdf`

---

## 2) Kiến trúc nhanh

- `extract.py`: entrypoint chính (đọc PDF, OCR, gọi LLM, ghi JSON).
- `ContractExtraction`: schema kết quả (Pydantic).
- OCR: `LLMWhispererClientV2` (Unstract).
- LLM: `ChatGoogleGenerativeAI` (Gemini 1.5 Flash mặc định).
- Cache: lưu tại thư mục tạm của OS (`tempfile.gettempdir()`), tên file dựa trên
  2 MD5 block đầu/cuối của PDF.

---

## 3) Yêu cầu

- **Python 3.10+** (khuyến nghị 3.11).
- Tài khoản/credentials:

  - **Google Generative AI**: `GOOGLE_API_KEY`
  - **Unstract LLM Whisperer**: API key & (tuỳ chọn) endpoint.

- Thư viện: xem `requirements.txt`.

---

## 4) Cài đặt

### macOS / Linux

```bash
# 1) clone hoặc tải source
cd structured-extraction

# 2) tạo venv
python3 -m venv venv
source venv/bin/activate

# 3) cài dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

### Windows (PowerShell)

```powershell
cd structured-extraction

python -m venv venv
.\venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt
```

---

## 5) Cấu hình môi trường (`.env`)

Tạo file `.env` ở thư mục gốc (cùng cấp `extract.py`) và điền:

```env
# Google Gemini
GOOGLE_API_KEY=your_google_api_key

# Unstract LLM Whisperer
UNSTRACT_API_KEY=your_unstract_api_key
# (tuỳ chọn, nếu tổ chức của bạn có endpoint riêng)
UNSTRACT_BASE_URL=https://api.unstract.com
```

> **Lưu ý:** Tên biến cho Unstract có thể khác tuỳ tài khoản/SDK (một số bản
> dùng `LLMWHISPERER_API_KEY`, `LLMWHISPERER_BASE_URL`). Nếu SDK của bạn yêu cầu
> tên khác, đổi lại tương ứng theo tài liệu nhà cung cấp.

---

## 6) Cách chạy

### 6.1. Chạy 1 file PDF

```bash
python extract.py assets/files/AlertMedia_Contract.pdf
```

Kết quả:

- In ra **text OCR** (để bạn đối chiếu).
- Gọi Gemini để trích xuất theo schema.
- Tạo file JSON: `assets/files/AlertMedia_Contract.pdf.json`

### 6.2. Chạy cả thư mục

```bash
python extract.py assets/files
```

Script sẽ duyệt **tất cả `.pdf`** trong thư mục (không đệ quy).

---

## 7) Đầu ra (schema)

Ví dụ rút gọn:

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

- Số tiền được chuẩn hoá thành **float** (bỏ `$` và `,`).
- Ngày giữ nguyên **string** đúng như trong tài liệu.

---

## 8) Cache & hiệu năng

- File PDF ≥ **4 KB** mới được xử lý. Nếu nhỏ hơn sẽ báo lỗi.
- Cache OCR lưu ở _thư mục tạm_ của hệ điều hành. Tên file cache =
  `md5_block_đầu` + `md5_block_cuối`.
- Xoá cache để OCR lại:

  - Xác định tên cache qua hàm `generate_cache_file_name()` (hoặc chạy lại với
    file đã _thay đổi nội dung_).
  - Hoặc dọn toàn bộ thư mục tạm của hệ thống (cân nhắc trước khi làm).

**Vì sao có cache?** OCR là bước tốn thời gian/chi phí; cache giúp chạy lặp
nhanh và tiết kiệm.

---

## 9) Xử lý lỗi & lưu ý

- `Usage: python script.py <file_or_directory>` → Bạn chưa truyền đường dẫn;
  dùng đúng cú pháp (file **hoặc** thư mục).
- `File too small to process.` → PDF nhỏ hơn 4 KB. Kiểm tra lại file đầu vào.
- `... is not a valid file or directory.` → Sai path hoặc không phải `.pdf`.
- `OCR failed: ...` → Kiểm tra kết nối mạng, **UNSTRACT_API_KEY** hoặc endpoint.
- `Could not validate JSON. Returning raw output.` → LLM trả về JSON chưa chuẩn;
  script vẫn ghi ra **raw** để bạn tự kiểm tra. Gợi ý: thử lại với
  `model="gemini-1.5-pro"` trong code nếu cần độ chính xác cao hơn.

---

## 10) Tuỳ biến nhanh

- Đổi model:

  ```python
  llm = ChatGoogleGenerativeAI(model="gemini-1.5-pro", temperature=0)
  ```

- Bổ sung field mới: thêm vào `ContractExtraction` (Pydantic) và cập nhật mô tả.
- Ép kiểu tiền tệ khác: thêm key vào `_coerce_money_to_number()`.

---

## 11) Ví dụ thao tác thực tế

```bash
# 1) Kích hoạt venv
source venv/bin/activate          # macOS/Linux
# .\venv\Scripts\Activate.ps1     # Windows

# 2) Chạy một file
python extract.py assets/files/AlertMedia_Contract.pdf

# 3) Chạy cả thư mục
python extract.py assets/files
```

---

## 12) Cấu trúc thư mục (tham khảo)

```
structured-extraction/
├── assets/
│   ├── files/         # PDF đầu vào
│   └── imgs/          # (tuỳ chọn) ảnh minh họa
├── venv/              # môi trường ảo
├── .env               # API keys (không commit)
├── .gitignore
├── extract.py
├── README.md
└── requirements.txt
```

---

## 13) Câu hỏi thường gặp

**Q:** Có thể chạy offline không? **A:** Không. Cả OCR (Unstract) và LLM
(Gemini) đều gọi dịch vụ cloud.

**Q:** PDF scan kém chất lượng? **A:** OCR có thể sai. Hãy thử bản gốc độ phân
giải cao hơn hoặc tăng chất lượng scan.

**Q:** Muốn chạy hàng loạt theo cây thư mục? **A:** Hiện tại chỉ duyệt **một
cấp**. Bạn có thể mở rộng `enumerate_pdf_files()` để duyệt đệ quy.
