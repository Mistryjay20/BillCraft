"""Authoritative Indian Master Data validation (GSTIN, PAN, PIN, HSN/SAC, State Codes, GST Slabs)."""

import re
from decimal import Decimal
from fastapi import HTTPException

INDIAN_STATE_CATALOG: list[dict[str, str]] = [
    {"name": "Jammu and Kashmir", "code": "01"},
    {"name": "Himachal Pradesh", "code": "02"},
    {"name": "Punjab", "code": "03"},
    {"name": "Chandigarh", "code": "04"},
    {"name": "Uttarakhand", "code": "05"},
    {"name": "Haryana", "code": "06"},
    {"name": "Delhi", "code": "07"},
    {"name": "Rajasthan", "code": "08"},
    {"name": "Uttar Pradesh", "code": "09"},
    {"name": "Bihar", "code": "10"},
    {"name": "Sikkim", "code": "11"},
    {"name": "Arunachal Pradesh", "code": "12"},
    {"name": "Nagaland", "code": "13"},
    {"name": "Manipur", "code": "14"},
    {"name": "Mizoram", "code": "15"},
    {"name": "Tripura", "code": "16"},
    {"name": "Meghalaya", "code": "17"},
    {"name": "Assam", "code": "18"},
    {"name": "West Bengal", "code": "19"},
    {"name": "Jharkhand", "code": "20"},
    {"name": "Odisha", "code": "21"},
    {"name": "Chhattisgarh", "code": "22"},
    {"name": "Madhya Pradesh", "code": "23"},
    {"name": "Gujarat", "code": "24"},
    {"name": "Dadra and Nagar Haveli and Daman and Diu", "code": "26"},
    {"name": "Maharashtra", "code": "27"},
    {"name": "Karnataka", "code": "29"},
    {"name": "Goa", "code": "30"},
    {"name": "Lakshadweep", "code": "31"},
    {"name": "Kerala", "code": "32"},
    {"name": "Tamil Nadu", "code": "33"},
    {"name": "Puducherry", "code": "34"},
    {"name": "Andaman and Nicobar Islands", "code": "35"},
    {"name": "Telangana", "code": "36"},
    {"name": "Andhra Pradesh", "code": "37"},
    {"name": "Ladakh", "code": "38"},
    {"name": "Other Territory", "code": "97"},
]

STATE_TO_CODE: dict[str, str] = {entry["name"].lower(): entry["code"] for entry in INDIAN_STATE_CATALOG}
VALID_STATE_CODES: set[str] = {entry["code"] for entry in INDIAN_STATE_CATALOG}
CODE_TO_STATE: dict[str, str] = {entry["code"]: entry["name"] for entry in INDIAN_STATE_CATALOG}

STANDARD_GST_RATES: list[Decimal] = [
    Decimal("0"),
    Decimal("0.25"),
    Decimal("3"),
    Decimal("5"),
    Decimal("12"),
    Decimal("18"),
    Decimal("28"),
]

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$")
PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
HSN_SAC_RE = re.compile(r"^[0-9]{4,8}$")
STATE_CODE_SUFFIX_RE = re.compile(r"\s*\((\d{2})\)\s*$")

BUSINESS_TYPES = [
    "Proprietorship",
    "Partnership",
    "LLP",
    "Private Limited",
    "Public Limited",
    "OPC",
    "HUF",
    "Trust / NGO",
]

CUSTOMER_TYPES = ["Business", "Individual"]

GST_REGISTRATION_TYPES = [
    "Regular",
    "Composition",
    "Unregistered",
    "Consumer",
    "SEZ",
    "Overseas",
]

PAYMENT_TERM_DAYS: dict[str, int] = {
    "Due on Receipt": 0,
    "Net 7": 7,
    "Net 15": 15,
    "Net 30": 30,
    "Net 45": 45,
    "Net 60": 60,
}


def strip_state_code_suffix(state: str | None) -> str:
    return STATE_CODE_SUFFIX_RE.sub("", str(state or "").strip()).strip()


