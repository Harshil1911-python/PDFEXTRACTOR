"""
Real Estate Brochure PDF → CSV Converter
Flask app that extracts structured data from uploaded real estate PDFs.
All extracted rows are kept in memory for the current server session.
"""

import os
import re
import io
import uuid
import pdfplumber
import pandas as pd
from flask import Flask, request, render_template, send_file, jsonify

# ── App Setup ──────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 MB limit

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# ── In-memory store for all extracted rows (list of dicts) ────────────────────
ALL_ROWS = []

# ── CSV Column Definitions ─────────────────────────────────────────────────────
CSV_COLUMNS = [
    "PDF_Name", "Property_Name", "Developer", "Location", "Property_Type",
    "Bedrooms", "Bathrooms", "Carpet_Area_SqFt", "Builtup_Area_SqFt",
    "Price", "Possession_Date", "RERA_Number", "Amenities",
    "Contact_Number", "Email", "Website"
]

# ── PDF Text Extraction ────────────────────────────────────────────────────────
def extract_text_from_pdf(pdf_path):
    full_text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                full_text += page_text + "\n"
    return full_text

# ── Smart Field Extractors ─────────────────────────────────────────────────────
def extract_property_name(text):
    patterns = [
        r'(?i)(?:project name|property name)\s*[:\-]?\s*([A-Z][^\n]{3,60})',
        r'(?i)(?:welcome to|introducing|presenting)\s+([A-Z][^\n]{3,60})',
    ]
    for pat in patterns:
        m = re.search(pat, text, re.MULTILINE)
        if m:
            return m.group(1).strip()
    skip_words = {'developer', 'builder', 'located', 'address', 'contact', 'email', 'by'}
    for line in text.splitlines():
        line = line.strip()
        if 5 <= len(line) <= 70 and re.match(r'^[A-Z][A-Za-z\s]+$', line):
            if not any(w in line.lower() for w in skip_words):
                return line
    for line in text.splitlines():
        line = line.strip()
        if len(line) > 4:
            return line[:80]
    return ""

