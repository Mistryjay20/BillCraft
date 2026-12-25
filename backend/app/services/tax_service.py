import re
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from typing import Any

TWO_PLACES = Decimal("0.01")
WHOLE_RUPEE = Decimal("1")
STATE_CODE_SUFFIX_RE = re.compile(r"\s*\(\d+\)\s*$")

ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def q2(value: Decimal | int | float | str | None) -> Decimal:
    if value is None:
        dec = Decimal("0.00")
    elif isinstance(value, Decimal):
        dec = value
    else:
        dec = Decimal(str(value))
    return dec.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def normalize_state(state: str | None) -> str:
    return STATE_CODE_SUFFIX_RE.sub("", str(state or "").strip().lower()).strip()


def _two_digit_words(n: int) -> str:
    if n < 20:
        return ONES[n]
    return f"{TENS[n // 10]} {ONES[n % 10]}".strip()


def _indian_integer_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts: list[str] = []
    crore, n = divmod(n, 10000000)
    if crore:
        parts.append(f"{_indian_integer_words(crore)} Crore")
    lakh, n = divmod(n, 100000)
    if lakh:
        parts.append(f"{_two_digit_words(lakh)} Lakh")
    thousand, n = divmod(n, 1000)
    if thousand:
        parts.append(f"{_two_digit_words(thousand)} Thousand")
    hundred, n = divmod(n, 100)
    if hundred:
        parts.append(f"{ONES[hundred]} Hundred")
    if n:
        if parts:
            parts.append("and")
        parts.append(_two_digit_words(n))
    return " ".join(parts)


def amount_to_indian_words(amount: Decimal) -> str:
    total_paise = int((abs(amount) * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP))
    rupees, paise = divmod(total_paise, 100)
    if rupees == 0 and paise == 0:
        return "Rupees Zero Only"
    rupee_str = f"Rupees {_indian_integer_words(rupees)}" if rupees else ""
    paise_str = f"{' and ' if rupees else ''}{_two_digit_words(paise)} Paise" if paise else ""
    return f"{rupee_str}{paise_str} Only"


def format_inr(value: Decimal | float | int | str) -> str:
    dec = q2(Decimal(str(value or 0)))
    sign = "-" if dec < 0 else ""
    abs_dec = abs(dec)
    integer_part = int(abs_dec)
    frac_part = f"{abs_dec:.2f}".split(".")[1]
    s = str(integer_part)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_int = f"{','.join(groups)},{last3}"
    else:
        formatted_int = s
    return f"{sign}₹{formatted_int}.{frac_part}"