def resolve_state_and_code(state: str | None, explicit_code: str | None = None) -> tuple[str, str]:
    clean_state = strip_state_code_suffix(state) or "Gujarat"
    match = STATE_CODE_SUFFIX_RE.search(str(state or ""))
    inferred_from_suffix = match.group(1) if match else None
    code = (explicit_code or "").strip() or STATE_TO_CODE.get(clean_state.lower()) or inferred_from_suffix or "24"
    if code not in VALID_STATE_CODES:
        raise HTTPException(status_code=400, detail=f"Invalid Indian GST state code '{code}'.")
    return clean_state, code


def validate_gstin(
    gstin: str | None,
    *,
    expected_state: str | None = None,
    expected_state_code: str | None = None,
) -> str:
    clean = (gstin or "").strip().upper()
    if not clean:
        return ""
    if not GSTIN_RE.match(clean):
        raise HTTPException(
            status_code=400,
            detail="Invalid GSTIN format. Must be 15 characters matching Indian GSTIN structure (e.g., 24AABCS1429B1Z5).",
        )
    prefix_code = clean[:2]
    if prefix_code not in VALID_STATE_CODES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid GSTIN state code '{prefix_code}'. Must correspond to a valid Indian state or UT.",
        )
    target_code = expected_state_code
    if not target_code and expected_state:
        clean_state = strip_state_code_suffix(expected_state)
        target_code = STATE_TO_CODE.get(clean_state.lower())
    if target_code and prefix_code != target_code:
        expected_name = CODE_TO_STATE.get(target_code, expected_state or target_code)
        raise HTTPException(
            status_code=400,
            detail=f"GSTIN state prefix '{prefix_code}' does not match selected state '{expected_name}' (code {target_code}).",
        )
    return clean


def validate_pan(pan: str | None, *, gstin: str | None = None) -> str:
    clean = (pan or "").strip().upper()
    if not clean:
        return ""
    if not PAN_RE.match(clean):
        raise HTTPException(
            status_code=400,
            detail="Invalid PAN format. Must be 10 characters matching Indian PAN structure (e.g., AABCS1429B).",
        )
    clean_gstin = (gstin or "").strip().upper()
    if clean_gstin and len(clean_gstin) == 15 and clean_gstin[2:12] != clean:
        raise HTTPException(
            status_code=400,
            detail="PAN does not match the embedded PAN segment (characters 3–12) of the provided GSTIN.",
        )
    return clean


def validate_pincode(pincode: str | None) -> str:
    clean = (pincode or "").strip()
    if not clean:
        return ""
    if not PINCODE_RE.match(clean):
        raise HTTPException(status_code=400, detail="Invalid Indian PIN code. Must be 6 digits and not start with 0.")
    return clean


def validate_hsn_sac(hsn_sac: str | None) -> str:
    clean = (hsn_sac or "").strip()
    if not clean:
        return ""
    if not HSN_SAC_RE.match(clean):
        raise HTTPException(status_code=400, detail="Invalid HSN/SAC code. Must be 4 to 8 numeric digits.")
    return clean


def validate_gst_rate(rate: Decimal | float | int | str | None) -> Decimal:
    if rate is None:
        return Decimal("18.00")
    dec = Decimal(str(rate))
    if dec not in STANDARD_GST_RATES:
        allowed = ", ".join(str(r) for r in STANDARD_GST_RATES)
        raise HTTPException(
            status_code=400,
            detail=f"Invalid GST rate '{rate}%'. Allowed standard Indian GST slabs: {allowed}%.",
        )
    return dec.quantize(Decimal("0.01"))


def validate_image_asset_url(url: str | None, field_label: str = "Image") -> str:
    clean = (url or "").strip()
    if not clean:
        return ""
    if clean.startswith("data:image/"):
        if len(clean) > 2_000_000:
            raise HTTPException(status_code=400, detail=f"{field_label} file is too large (max ~1.5 MB image).")
        return clean
    if clean.startswith(("/src/assets/", "http://", "https://", "/api/v1/files/")):
        return clean
    raise HTTPException(status_code=400, detail=f"{field_label} must be a valid image URL or uploaded image data URI.")
