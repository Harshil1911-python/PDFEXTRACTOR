"""
Real Estate Brochure PDF → CSV Converter
Flask app that extracts structured data from uploaded real estate PDFs.
"""

import os
import re
import json
import uuid
import pdfplumber
import pandas as pd
from flask import Flask, request, render_template, send_file, jsonify

# ── App Setup ──────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["OUTPUT_FOLDER"] = "outputs"
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 MB limit

# Make sure folders exist
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
os.makedirs(app.config["OUTPUT_FOLDER"], exist_ok=True)

# ── CSV Column Definitions ─────────────────────────────────────────────────────
CSV_COLUMNS = [
    "Property_Name", "Developer", "Location", "Property_Type",
    "Bedrooms", "Bathrooms", "Carpet_Area_SqFt", "Builtup_Area_SqFt",
    "Price", "Possession_Date", "RERA_Number", "Amenities",
    "Contact_Number", "Email", "Website"
]

# ── PDF Text Extraction ────────────────────────────────────────────────────────
def extract_text_from_pdf(pdf_path):
    """Extract all text from a PDF file using pdfplumber."""
    full_text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                full_text += page_text + "\n"
    return full_text

# ── Smart Field Extractors ─────────────────────────────────────────────────────
def extract_property_name(text):
    """Try to find the project/property name — usually the first prominent heading."""
    # Named keywords first
    patterns = [
        r'(?i)(?:project name|property name)\s*[:\-]?\s*([A-Z][^\n]{3,60})',
        r'(?i)(?:welcome to|introducing|presenting)\s+([A-Z][^\n]{3,60})',
    ]
    for pat in patterns:
        m = re.search(pat, text, re.MULTILINE)
        if m:
            return m.group(1).strip()

    # Grab first Title-Case short line that doesn't look like a label
    skip_words = {'developer', 'builder', 'located', 'address', 'contact', 'email', 'by'}
    for line in text.splitlines():
        line = line.strip()
        if 5 <= len(line) <= 70 and re.match(r'^[A-Z][A-Za-z\s]+$', line):
            if not any(w in line.lower() for w in skip_words):
                return line

    # Last fallback: very first non-empty line
    for line in text.splitlines():
        line = line.strip()
        if len(line) > 4:
            return line[:80]
    return ""

def extract_developer(text):
    """Find the builder / developer name."""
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
    """Find the location / address."""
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
    """Detect property type: Apartment, Villa, Plot, Commercial, etc."""
    types = [
        ("Villa", r'\bVilla\b'),
        ("Bungalow", r'\bBungalow\b'),
        ("Row House", r'\bRow\s*House\b'),
        ("Penthouse", r'\bPenthouse\b'),
        ("Studio", r'\bStudio\b'),
        ("Plot", r'\bPlot\b'),
        ("Land", r'\bLand\b'),
        ("Commercial", r'\bCommercial\b'),
        ("Office", r'\bOffice\s*Space\b'),
        ("Shop", r'\bShop\b'),
        ("Apartment", r'\bApartments?\b'),
        ("Flat", r'\bFlat\b'),
    ]
    for label, pat in types:
        if re.search(pat, text, re.IGNORECASE):
            return label
    return ""

def extract_bedrooms(text):
    """Extract number of bedrooms from BHK / bedroom mentions."""
    # "3 BHK", "3BHK", "3-BHK", "3 Bedroom"
    m = re.search(r'(\d+)\s*[-–]?\s*(?:BHK|bhk|Bedroom|bedroom|BR\b)', text)
    if m:
        return m.group(1)
    return ""

def extract_bathrooms(text):
    """Extract number of bathrooms."""
    m = re.search(r'(\d+)\s*(?:Bathroom|bathroom|Bath|bath|WC|Toilet)', text)
    if m:
        return m.group(1)
    return ""

def extract_area(text, area_type="carpet"):
    """Extract carpet or built-up area in SqFt."""
    if area_type == "carpet":
        keywords = r'(?:Carpet|carpet)\s*(?:Area)?'
    else:
        keywords = r'(?:Built[-\s]?up|Builtup|Super Built[-\s]?up|saleable)\s*(?:Area)?'

    # Pattern: keyword followed by number + sqft/sq.ft/sft
    pattern = rf'{keywords}\s*[:\-]?\s*([\d,]+(?:\.\d+)?)\s*(?:Sq\.?\s*Ft\.?|SqFt|sft|sq\.ft)'
    m = re.search(pattern, text, re.IGNORECASE)
    if m:
        return m.group(1).replace(",", "")

    # Fallback: just look for sqft numbers near the keyword
    pattern2 = rf'{keywords}[^\d]{{0,30}}([\d,]+(?:\.\d+)?)'
    m2 = re.search(pattern2, text, re.IGNORECASE)
    if m2:
        return m2.group(1).replace(",", "")
    return ""