def calculate_document_taxes(
    *,
    is_gst: bool,
    business_state: str,
    place_of_supply: str,
    items: list[dict[str, Any]],
    document_discount: Decimal = Decimal("0.00"),
    round_off_enabled: bool = True,
) -> dict[str, Any]:
    norm_biz = normalize_state(business_state)
    norm_pos = normalize_state(place_of_supply)
    is_inter_state = bool(is_gst) and bool(norm_pos) and norm_biz != norm_pos
    supply_type = "non_gst" if not is_gst else ("inter_state" if is_inter_state else "intra_state")

    subtotal = Decimal("0.00")
    item_discount_total = Decimal("0.00")
    taxable_total = Decimal("0.00")
    cgst_total = Decimal("0.00")
    sgst_total = Decimal("0.00")
    igst_total = Decimal("0.00")
    hsn_groups: dict[tuple[str, Decimal], dict[str, Decimal]] = {}
    computed_items: list[dict[str, Any]] = []

    valid_slabs = {Decimal("0"), Decimal("0.25"), Decimal("3"), Decimal("5"), Decimal("12"), Decimal("18"), Decimal("28")}
    for raw in items or []:
        qty = max(Decimal("0"), Decimal(str(raw.get("quantity", 0) or 0)))
        unit_price = max(Decimal("0.00"), q2(Decimal(str(raw.get("unitPrice", 0) or 0))))
        disc_pct = min(Decimal("100"), max(Decimal("0"), Decimal(str(raw.get("discountPercent", 0) or 0))))
        gst_rate = Decimal(str(raw.get("gstRate", 0) or 0)) if is_gst else Decimal("0.00")
        if is_gst and gst_rate not in valid_slabs:
            raise ValueError(f"Invalid GST rate '{gst_rate}%'. Allowed standard slabs: 0, 0.25, 3, 5, 12, 18, 28.")
        gst_rate = max(Decimal("0"), gst_rate)
        tax_inclusive = bool(raw.get("taxInclusive", False))

        gross = q2(qty * unit_price)
        disc_amt = q2(gross * disc_pct / Decimal("100"))
        net_after_disc = max(Decimal("0.00"), gross - disc_amt)

        if is_gst and gst_rate > 0:
            if tax_inclusive:
                base_taxable = q2(net_after_disc * Decimal("100") / (Decimal("100") + gst_rate))
                total_tax = q2(net_after_disc - base_taxable)
            else:
                base_taxable = net_after_disc
                total_tax = q2(base_taxable * gst_rate / Decimal("100"))
        else:
            base_taxable = net_after_disc
            total_tax = Decimal("0.00")

        cgst = Decimal("0.00")
        sgst = Decimal("0.00")
        igst = Decimal("0.00")
        cgst_rate = Decimal("0.00")
        sgst_rate = Decimal("0.00")
        igst_rate = Decimal("0.00")

        if is_gst and gst_rate > 0:
            if is_inter_state:
                igst_rate = gst_rate
                igst = total_tax
            else:
                cgst_rate = gst_rate / Decimal("2")
                sgst_rate = gst_rate / Decimal("2")
                # Floor CGST on odd paise so CGST + SGST == total_tax deterministically
                cgst = (total_tax / Decimal("2")).quantize(TWO_PLACES, rounding=ROUND_DOWN)
                sgst = total_tax - cgst

        line_total = q2(base_taxable + cgst + sgst + igst)
        subtotal += (base_taxable + disc_amt) if tax_inclusive else gross
        item_discount_total += disc_amt
        taxable_total += base_taxable
        cgst_total += cgst
        sgst_total += sgst
        igst_total += igst

        raw_hsn = str(raw.get("hsnSac") or "").strip()
        hsn_group_key = raw_hsn or "N/A"
        key = (hsn_group_key, gst_rate)
        if key not in hsn_groups:
            hsn_groups[key] = {
                "taxable": Decimal("0.00"),
                "cgst": Decimal("0.00"),
                "sgst": Decimal("0.00"),
                "igst": Decimal("0.00"),
            }
        hsn_groups[key]["taxable"] += base_taxable
        hsn_groups[key]["cgst"] += cgst
        hsn_groups[key]["sgst"] += sgst
        hsn_groups[key]["igst"] += igst

        computed_items.append({
            "productId": raw.get("productId") or None,
            "name": str(raw.get("name", "")),
            "code": str(raw.get("code") or ""),
            "hsnSac": raw_hsn,
            "unit": str(raw.get("unit") or "Nos"),
            "quantity": float(qty),
            "unitPrice": float(unit_price),
            "discountPercent": float(disc_pct),
            "discountAmount": float(disc_amt),
            "taxableValue": float(base_taxable),
            "gstRate": float(gst_rate),
            "cgstRate": float(cgst_rate),
            "sgstRate": float(sgst_rate),
            "igstRate": float(igst_rate),
            "cgstAmount": float(cgst),
            "sgstAmount": float(sgst),
            "igstAmount": float(igst),
            "totalTax": float(total_tax),
            "lineTotal": float(line_total),
            "taxInclusive": tax_inclusive,
        })

    doc_disc = min(taxable_total, max(Decimal("0.00"), q2(Decimal(str(document_discount or 0)))))
    if doc_disc > 0 and taxable_total > 0:
        ratio = (taxable_total - doc_disc) / taxable_total
        taxable_total = q2(taxable_total - doc_disc)
        cgst_total = q2(cgst_total * ratio)
        sgst_total = q2(sgst_total * ratio)
        igst_total = q2(igst_total * ratio)

    total_tax = q2(cgst_total + sgst_total + igst_total)
    raw_grand = q2(taxable_total + total_tax)
    grand_total = q2(raw_grand.quantize(WHOLE_RUPEE, rounding=ROUND_HALF_UP)) if round_off_enabled else raw_grand
    round_off = q2(grand_total - raw_grand)

    return {
        "isGst": bool(is_gst),
        "supplyType": supply_type,
        "subtotal": float(q2(subtotal)),
        "itemDiscountTotal": float(q2(item_discount_total)),
        "documentDiscount": float(doc_disc),
        "documentDiscountAmount": float(doc_disc),
        "totalDiscount": float(q2(item_discount_total + doc_disc)),
        "taxableTotal": float(q2(taxable_total)),
        "cgstTotal": float(q2(cgst_total)),
        "sgstTotal": float(q2(sgst_total)),
        "igstTotal": float(q2(igst_total)),
        "totalTax": float(q2(total_tax)),
        "roundOff": float(q2(round_off)),
        "grandTotal": float(q2(grand_total)),
        "amountInWords": amount_to_indian_words(grand_total),
        "items": computed_items,
        "taxBreakdowns": [
            {
                "hsnSac": hsn,
                "gstRate": float(rate),
                "taxableValue": float(q2(vals["taxable"])),
                "cgstAmount": float(q2(vals["cgst"])),
                "sgstAmount": float(q2(vals["sgst"])),
                "igstAmount": float(q2(vals["igst"])),
                "totalTax": float(q2(vals["cgst"] + vals["sgst"] + vals["igst"])),
            }
            for (hsn, rate), vals in hsn_groups.items()
        ],
    }
