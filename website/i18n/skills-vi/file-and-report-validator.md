## Kiểm tra nội dung file Export / Upload (Excel, CSV, PDF)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Kiểm tra cấu trúc cột, schema, số dòng và giá trị thực tế bên trong các file Excel (`.xlsx`), CSV và PDF được tải xuống hoặc tải lên, cũng như đối soát dữ liệu ETL.
- **Phạm vi:** Các quy trình thuộc nhóm `07-data-and-state` liên quan tới `file-and-report-validator`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chỉ assert sự kiện trình duyệt đã tải file xong mà không mở file ra kiểm tra dữ liệu bên trong.
  - Không lưu file tải xuống lung tung vào thư mục làm việc chung; dùng thư mục tạm cô lập và xóa sạch khi teardown.
  - Không đọc trọn file CSV lớn (> 100.000 dòng) vào RAM một lúc; hãy đọc dạng stream từng dòng.
- **Phân tách với kỹ năng lân cận:** `db-state-verifier-and-seeder` kiểm tra cơ sở dữ liệu; kỹ năng này kiểm tra file báo cáo (PDF, XLSX, CSV, JSON).

### 3. Quy trình thực thi

#### Bắt sự kiện tải file trên Playwright
```typescript
import { test, expect } from '@playwright/test';
import path from 'path';

test('export and verify financial report', async ({ page }) => {
  const downloadPromise = page.waitForEvent('download');
  await page.click('button#export-excel');
  const download = await downloadPromise;

  const savePath = path.join('temp_downloads', download.suggestedFilename());
  await download.saveAs(savePath);
  expect(download.suggestedFilename()).toMatch(/^Report_\d{8}\.xlsx$/);
});
```

#### Đọc & kiểm chứng nội dung sâu bằng Python

##### Mẫu A: Kiểm tra Excel (`.xlsx`)
```python
import pandas as pd

def validate_excel_report(file_path: str, expected_min_rows: int = 1):
    df = pd.read_excel(file_path)
    expected_headers = ["ID", "Customer Name", "Total Amount", "Status"]
    assert list(df.columns) == expected_headers, f"Header mismatch: {df.columns}"
    assert len(df) >= expected_min_rows
    assert not df["ID"].isnull().any(), "Found NULL values in ID column"
```

##### Mẫu B: Đọc stream CSV lớn (chặn file chỉ có mỗi header mà pass ảo)
```python
import csv
from typing import Optional, Set

def validate_large_csv_stream(
    file_path: str,
    expected_header: list,
    expected_count: Optional[int] = None,
    expected_keys: Optional[Set[str]] = None,
    key_column: str = "ID",
):
    if expected_count is None and expected_keys is None:
        raise ValueError("Provide expected_count or expected_keys so header-only CSVs cannot pass silently.")
    row_count = 0
    seen_keys: Set[str] = set()
    with open(file_path, mode="r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        assert header == expected_header
        key_idx = header.index(key_column) if expected_keys is not None else -1
        for row in reader:
            row_count += 1
            assert len(row) == len(header)
            if key_idx >= 0:
                seen_keys.add(row[key_idx])
    if expected_count is not None:
        assert row_count == expected_count
    if expected_keys is not None:
        assert seen_keys == expected_keys
```

##### Mẫu C: Trích xuất & kiểm tra chữ trong PDF
```python
import pypdf

def assert_pdf_contains_text(pdf_path: str, expected_keywords: list):
    reader = pypdf.PdfReader(pdf_path)
    assert len(reader.pages) > 0, "PDF is empty"
    full_text = "\n".join([page.extract_text() or "" for page in reader.pages])
    for kw in expected_keywords:
        assert kw in full_text, f"Missing keyword '{kw}' in {pdf_path}"
```

#### Đối soát dữ liệu ETL & chất lượng dữ liệu chuẩn ISO 25012
```bash
python3 tools/contrib/etl_data_reconciler.py --quality-audit report.csv
agent-qa etl --reconcile --source src.csv --target tgt.csv --key id --gate
```

#### Chuẩn hộp thoại tệp & truyền tải 2026
- **Hộp thoại tệp W3C WebDriver BiDi:** Khi kiểm chứng tải lên/xuất tệp đa trình duyệt, ưu tiên chặn bắt hộp thoại tất định (`browser.setFileDialogBehavior` trong WebDriver BiDi hoặc listener file-chooser của Playwright) thay vì tự động hóa GUI cấp hệ điều hành.

### 4. Tiêu chí nghiệm thu (DoD)

1. Kiểm tra đủ định dạng file, MIME type và dung lượng.
2. Soi nội dung chi tiết: đúng tiêu đề cột, số dòng, giá trị ô và không mất bản ghi.
3. Dữ liệu ETL / export đối soát khớp hoàn toàn giữa nguồn và đích.
4. Toàn bộ file tải tạm được dọn sạch sau khi chạy test.

### 5. Bàn giao

- **Đầu ra:** Script kiểm chứng CSV/XLSX/PDF, checksum số dòng và báo cáo diff cấu trúc.
- **Bước tiếp theo:** `quality-gatekeeper`.
