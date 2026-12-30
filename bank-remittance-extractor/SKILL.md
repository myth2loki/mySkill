---
name: bank-remittance-extractor
description: |
  This skill should be used when the user wants to extract remittance/payment information from PDF documents (which may be scanned images) and generate an Excel spreadsheet. The skill handles Chinese bank documents with remittance records containing fields like serial number, payment date/time, beneficiary/payee name, remitter/payer name, amount, and remarks. Triggered by requests like "extract remittance info from PDF", "generate Excel from bank transfer PDF", "从PDF提取汇款信息", "银行汇款记录转Excel".
---

# Bank Remittance Extractor Skill

Extract remittance information from PDF documents (scanned or digital) and generate structured Excel spreadsheets.

## When to Use

- User wants to extract remittance/payment records from bank PDF statements
- PDF contains scanned images requiring OCR processing
- Need to convert unstructured remittance data into tabular Excel format
- Fields needed: serial number (序号), payment time (付款时间), beneficiary (收款单位), remitter (付款单位), amount (金额), remarks (备注)

## PDF Characteristics

The target PDFs are typically bank remittance statements with these patterns:
- Each page contains one remittance record
- Bank names: AGRICULTURAL BANK OF CHINA, CHINA MINSHENG BANK, POSTAL SAVINGS BANK OF CHINA, etc.
- Payment time format: `YYYY-MM-DD HH:MM:SS` (e.g., `2026-03-05 15:42:41`)
- Amount format: `NS XXX,XXX.XX` or `¥XXX,XXX.XX`
- Fields may be in Chinese or English mixed

## Workflow

### Step 1: Analyze the PDF

First, verify the PDF structure:
```python
from pdf2image import convert_from_path
import pytesseract

images = convert_from_path('input.pdf', dpi=200)
text = pytesseract.image_to_string(images[0], lang='chi_sim+eng')
print(text)
```

### Step 2: Extract Data

Use the bundled extraction script:
```bash
python ~/.workbuddy/skills/bank-remittance-extractor/scripts/extract_remittance.py <pdf_path> [output_excel_path]
```

Or call the function directly in Python:
```python
import sys
sys.path.insert(0, '~/.workbuddy/skills/bank-remittance-extractor/scripts')
from extract_remittance import main

main('input.pdf', 'output.xlsx')
```

### Step 3: Manual Verification

OCR accuracy varies. After extraction:
1. Open the generated Excel file
2. Verify critical fields (amounts, dates, names)
3. Correct any OCR errors manually

## Extraction Script Details

**Location:** `~/.workbuddy/skills/bank-remittance-extractor/scripts/extract_remittance.py`

**Key Functions:**
- `ocr_page(img, lang='chi_sim+eng')` - Performs OCR on image
- `parse_remittance_text(text, page_num)` - Parses OCR text into structured record
- `extract_from_pdf(pdf_path, dpi=200)` - Batch extracts from all pages
- `create_excel(records, output_path)` - Generates formatted Excel

**Output Fields:**
| Field | Description |
|-------|-------------|
| 序号 | Page/record number |
| 付款时间 | Payment date/time (YYYY-MM-DD HH:MM:SS) |
| 收款单位 | Beneficiary name (may be account holder name or full name) |
| 付款单位 | Remitter/payer name |
| 金额 | Amount in local currency |
| 备注 | Remarks (AGS reference numbers, etc.) |

## OCR Tips

For challenging scans:
- Increase DPI: `convert_from_path('input.pdf', dpi=300)`
- Try different languages: `ocr_page(img, lang='chi_sim+eng+digits')`
- Preprocess image with ImageOps for better contrast

## Dependencies

Required packages (install if missing):
```bash
pip install pdfplumber pytesseract pdf2image pillow openpyxl
```

Tesseract OCR language packs needed:
- `chi_sim` - Simplified Chinese
- `eng` - English
- `digits` - For numbers

Install additional language packs:
```bash
brew install tesseract-lang  # macOS
```