def extract_developer(text):
    patterns = [
        r'(?i)(?:developer|builder|developed by|built by|by)\s*[:\-]?\s*([A-Z][^\n]{3,60})',
        r'(?i)([A-Z][a-z]+\s+(?:Developers?|Builders?|Realty|Infra|Projects?|Group|Corp|Ltd|Pvt))[^\n]*',
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    return ""

def extract_location(text):
    patterns = [
        r'(?i)(?:location|located at|address|situated at|project location)\s*[:\-]?\s*([^\n]{5,100})',
        r'(?i)(?:at|in)\s+([A-Z][a-zA-Z\s,]+(?:Road|Street|Nagar|Sector|Phase|Plot|Village|Town|City|Mumbai|Pune|Bangalore|Delhi|Hyderabad|Chennai|Ahmedabad|Surat|Vadodara)[^\n]{0,50})',
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    return ""

def extract_property_type(text):
    types = [
        ("Villa", r'\bVilla\b'), ("Bungalow", r'\bBungalow\b'),
        ("Row House", r'\bRow\s*House\b'), ("Penthouse", r'\bPenthouse\b'),
        ("Studio", r'\bStudio\b'), ("Plot", r'\bPlot\b'), ("Land", r'\bLand\b'),
        ("Commercial", r'\bCommercial\b'), ("Office", r'\bOffice\s*Space\b'),
        ("Shop", r'\bShop\b'), ("Apartment", r'\bApartments?\b'), ("Flat", r'\bFlat\b'),
    ]
    for label, pat in types:
        if re.search(pat, text, re.IGNORECASE):
            return label
    return ""

def extract_bedrooms(text):
    m = re.search(r'(\d+)\s*[-–]?\s*(?:BHK|bhk|Bedroom|bedroom|BR\b)', text)
    return m.group(1) if m else ""

def extract_bathrooms(text):
    m = re.search(r'(\d+)\s*(?:Bathroom|bathroom|Bath|bath|WC|Toilet)', text)
    return m.group(1) if m else ""

def extract_area(text, area_type="carpet"):
    if area_type == "carpet":
        keywords = r'(?:Carpet|carpet)\s*(?:Area)?'
    else:
        keywords = r'(?:Built[-\s]?up|Builtup|Super Built[-\s]?up|saleable)\s*(?:Area)?'
    pattern = rf'{keywords}\s*[:\-]?\s*([\d,]+(?:\.\d+)?)\s*(?:Sq\.?\s*Ft\.?|SqFt|sft|sq\.ft)'
    m = re.search(pattern, text, re.IGNORECASE)
    if m:
        return m.group(1).replace(",", "")
    pattern2 = rf'{keywords}[^\d]{{0,30}}([\d,]+(?:\.\d+)?)'
    m2 = re.search(pattern2, text, re.IGNORECASE)
    if m2:
        return m2.group(1).replace(",", "")
    return ""

def extract_price(text):
    m = re.search(r'(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)\s*(?:Cr(?:ore)?s?)', text, re.IGNORECASE)
    if m:
        return str(int(float(m.group(1).replace(",", "")) * 10_000_000))
    m = re.search(r'(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)\s*(?:Lakh|Lac)s?', text, re.IGNORECASE)
    if m:
        return str(int(float(m.group(1).replace(",", "")) * 100_000))
    m = re.search(r'(?:₹|Rs\.?)\s*([\d,]+)', text)
    return m.group(1).replace(",", "") if m else ""

def extract_possession_date(text):
    kw = r'(?i)(?:possession|handover|delivery|ready by|ready in|completion)\s*[:\-]?\s*((?:Q[1-4]\s*)?\w+\s*\d{4}|\d{1,2}/\d{4})'
    m = re.search(kw, text)
    if m:
        return m.group(1).strip()
    m = re.search(r'\bQ[1-4]\s*\d{4}\b', text)
    if m:
        return m.group(0)
    m = re.search(r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+\d{4}\b', text)
    return m.group(0) if m else ""

def extract_rera(text):
    m = re.search(r'(?i)RERA\s*(?:No\.?|Number|Reg\.?|Registration)?\s*[:\-]?\s*([A-Z0-9/\-]{5,30})', text)
    return m.group(1).strip() if m else ""

def extract_amenities(text):
    common = [
        "Swimming Pool", "Gym", "Clubhouse", "Garden", "Parking",
        "Lift", "Elevator", "Power Backup", "Security", "CCTV",
        "Play Area", "Jogging Track", "Indoor Games", "Spa",
        "Tennis Court", "Basketball", "Badminton", "Yoga",
        "Library", "Co-working", "EV Charging", "Solar",
        "Rainwater Harvesting", "Intercom", "Gated Community",
    ]
    found = [a for a in common if re.search(rf'\b{re.escape(a)}\b', text, re.IGNORECASE)]
    return ", ".join(found) if found else ""

def extract_contact(text):
    m = re.search(r'(?<!\d)(?:\+91[-\s]?)?[6-9]\d{9}(?!\d)', text)
    if m:
        return m.group(0).strip()
    m = re.search(r'\b\d{10}\b', text)
    return m.group(0) if m else ""

def extract_email(text):
    m = re.search(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}', text)
    return m.group(0) if m else ""

def extract_website(text):
    m = re.search(r'(?:https?://)?(?:www\.)[a-zA-Z0-9\-]+\.[a-zA-Z]{2,}(?:/[^\s]*)?', text)
    return m.group(0) if m else ""

def analyze_brochure(text):
    return {
        "Property_Name":     extract_property_name(text),
        "Developer":         extract_developer(text),
        "Location":          extract_location(text),
        "Property_Type":     extract_property_type(text),
        "Bedrooms":          extract_bedrooms(text),
        "Bathrooms":         extract_bathrooms(text),
        "Carpet_Area_SqFt":  extract_area(text, "carpet"),
        "Builtup_Area_SqFt": extract_area(text, "builtup"),
        "Price":             extract_price(text),
        "Possession_Date":   extract_possession_date(text),
        "RERA_Number":       extract_rera(text),
        "Amenities":         extract_amenities(text),
        "Contact_Number":    extract_contact(text),
        "Email":             extract_email(text),
        "Website":           extract_website(text),
    }

# ── Routes ─────────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/upload", methods=["POST"])
def upload():
    if "pdf_file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    file = request.files["pdf_file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    if not file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files are allowed"}), 400

    original_name = file.filename
    unique_id = str(uuid.uuid4())[:8]
    pdf_path = os.path.join(app.config["UPLOAD_FOLDER"], f"{unique_id}.pdf")
    file.save(pdf_path)

    try:
        raw_text = extract_text_from_pdf(pdf_path)
        if not raw_text.strip():
            return jsonify({"error": "Could not extract text. PDF may be image-only."}), 400

        data = analyze_brochure(raw_text)
        data["PDF_Name"] = original_name

        # Store row in memory
        ALL_ROWS.append(data)

        return jsonify({
            "success": True,
            "data": data,
            "columns": CSV_COLUMNS,
            "all_rows": ALL_ROWS,
            "raw_text_preview": raw_text[:800]
        })

    except Exception as e:
        return jsonify({"error": f"Processing failed: {str(e)}"}), 500
    finally:
        if os.path.exists(pdf_path):
            os.remove(pdf_path)

@app.route("/rows", methods=["GET"])
def get_rows():
    """Return all stored rows (used on page load to restore state)."""
    return jsonify({"rows": ALL_ROWS, "columns": CSV_COLUMNS})

@app.route("/clear", methods=["POST"])
def clear_rows():
    """Clear all stored rows."""
    ALL_ROWS.clear()
    return jsonify({"success": True})

@app.route("/download-all", methods=["GET"])
def download_all():
    """Generate and return a CSV of all stored rows."""
    if not ALL_ROWS:
        return "No data to download", 400
    df = pd.DataFrame(ALL_ROWS, columns=CSV_COLUMNS)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    buf.seek(0)
    return send_file(
        io.BytesIO(buf.getvalue().encode()),
        mimetype="text/csv",
        as_attachment=True,
        download_name="real_estate_data.csv"
    )

if __name__ == "__main__":
    app.run(debug=True, port=5000)