def extract_price(text):
    """
    Extract price and normalise to pure number (INR).
    Handles: ₹85 Lakhs → 8500000, ₹1.5 Cr → 15000000
    """
    # Crore
    m = re.search(r'(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)\s*(?:Cr(?:ore)?s?)', text, re.IGNORECASE)
    if m:
        val = float(m.group(1).replace(",", ""))
        return str(int(val * 10_000_000))

    # Lakh
    m = re.search(r'(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)\s*(?:Lakh|Lac)s?', text, re.IGNORECASE)
    if m:
        val = float(m.group(1).replace(",", ""))
        return str(int(val * 100_000))

    # Plain rupee amount
    m = re.search(r'(?:₹|Rs\.?)\s*([\d,]+)', text)
    if m:
        return m.group(1).replace(",", "")

    return ""

def extract_possession_date(text):
    """Find possession / handover date."""
    # Keyword-prefixed patterns — grab only the date part, not trailing lines
    kw_pattern = r'(?i)(?:possession|handover|delivery|ready by|ready in|completion)\s*[:\-]?\s*((?:Q[1-4]\s*)?\w+\s*\d{4}|\d{1,2}/\d{4})'
    m = re.search(kw_pattern, text)
    if m:
        return m.group(1).strip()

    # Standalone quarter: Q3 2025
    m = re.search(r'\bQ[1-4]\s*\d{4}\b', text)
    if m:
        return m.group(0)

    # Month + year: Dec 2026
    m = re.search(r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+\d{4}\b', text)
    if m:
        return m.group(0)

    return ""

def extract_rera(text):
    """Find RERA registration number."""
    m = re.search(r'(?i)RERA\s*(?:No\.?|Number|Reg\.?|Registration)?\s*[:\-]?\s*([A-Z0-9/\-]{5,30})', text)
    if m:
        return m.group(1).strip()
    return ""

def extract_amenities(text):
    """Find a list of amenities."""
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
    """Find a phone number."""
    # Indian mobile / landline patterns
    m = re.search(r'(?<!\d)(?:\+91[-\s]?)?[6-9]\d{9}(?!\d)', text)
    if m:
        return m.group(0).strip()
    # Generic 10-digit
    m = re.search(r'\b\d{10}\b', text)
    if m:
        return m.group(0)
    return ""

def extract_email(text):
    """Find an email address."""
    m = re.search(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}', text)
    return m.group(0) if m else ""

def extract_website(text):
    """Find a website URL."""
    m = re.search(r'(?:https?://)?(?:www\.)[a-zA-Z0-9\-]+\.[a-zA-Z]{2,}(?:/[^\s]*)?', text)
    return m.group(0) if m else ""

# ── Main Analysis Function ─────────────────────────────────────────────────────
def analyze_brochure(text):
    """Run all extractors and return a dict of field → value."""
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
    """Render the upload page."""
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():
    """Handle PDF upload, extract data, return JSON result."""
    if "pdf_file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["pdf_file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    if not file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files are allowed"}), 400

    # Save uploaded file with a unique name
    unique_id = str(uuid.uuid4())[:8]
    pdf_path = os.path.join(app.config["UPLOAD_FOLDER"], f"{unique_id}.pdf")
    csv_path = os.path.join(app.config["OUTPUT_FOLDER"], f"{unique_id}.csv")
    file.save(pdf_path)

    try:
        # Step 1: Extract text
        raw_text = extract_text_from_pdf(pdf_path)
        if not raw_text.strip():
            return jsonify({"error": "Could not extract text from PDF. It may be a scanned/image-only PDF."}), 400

        # Step 2: Analyze and extract fields
        data = analyze_brochure(raw_text)

        # Step 3: Save to CSV
        df = pd.DataFrame([data], columns=CSV_COLUMNS)
        df.to_csv(csv_path, index=False)

        return jsonify({
            "success": True,
            "csv_id": unique_id,
            "data": data,
            "columns": CSV_COLUMNS,
            "raw_text_preview": raw_text[:800]  # first 800 chars for display
        })

    except Exception as e:
        return jsonify({"error": f"Processing failed: {str(e)}"}), 500

    finally:
        # Clean up the uploaded PDF
        if os.path.exists(pdf_path):
            os.remove(pdf_path)


@app.route("/download/<csv_id>")
def download(csv_id):
    """Serve the generated CSV file for download."""
    # Sanitise the id — only allow alphanumeric + hyphens
    csv_id = re.sub(r'[^a-zA-Z0-9\-]', '', csv_id)
    csv_path = os.path.join(app.config["OUTPUT_FOLDER"], f"{csv_id}.csv")
    if not os.path.exists(csv_path):
        return "File not found", 404
    return send_file(csv_path, as_attachment=True, download_name="real_estate_data.csv")


# ── Run ────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app.run(debug=True, port=5000)
