# 🏢 Real Estate Brochure → CSV Extractor

A beginner-friendly Flask web app that converts real estate PDF brochures
into structured CSV data using pdfplumber and pandas.

---

## 📁 Folder Structure

```
real_estate_app/
├── app.py                  ← Flask server + all extraction logic
├── requirements.txt        ← Python dependencies
├── README.md               ← This file
├── templates/
│   └── index.html          ← Single-page UI (HTML + CSS + JS)
├── uploads/                ← Temp folder for uploaded PDFs (auto-created)
└── outputs/                ← Generated CSV files (auto-created)
```

---

## 🚀 How to Run Locally

### 1. Create & activate a virtual environment (recommended)

```bash
python -m venv venv

# Mac / Linux
source venv/bin/activate

# Windows
venv\Scripts\activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Run the app

```bash
python app.py
```

### 4. Open in browser

Visit: **http://127.0.0.1:5000**

---

## 📋 CSV Columns Extracted

| Column             | Example Value         |
|--------------------|-----------------------|
| Property_Name      | Emerald Heights       |
| Developer          | Prestige Group        |
| Location           | Whitefield, Bangalore |
| Property_Type      | Apartment             |
| Bedrooms           | 3                     |
| Bathrooms          | 2                     |
| Carpet_Area_SqFt   | 1250                  |
| Builtup_Area_SqFt  | 1480                  |
| Price              | 8500000               |
| Possession_Date    | Dec 2026              |
| RERA_Number        | PR123456              |
| Amenities          | Swimming Pool, Gym    |
| Contact_Number     | 9876543210            |
| Email              | info@example.com      |
| Website            | www.example.com       |

---

## 💡 How It Works

1. User uploads a PDF via the browser
2. Flask saves it temporarily, extracts all text with **pdfplumber**
3. Regex-based extractors parse each field intelligently:
   - `"3 BHK"` → Bedrooms = `3`
   - `"₹85 Lakhs"` → Price = `8500000`
   - `"RERA No: PR123456"` → RERA_Number = `PR123456`
4. pandas builds a one-row DataFrame and saves it as CSV
5. User sees results in a table and can download the CSV

---

## ⚠️ Limitations

- Works best with **text-based PDFs** (not scanned image PDFs)
- Extraction quality depends on how consistently the brochure is formatted
- Multi-unit brochures (e.g. 2 BHK + 3 BHK) will capture the first match only
