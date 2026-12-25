import base64
import html
import logging
import math
import mimetypes
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote

from app.document_engine.barcode_qr import generate_code128_svg, generate_qr_svg
from app.document_engine.schema_engine import (
    FORBIDDEN_KEYS,
    LAYOUT_ONLY_FIELD_TYPES,
    flatten_form_fields,
    resolve_bound_custom_values,
    resolve_text_bindings,
)
from app.services.tax_service import format_inr

logger = logging.getLogger(__name__)

TOKEN_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
SAFE_CSS_VALUE_RE = re.compile(r"^[#a-zA-Z0-9_.,()\s%-]+$")
WORKSPACE_ROOT = Path(__file__).resolve().parents[3]

UNICODE_FONT_FALLBACK = (
    "'Noto Sans', 'Noto Sans Devanagari', 'Noto Sans Gujarati', 'Noto Sans Tamil', "
    "'Noto Sans Telugu', 'Noto Sans Kannada', 'Noto Sans Malayalam', 'Noto Sans Bengali', "
    "'Noto Sans Gurmukhi', 'DejaVu Sans', 'Liberation Sans', sans-serif"
)
MONO_FONT_FALLBACK = (
    "'JetBrains Mono', 'DejaVu Sans Mono', 'Liberation Mono', "
    "'Noto Sans', 'Noto Sans Devanagari', 'Noto Sans Gujarati', monospace, sans-serif"
)

PAPER_PRESETS: dict[str, dict[str, float | str]] = {
    "A4": {"id": "A4", "widthMm": 210.0, "heightMm": 297.0, "marginTopMm": 12.0, "marginRightMm": 12.0, "marginBottomMm": 12.0, "marginLeftMm": 12.0},
    "A5": {"id": "A5", "widthMm": 148.0, "heightMm": 210.0, "marginTopMm": 10.0, "marginRightMm": 10.0, "marginBottomMm": 10.0, "marginLeftMm": 10.0},
    "LETTER": {"id": "LETTER", "widthMm": 215.9, "heightMm": 279.4, "marginTopMm": 12.0, "marginRightMm": 12.0, "marginBottomMm": 12.0, "marginLeftMm": 12.0},
    "THERMAL_58": {"id": "THERMAL_58", "widthMm": 58.0, "heightMm": 160.0, "marginTopMm": 4.0, "marginRightMm": 3.0, "marginBottomMm": 6.0, "marginLeftMm": 3.0},
    "THERMAL_80": {"id": "THERMAL_80", "widthMm": 80.0, "heightMm": 210.0, "marginTopMm": 5.0, "marginRightMm": 4.0, "marginBottomMm": 8.0, "marginLeftMm": 4.0},
    "THERMAL_80MM": {"id": "THERMAL_80MM", "widthMm": 80.0, "heightMm": 210.0, "marginTopMm": 5.0, "marginRightMm": 4.0, "marginBottomMm": 8.0, "marginLeftMm": 4.0},
    "CUSTOM": {"id": "CUSTOM", "widthMm": 210.0, "heightMm": 297.0, "marginTopMm": 10.0, "marginRightMm": 10.0, "marginBottomMm": 10.0, "marginLeftMm": 10.0},
}


def get_paper_dimensions(paper_config: dict[str, Any] | None) -> dict[str, Any]:
    cfg = paper_config if isinstance(paper_config, dict) else {}
    size_key = str(cfg.get("size") or "A4").upper()
    preset = PAPER_PRESETS.get(size_key, PAPER_PRESETS["A4"])
    return {
        "size": str(cfg.get("size") or preset["id"]),
        "widthMm": float(cfg.get("widthMm") or preset["widthMm"]),
        "heightMm": float(cfg.get("heightMm") or preset["heightMm"]),
        "marginTopMm": float(cfg.get("marginTopMm") if cfg.get("marginTopMm") is not None else preset["marginTopMm"]),
        "marginRightMm": float(cfg.get("marginRightMm") if cfg.get("marginRightMm") is not None else preset["marginRightMm"]),
        "marginBottomMm": float(cfg.get("marginBottomMm") if cfg.get("marginBottomMm") is not None else preset["marginBottomMm"]),
        "marginLeftMm": float(cfg.get("marginLeftMm") if cfg.get("marginLeftMm") is not None else preset["marginLeftMm"]),
    }


def _safe_css(val: Any, default: str) -> str:
    s = str(val or "").strip()
    if s and SAFE_CSS_VALUE_RE.match(s):
        return s
    return default


def _build_font_stack(primary_font: str | None) -> str:
    clean = _safe_css(primary_font, "Plus Jakarta Sans").replace("'", "").replace('"', "")
    if clean.lower() in {"jetbrains mono", "monospace", "dejavu sans mono"}:
        return MONO_FONT_FALLBACK
    return f"'{clean}', {UNICODE_FONT_FALLBACK}"


def resolve_safe_tokens(text: str, context: dict[str, Any]) -> str:
    """Escapes substituted variable values against HTML/script injection and blocks prototype/dunder keys."""
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in FORBIDDEN_KEYS:
            return ""
        if key in context and context[key] is not None:
            return html.escape(str(context[key]))
        return html.escape(match.group(0))

    return TOKEN_PATTERN.sub(_replace, text or "")


def _render_quotation_body_content(value: Any) -> str:
    """Render a tiny safe text format: # heading, plain paragraphs, and - bullets."""
    out: list[str] = []
    bullets: list[str] = []

    def flush_bullets() -> None:
        if bullets:
            out.append("<ul style=\"margin:1mm 0 2mm 4mm;padding-left:4mm;\">" + "".join(f"<li>{html.escape(item)}</li>" for item in bullets) + "</ul>")
            bullets.clear()

    for raw_line in str(value or "").splitlines():
        line = raw_line.strip()
        if not line:
            flush_bullets()
            continue
        if line.startswith("- "):
            bullets.append(line[2:])
            continue
        flush_bullets()
        if line.startswith("# "):
            out.append(f"<h3 style=\"font-size:1.2em;font-weight:700;margin:2mm 0 1mm;\">{html.escape(line[2:])}</h3>")
        elif line.startswith("## "):
            out.append(f"<h4 style=\"font-size:1.08em;font-weight:650;margin:1.5mm 0 1mm;\">{html.escape(line[3:])}</h4>")
        else:
            out.append(f"<p style=\"margin:0 0 1.5mm;white-space:pre-wrap;\">{html.escape(line)}</p>")
    flush_bullets()
    return "".join(out)


def _resolve_image_data_uri(src: str | None, attachment_data_uris: dict[str, str] | None = None) -> str | None:
    if not src or not isinstance(src, str):
        return None
    s = src.strip()
    if s.startswith(("data:image/png;", "data:image/jpeg;", "data:image/jpg;", "data:image/webp;")):
        return s
    uris = attachment_data_uris or {}
    if s in uris:
        return uris[s]
    match = re.search(r"/api/v1/files/([a-zA-Z0-9_-]+)", s)
    if match and match.group(1) in uris:
        return uris[match.group(1)]
    if s.startswith(("http://", "https://", "/api/", "data:")):
        return None
    rel = s.lstrip("/")
    try:
        candidate = (WORKSPACE_ROOT / rel).resolve()
        assets_root = (WORKSPACE_ROOT / "src" / "assets").resolve()
        if candidate.is_file() and (candidate == assets_root or assets_root in candidate.parents):
            mime, _ = mimetypes.guess_type(str(candidate))
            mime = mime or "image/png"
            if mime.startswith("image/") and mime != "image/svg+xml":
                encoded = base64.b64encode(candidate.read_bytes()).decode("ascii")
                return f"data:{mime};base64,{encoded}"
    except Exception as exc:
        logger.debug("Skipping unreadable asset %s: %s", src, exc)
        return None
    return None


def _normalize_element(raw_el: dict[str, Any]) -> dict[str, Any]:
    props = raw_el.get("props") if isinstance(raw_el.get("props"), dict) else {}
    style = raw_el.get("style") if isinstance(raw_el.get("style"), dict) else props.get("style")
    if not isinstance(style, dict):
        style = {}
    el_type = str(raw_el.get("type") or "custom_text")
    if el_type == "items_table":
        el_type = "product_table"
    content = raw_el.get("content")
    if content is None and "content" in props:
        content = props.get("content")
    return {
        **raw_el,
        "type": el_type,
        "style": style,
        "content": content,
    }


def _render_product_table(
    *,
    items: list[dict[str, Any]],
    is_gst: bool,
    is_thermal: bool,
    style: dict[str, Any],
    base_font: str,
) -> str:
    header_bg = _safe_css(style.get("headerBg"), "#111827")
    header_color = _safe_css(style.get("headerColor"), "#FFFFFF")
    border_color = _safe_css(style.get("borderColor"), "#CBD5E1")
    font_size = float(style.get("fontSize") or (6.8 if is_thermal else 8.5))
    el_font = _safe_css(style.get("fontFamily"), "")
    font_css = f"font-family:{_build_font_stack(el_font or base_font)};"

    show_hsn = style.get("showHsn") is not False and is_gst
    show_tax = style.get("showTax") is not False and is_gst
    show_unit = style.get("showUnit") is not False
    show_discount = bool(style.get("showDiscount"))

    if is_thermal:
        head_html = "<tr><th>Item</th><th class='num'>Qty</th><th class='num'>Rate</th><th class='num'>Total</th></tr>"
    else:
        cols = ["<th class='ctr'>#</th>", "<th>Item / Description</th>"]
        if show_hsn:
            cols.append("<th>HSN</th>")
        cols.append("<th class='num'>Qty</th>")
        if show_unit and not is_gst:
            cols.append("<th>Unit</th>")
        cols.append("<th class='num'>Rate</th>")
        if show_discount:
            cols.append("<th class='num'>Disc%</th>")
        if show_tax:
            cols.append("<th class='num'>GST%</th><th class='num'>Tax</th>")
        cols.append("<th class='num'>Total</th>")
        head_html = f"<tr>{''.join(cols)}</tr>"

    rows: list[str] = []
    for idx, it in enumerate(items, start=1):
        name = html.escape(str(it.get("name", "")))
        qty_val = float(it.get("quantity", 0) or 0)
        qty_str = str(int(qty_val)) if qty_val.is_integer() else f"{qty_val:g}"
        unit = html.escape(str(it.get("unit") or "Nos"))
        hsn = html.escape(str(it.get("hsnSac") or "-"))
        rate = float(it.get("unitPrice", 0) or 0)
        gst_rate = float(it.get("gstRate", 0) or 0)
        disc_pct = float(it.get("discountPercent", 0) or 0)
        total_tax = float(it.get("totalTax", 0) or 0)
        line_total = float(it.get("lineTotal", 0) or 0)

        if is_thermal:
            rate_str = f"{rate:.0f}" if rate.is_integer() else f"{rate:.2f}"
            rows.append(
                f"<tr><td>{name}</td><td class='num'>{qty_str}</td><td class='num'>{rate_str}</td><td class='num strong'>{line_total:.2f}</td></tr>"
            )
        else:
            tds = [f"<td class='ctr'>{idx}</td>", f"<td>{name}</td>"]
            if show_hsn:
                tds.append(f"<td>{hsn}</td>")
            qty_cell = f"{qty_str} {unit}" if (show_unit and is_gst) else qty_str
            tds.append(f"<td class='num'>{qty_cell}</td>")
            if show_unit and not is_gst:
                tds.append(f"<td>{unit}</td>")
            tds.append(f"<td class='num'>{rate:.2f}</td>")
            if show_discount:
                tds.append(f"<td class='num'>{disc_pct:g}%</td>")
            if show_tax:
                tds.append(f"<td class='num'>{gst_rate:g}%</td><td class='num'>{total_tax:.2f}</td>")
            tds.append(f"<td class='num strong'>{line_total:.2f}</td>")
            rows.append(f"<tr>{''.join(tds)}</tr>")

    return (
        f'<table class="items-table" style="font-size:{font_size}pt;{font_css}border-color:{border_color};border-bottom:0.25mm solid {border_color};">'
        f'<thead style="background:{header_bg};color:{header_color};">{head_html}</thead>'
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_repeating_table(
    *,
    el: dict[str, Any],
    flat_fields: list[dict[str, Any]],
    context: dict[str, Any],
    custom_fields: dict[str, Any],
    style: dict[str, Any],
    base_font: str,
) -> tuple[str, int]:
    bkey = el.get("bindingKey")
    rep_field = next(
        (f for f in flat_fields if f.get("type") == "repeating_section" and (f.get("fieldId") == bkey or f.get("bindingKey") == bkey)),
        None,
    ) or next((f for f in flat_fields if f.get("type") == "repeating_section"), None)

    source_key = bkey or (rep_field.get("fieldId") if rep_field else "")
    raw_rows = context.get(f"{source_key}_rows")
    if not isinstance(raw_rows, list):
        raw_rows = custom_fields.get(f"{source_key}_rows")
    if not isinstance(raw_rows, list):
        raw_rows = custom_fields.get(source_key) if isinstance(custom_fields.get(source_key), list) else []

    item_cols = [
        sub
        for sub in ((rep_field or {}).get("itemFields") or [])
        if isinstance(sub, dict) and sub.get("fieldId") and sub.get("type") not in LAYOUT_ONLY_FIELD_TYPES
    ]
    if item_cols:
        derived_cols = item_cols
    elif raw_rows and isinstance(raw_rows[0], dict):
        derived_cols = [{"fieldId": k, "label": k} for k in raw_rows[0].keys() if not str(k).endswith("_label")]
    else:
        derived_cols = [{"fieldId": "entry", "label": "Details"}]

    header_bg = _safe_css(style.get("headerBg"), "#1E293B")
    header_color = _safe_css(style.get("headerColor"), "#FFFFFF")
    font_size = float(style.get("fontSize") or 7.8)
    el_font = _safe_css(style.get("fontFamily"), "")
    font_css = f"font-family:{_build_font_stack(el_font or base_font)};"
    head_cells = "".join(f"<th>{html.escape(str(c.get('label') or c.get('fieldId')))}</th>" for c in derived_cols)
    if raw_rows:
        body_rows: list[str] = []
        for row in raw_rows:
            cells: list[str] = []
            for c in derived_cols:
                fid = c["fieldId"]
                val = row.get(f"{fid}_label") if row.get(f"{fid}_label") is not None else row.get(fid, "")
                if isinstance(val, bool):
                    val = "Yes" if val else "No"
                cells.append(f"<td>{html.escape(str(val))}</td>")
            body_rows.append(f"<tr>{''.join(cells)}</tr>")
        body_html = "".join(body_rows)
    else:
        lbl = html.escape(str((rep_field or {}).get("label") or source_key or "repeating section"))
        body_html = f'<tr><td colspan="{len(derived_cols)}">No entries provided for {lbl}</td></tr>'

    table_html = (
        f'<table class="items-table" style="font-size:{font_size}pt;{font_css}">'
        f'<thead style="background:{header_bg};color:{header_color};"><tr>{head_cells}</tr></thead>'
        f"<tbody>{body_html}</tbody></table>"
    )
    return table_html, len(raw_rows)


def _estimate_text_height_mm(text: str, width_mm: float, font_size_pt: float) -> float:
    if not text:
        return 0.0
    avg_char_mm = max(1.1, font_size_pt * 0.21)
    chars_per_line = max(8, int((width_mm - 2.0) / avg_char_mm))
    line_h_mm = max(3.4, font_size_pt * 0.3527 * 1.4)
    total_lines = 0
    for para in text.split("\n"):
        total_lines += max(1, math.ceil(len(para) / chars_per_line))
    return total_lines * line_h_mm


def _render_element_inner(
    *,
    el: dict[str, Any],
    document_number: str,
    width_mm: float,
    is_gst: bool,
    is_thermal: bool,
    items: list[dict[str, Any]],
    flat_fields: list[dict[str, Any]],
    context: dict[str, Any],
    raw_custom: dict[str, Any],
    attachment_data_uris: dict[str, str] | None,
    font_family: str,
    biz_name: str,
    in_flow: bool = False,
    top_override_mm: float | None = None,
) -> str:
    x = max(0.0, float(el.get("x", 0) or 0))
    y = float(el.get("y", 0) or 0) if top_override_mm is None else top_override_mm
    raw_w = max(4.0, float(el.get("width", 40) or 40))
    w = min(raw_w, max(10.0, width_mm - x)) if raw_w > width_mm else raw_w
    h = max(1.0, float(el.get("height", 8) or 8))
    style = el.get("style") or {}
    el_type = el.get("type", "custom_text")

    pos_prefix = (
        f"position:relative;margin-left:{x}mm;width:{w}mm;"
        if in_flow
        else f"position:absolute;left:{x}mm;top:{y}mm;width:{w}mm;"
    )

    if el_type in {"divider", "line"}:
        color = _safe_css(style.get("strokeColor"), "#CBD5E1")
        stroke_w = max(0.25, float(style.get("strokeWidth") or 1) * 0.3)
        stroke_style = "dashed" if style.get("strokeStyle") == "dashed" else "solid"
        margin_mm = max(0.0, float(style.get("margin") or 0))
        if in_flow:
            return (
                f'<div style="position:relative;margin:{margin_mm}mm 0 {margin_mm}mm {x + margin_mm}mm;'
                f'width:{max(2.0, w - margin_mm * 2)}mm;height:0;border-top:{stroke_w}mm {stroke_style} {color};"></div>'
            )
        return (
            f'<div style="position:absolute;left:{x + margin_mm}mm;top:{y + margin_mm}mm;'
            f'width:{max(2.0, w - margin_mm * 2)}mm;height:0;border-top:{stroke_w}mm {stroke_style} {color};"></div>'
        )

    if el_type in {"rectangle", "border"}:
        bg = _safe_css(style.get("backgroundColor"), "transparent")
        border_col = _safe_css(style.get("borderColor") or style.get("strokeColor"), "#CBD5E1")
        border_rad = float(style.get("borderRadius") or 0)
        border_w = max(0.2, float(style.get("borderWidth") or 0.35))
        margin_mm = max(0.0, float(style.get("margin") or 0))
        if in_flow:
            return (
                f'<div style="position:relative;margin:{margin_mm}mm 0 {margin_mm}mm {x + margin_mm}mm;'
                f'width:{max(2.0, w - margin_mm * 2)}mm;height:{max(2.0, h - margin_mm * 2)}mm;'
                f'background:{bg};border:{border_w}mm solid {border_col};border-radius:{border_rad}mm;"></div>'
            )
        return (
            f'<div style="position:absolute;left:{x + margin_mm}mm;top:{y + margin_mm}mm;'
            f'width:{max(2.0, w - margin_mm * 2)}mm;height:{max(2.0, h - margin_mm * 2)}mm;'
            f'background:{bg};border:{border_w}mm solid {border_col};border-radius:{border_rad}mm;"></div>'
        )

    if el_type in {"company_logo", "image"}:
        bkey = el.get("bindingKey")
        bound_url = (context.get(f"{bkey}_url") or context.get(f"{bkey}_fileId")) if bkey else None
        raw_src = str(bound_url) if bound_url else str(style.get("src") or "").strip()
        if not raw_src:
            raw_src = resolve_text_bindings(
                str(el.get("content") or f"{{{{{bkey or 'business_logo'}}}}}"), context
            )
        data_uri = _resolve_image_data_uri(raw_src, attachment_data_uris)
        border_rad = float(style.get("borderRadius") or 2)
        obj_fit = "cover" if style.get("objectFit") == "cover" else "contain"
        img_pad = max(0.0, float(style.get("padding") or 0))
        img_bw = float(style.get("borderWidth") or 0)
        img_bc = _safe_css(style.get("borderColor"), "#CBD5E1")
        img_border = f"border:{img_bw * 0.25}mm solid {img_bc};" if img_bw > 0 else ""
        if data_uri:
            return (
                f'<div style="{pos_prefix}height:{h}mm;overflow:hidden;border-radius:{border_rad}mm;padding:{img_pad}mm;{img_border}">'
                f'<img src="{html.escape(data_uri)}" style="width:100%;height:100%;object-fit:{obj_fit};display:block;" /></div>'
            )
        initials = html.escape((biz_name or "BC")[:2].upper())
        return (
            f'<div style="{pos_prefix}height:{h}mm;'
            f'background:#F8FAFC;border:0.25mm solid #CBD5E1;border-radius:{border_rad}mm;'
            f'display:flex;align-items:center;justify-content:center;font-size:8pt;color:#475569;font-weight:700;">{initials}</div>'
        )

    if el_type == "qr_code":
        bkey = el.get("bindingKey")
        qr_raw = str(el.get("content") or (f"{{{{{bkey}}}}}" if bkey else "{{qr_payload}}"))
        qr_text = resolve_text_bindings(qr_raw, context).strip()
        if not qr_text or qr_text.startswith("{{"):
            qr_text = context["qr_payload"]
        qr_svg = generate_qr_svg(qr_text, str(el.get("errorCorrection") or "M"))
        side = min(w, h)
        qr_bg = _safe_css(style.get("backgroundColor"), "transparent")
        qr_pad = max(0.0, float(style.get("padding") or 0))
        qr_bw = float(style.get("borderWidth") or 0)
        qr_bc = _safe_css(style.get("borderColor"), "#CBD5E1")
        qr_rad = float(style.get("borderRadius") or 0)
        qr_bcss = f"border:{qr_bw * 0.25}mm solid {qr_bc};" if qr_bw > 0 else ""
        qr_pos = f"position:relative;margin-left:{x}mm;" if in_flow else f"position:absolute;left:{x}mm;top:{y}mm;"
        return (
            f'<div style="{qr_pos}width:{side}mm;height:{side}mm;background:{qr_bg};padding:{qr_pad}mm;border-radius:{qr_rad}mm;{qr_bcss}">{qr_svg}</div>'
        )

    if el_type == "barcode":
        bkey = el.get("bindingKey")
        bc_raw = str(el.get("content") or (f"{{{{{bkey}}}}}" if bkey else "{{barcode_value}}"))
        bc_text = resolve_text_bindings(bc_raw, context).strip()
        if not bc_text or bc_text.startswith("{{"):
            bc_text = document_number
        bc_svg = generate_code128_svg(bc_text)
        bc_bg = _safe_css(style.get("backgroundColor"), "transparent")
        bc_pad = max(0.0, float(style.get("padding") or 0))
        return (
            f'<div style="{pos_prefix}height:{h}mm;background:{bc_bg};padding:{bc_pad}mm;">{bc_svg}</div>'
        )

    if el_type == "repeating_table":
        rep_table_html, _ = _render_repeating_table(
            el=el,
            flat_fields=flat_fields,
            context=context,
            custom_fields=raw_custom,
            style=style,
            base_font=font_family,
        )
        flow_cls = ' class="flow-block"' if in_flow else ""
        return f'<div{flow_cls} style="{pos_prefix}margin-bottom:3mm;">{rep_table_html}</div>'

    if el_type == "product_table":
        table_html = _render_product_table(
            items=items,
            is_gst=is_gst,
            is_thermal=is_thermal,
            style=style,
            base_font=font_family,
        )
        flow_cls = ' class="flow-block"' if in_flow else ""
        return f'<div{flow_cls} style="{pos_prefix}margin-bottom:3mm;">{table_html}</div>'

    if el_type == "signature":
        bkey = el.get("bindingKey")
        sig_url = (context.get(f"{bkey}_url") or context.get(f"{bkey}_fileId")) if bkey else None
        if not sig_url and style.get("src"):
            sig_url = style.get("src")
        if not sig_url and context.get("authorized_signatory_signature"):
            sig_url = context.get("authorized_signatory_signature")
        raw_sig = resolve_text_bindings(
            str(el.get("content") if el.get("content") is not None else (f"{{{{{bkey}}}}}" if bkey else "")),
            context,
        )
        sig_uri = _resolve_image_data_uri(str(sig_url) if sig_url else raw_sig, attachment_data_uris)

        raw_looks_like_img = bool(
            raw_sig
            and (
                raw_sig.startswith(("/api/v1/files/", "data:image/"))
                or bool(re.fullmatch(r"[a-fA-F0-9-]{36}", raw_sig.strip()))
            )
        )
        if raw_sig and not raw_looks_like_img and not raw_sig.strip().startswith("{{"):
            caption_src = raw_sig
        else:
            caption_src = str(el.get("label") or "Authorized Signatory")

        caption_html = html.escape(caption_src).replace("\n", "<br/>")
        img_html = (
            f'<img src="{html.escape(sig_uri)}" style="max-height:{max(4.0, h - 7.0)}mm;max-width:100%;object-fit:contain;margin:0 auto 1mm auto;display:block;" />'
            if sig_uri
            else f'<div style="height:{max(4.0, h - 7.0)}mm;"></div>'
        )
        font_size = float(style.get("fontSize") or 8.5)
        color = _safe_css(style.get("color"), "#111827")
        sig_stack = _build_font_stack(style.get("fontFamily") or font_family)
        return (
            f'<div style="{pos_prefix}min-height:{h}mm;text-align:center;font-family:{sig_stack};">'
            f"{img_html}"
            f'<div style="border-top:0.3mm solid #94A3B8;padding-top:1mm;font-size:{font_size}pt;font-weight:600;color:{color};line-height:1.25;">{caption_html}</div>'
            f"</div>"
        )

    bkey = el.get("bindingKey")
    default_fallback = (
        "Page {{page_number}} of {{total_pages}}"
        if el_type == "page_number"
        else (f"{{{{{bkey}}}}}" if bkey else "")
    )
    raw_content = str(el.get("content") if el.get("content") is not None else default_fallback)
    content = (
        _render_quotation_body_content(context.get("quotation_body_content", ""))
        if bkey == "quotation_body_content"
        else resolve_safe_tokens(raw_content, context).replace("\n", "<br/>")
    )
    font_size = float(style.get("fontSize") or (8.0 if el_type in {"footer", "page_number", "label"} else 9.5))
    font_weight = _safe_css(style.get("fontWeight"), "600" if el_type in {"heading", "grand_total"} else "400")
    el_stack = _build_font_stack(style.get("fontFamily") or font_family)
    color = _safe_css(style.get("color"), "#111827")
    align = _safe_css(style.get("align"), "left")
    bg = _safe_css(style.get("backgroundColor"), "transparent")
    border_col = _safe_css(style.get("borderColor"), "#CBD5E1")
    border_w = max(0.0, float(style.get("borderWidth") or 0))
    border_rad = max(0.0, float(style.get("borderRadius") or 0))
    pad = max(0.0, float(style.get("padding") if style.get("padding") is not None else (2 if bg != "transparent" else 0)))
    margin_mm = max(0.0, float(style.get("margin") or 0))
    border_css = f"border:{border_w * 0.25}mm solid {border_col};" if border_w > 0 and border_col != "transparent" else ""

    if in_flow:
        return (
            f'<div class="flow-block" style="position:relative;margin:{margin_mm}mm 0 {margin_mm + 2}mm {x + margin_mm}mm;'
            f'width:{max(4.0, w - margin_mm * 2)}mm;min-height:{max(2.0, h - margin_mm * 2)}mm;'
            f"font-family:{el_stack};font-size:{font_size}pt;font-weight:{font_weight};color:{color};"
            f'text-align:{align};background:{bg};border-radius:{border_rad}mm;padding:{pad}mm;'
            f'{border_css}line-height:1.35;overflow-wrap:anywhere;word-break:break-word;">{content}</div>'
        )

    return (
        f'<div style="position:absolute;left:{x + margin_mm}mm;top:{y + margin_mm}mm;width:{max(4.0, w - margin_mm * 2)}mm;'
        f'min-height:{max(2.0, h - margin_mm * 2)}mm;'
        f"font-family:{el_stack};font-size:{font_size}pt;font-weight:{font_weight};color:{color};"
        f'text-align:{align};background:{bg};border-radius:{border_rad}mm;padding:{pad}mm;'
        f'{border_css}line-height:1.35;overflow-wrap:anywhere;word-break:break-word;">{content}</div>'
    )


def render_document_html(
    *,
    document_number: str,
    paper_config: dict[str, Any] | None,
    document_elements: list[dict[str, Any]],
    snapshot: dict[str, Any],
    form_fields: list[dict[str, Any]] | None = None,
    bindings: list[dict[str, Any]] | None = None,
    styling: dict[str, Any] | None = None,
    attachment_data_uris: dict[str, str] | None = None,
    is_preview: bool = False,
) -> str:
    paper = get_paper_dimensions(paper_config)
    width_mm = paper["widthMm"]
    height_mm = paper["heightMm"]
    margin_top = paper["marginTopMm"]
    margin_right = paper["marginRightMm"]
    margin_bottom = paper["marginBottomMm"]
    is_thermal = width_mm <= 90

    biz = snapshot.get("business") or {}
    cust = snapshot.get("customer") or {}
    meta = snapshot.get("meta") or {}
    totals = snapshot.get("totals") or {}
    raw_custom = snapshot.get("customFields") or {}

    bound_custom = resolve_bound_custom_values(
        form_fields=form_fields or [],
        bindings=bindings or [],
        values=raw_custom,
        context_data={
            "subtotal": totals.get("subtotal", 0),
            "discount": totals.get("totalDiscount", 0),
        },
    )

    grand_num = float(totals.get("grandTotal", 0) or 0)
    upi_id = str(biz.get("upiId") or ("billcraft@upi" if is_preview else ""))
    biz_name = str(biz.get("businessName") or biz.get("name") or ("BillCraft Business" if is_preview else ""))
    if upi_id:
        qr_payload = (
            f"upi://pay?pa={quote(upi_id)}&pn={quote(biz_name or 'BillCraft')}&am={grand_num:.2f}"
            f"&cu=INR&tn={quote(document_number)}"
        )
    else:
        qr_payload = f"BILLCRAFT|{document_number}|{biz_name}|{grand_num:.2f}"

    pay_mode_val = bound_custom.get("payment_mode") or meta.get("paymentMode") or ("NEFT / UPI" if is_preview else "")
    bank_val = str(biz.get("bankDetails") or "").strip()
    pay_details_parts = []
    if pay_mode_val:
        pay_details_parts.append(f"Mode: {pay_mode_val}")
    if upi_id:
        pay_details_parts.append(f"UPI: {upi_id}")
    if bank_val:
        pay_details_parts.append(bank_val)

    tax_total_num = totals.get("taxTotal")
    if tax_total_num is None:
        tax_total_num = float(totals.get("cgstTotal", 0) or 0) + float(totals.get("sgstTotal", 0) or 0) + float(totals.get("igstTotal", 0) or 0)

    context: dict[str, Any] = {
        **raw_custom,
        **bound_custom,
        "business_name": biz_name,
        "business_legal_name": biz.get("legalName") or biz_name,
        "business_trade_name": biz.get("tradeName") or biz_name,
        "business_type": biz.get("businessType", ""),
        "business_address": biz.get("address", ""),
        "business_city": biz.get("city", ""),
        "business_state": biz.get("state") or ("Gujarat" if is_preview else ""),
        "business_state_code": biz.get("stateCode") or ("24" if is_preview else ""),
        "business_pincode": biz.get("pincode", ""),
        "business_phone": biz.get("phone", ""),
        "business_email": biz.get("email", ""),
        "business_website": biz.get("website", ""),
        "business_gstin": biz.get("gstin", ""),
        "business_pan": biz.get("pan", ""),
        "business_bank_details": bank_val,
        "business_upi": upi_id,
        "business_logo": biz.get("logoUrl", ""),
        "authorized_signatory_name": biz.get("authorizedSignatoryName", ""),
        "authorized_signatory_designation": biz.get("authorizedSignatoryDesignation", ""),
        "authorized_signatory_signature": biz.get("signatureUrl", ""),
        "customer_name": cust.get("customerName") or cust.get("businessName", ""),
        "customer_address": cust.get("billingAddress", ""),
        "customer_phone": cust.get("phone", ""),
        "customer_email": cust.get("email", ""),
        "customer_gstin": cust.get("gstin") or ("Unregistered" if is_preview else ""),
        "customer_pan": cust.get("pan", ""),
        "customer_state": cust.get("state", ""),
        "customer_state_code": cust.get("stateCode", ""),
        "invoice_number": document_number,
        "invoice_date": meta.get("issueDate", ""),
        "due_date": meta.get("dueDate", meta.get("validUntil", "")),
        "reference_number": bound_custom.get("reference_number") or meta.get("referenceNumber") or ("-" if is_preview else ""),
        "payment_mode": pay_mode_val,
        "payment_details": " | ".join(pay_details_parts),
        "place_of_supply": meta.get("placeOfSupply") or biz.get("state") or ("Gujarat" if is_preview else ""),
        "subtotal": format_inr(totals.get("subtotal", 0)),
        "discount": format_inr(totals.get("totalDiscount", 0)),
        "cgst": format_inr(totals.get("cgstTotal", 0)),
        "sgst": format_inr(totals.get("sgstTotal", 0)),
        "igst": format_inr(totals.get("igstTotal", 0)),
        "tax_total": format_inr(tax_total_num),
        "round_off": format_inr(totals.get("roundOff", 0)),
        "grand_total": format_inr(totals.get("grandTotal", 0)),
        "amount_in_words": totals.get("amountInWords", ""),
        "terms_and_conditions": meta.get("termsAndConditions") or biz.get("defaultTerms") or "",
        "quotation_body_content": meta.get("bodyContent") or "",
        "qr_payload": qr_payload,
        "barcode_value": document_number,
    }

    normalized_elements = [_normalize_element(el) for el in document_elements if isinstance(el, dict)]
    flat_fields = [x["field"] for x in flatten_form_fields(form_fields or [])]
    pages = sorted({int(el.get("page", 1)) for el in normalized_elements} or {1})
    items = snapshot.get("items") or []
    is_gst = bool(snapshot.get("isGst", True))
    font_family = _safe_css((styling or {}).get("fontFamily"), "Plus Jakarta Sans")
    body_font_stack = _build_font_stack(font_family)

    page_blocks: list[str] = []
    any_flow_page = False

    for page_idx, p in enumerate(pages, start=1):
        page_ctx = {
            **context,
            "page_number": str(page_idx),
            "total_pages": str(len(pages)),
        }
        page_els = [
            el for el in normalized_elements
            if int(el.get("page", 1)) == p and el.get("visible") is not False
        ]

        # Determine if any element on this page requires multi-page flow instead of fixed clipping
        flow_element_ids: set[int] = set()
        has_below_elements_cache: dict[int, bool] = {}
        for idx_el, el in enumerate(page_els):
            el_type = el.get("type", "custom_text")
            el_x = float(el.get("x", 0) or 0)
            el_y = float(el.get("y", 0) or 0)
            el_w = min(max(4.0, float(el.get("width", 40) or 40)), width_mm)
            el_h = max(2.0, float(el.get("height", 8) or 8))
            has_below = any(
                float(other.get("y", 0) or 0) >= el_y + min(el_h, 25.0) - 2.0
                and other is not el
                and not (other.get("type") in {"rectangle", "border"} and float(other.get("height", 0) or 0) >= height_mm * 0.65)
                for other in page_els
            )
            has_below_elements_cache[idx_el] = has_below

            if el_type == "product_table":
                row_h = 5.5 if is_thermal else 7.2
                est_h = 8.0 + len(items) * row_h
                if (el_y + est_h > height_mm - max(margin_bottom, 4.0)) or (has_below and est_h > el_h + 2.0):
                    flow_element_ids.add(idx_el)
            elif el_type == "repeating_table":
                _, rep_count = _render_repeating_table(
                    el=el,
                    flat_fields=flat_fields,
                    context=page_ctx,
                    custom_fields=raw_custom,
                    style=el.get("style") or {},
                    base_font=font_family,
                )
                est_h = 8.0 + max(1, rep_count) * 7.2
                if (el_y + est_h > height_mm - max(margin_bottom, 4.0)) or (has_below and est_h > el_h + 2.0):
                    flow_element_ids.add(idx_el)
            elif el_type not in {"divider", "line", "rectangle", "border", "company_logo", "image", "qr_code", "barcode", "signature"}:
                bkey = el.get("bindingKey")
                raw_text = str(el.get("content") if el.get("content") is not None else (f"{{{{{bkey}}}}}" if bkey else ""))
                resolved_text = resolve_text_bindings(raw_text, page_ctx)
                est_h = _estimate_text_height_mm(
                    resolved_text,
                    el_w,
                    float((el.get("style") or {}).get("fontSize") or 9.5),
                )
                if (el_y + est_h > height_mm - max(margin_bottom, 4.0)) or (has_below and est_h > el_h + 6.0):
                    flow_element_ids.add(idx_el)

        if not flow_element_ids:
            els_html = [
                _render_element_inner(
                    el=el,
                    document_number=document_number,
                    width_mm=width_mm,
                    is_gst=is_gst,
                    is_thermal=is_thermal,
                    items=items,
                    flat_fields=flat_fields,
                    context=page_ctx,
                    raw_custom=raw_custom,
                    attachment_data_uris=attachment_data_uris,
                    font_family=font_family,
                    biz_name=biz_name,
                    in_flow=False,
                )
                for el in page_els
            ]
            page_blocks.append(f'<section class="page">{"".join(els_html)}</section>')
            continue

        any_flow_page = True
        indexed_els = sorted(enumerate(page_els), key=lambda pair: float(pair[1].get("y", 0) or 0))
        segments: list[str] = []
        pending_static: list[dict[str, Any]] = []
        is_first_band = True

        def _flush_static_band(band_els: list[dict[str, Any]], anchor_top_zero: bool) -> str:
            if not band_els:
                return ""
            min_y = 0.0 if anchor_top_zero else min(float(e.get("y", 0) or 0) for e in band_els)
            max_bottom = max(
                (float(e.get("y", 0) or 0) - min_y) + max(2.0, float(e.get("height", 8) or 8))
                for e in band_els
            )
            band_inner = "".join(
                _render_element_inner(
                    el=e,
                    document_number=document_number,
                    width_mm=width_mm,
                    is_gst=is_gst,
                    is_thermal=is_thermal,
                    items=items,
                    flat_fields=flat_fields,
                    context=page_ctx,
                    raw_custom=raw_custom,
                    attachment_data_uris=attachment_data_uris,
                    font_family=font_family,
                    biz_name=biz_name,
                    in_flow=False,
                    top_override_mm=(float(e.get("y", 0) or 0) - min_y),
                )
                for e in band_els
            )
            keep_together = "break-inside:avoid;page-break-inside:avoid;" if (not anchor_top_zero and max_bottom <= height_mm * 0.45) else ""
            top_gap = "" if anchor_top_zero else "margin-top:3mm;"
            return f'<div style="position:relative;width:{width_mm}mm;height:{max_bottom + 2.0}mm;{keep_together}{top_gap}">{band_inner}</div>'

        for orig_idx, el in indexed_els:
            el_type = el.get("type", "custom_text")
            el_h = float(el.get("height", 8) or 8)
            el_w = float(el.get("width", 40) or 40)
            # Omit full-page decorative border/background frames in overflow flow mode so multi-page breaks stay clean
            if el_type in {"rectangle", "border"} and el_h >= height_mm * 0.65 and el_w >= width_mm * 0.65:
                continue

            if orig_idx in flow_element_ids:
                if pending_static:
                    segments.append(_flush_static_band(pending_static, is_first_band))
                    pending_static = []
                    is_first_band = False
                elif is_first_band:
                    top_pad = max(0.0, float(el.get("y", 0) or 0))
                    if top_pad > 0:
                        segments.append(f'<div style="height:{top_pad}mm;"></div>')
                    is_first_band = False

                segments.append(
                    _render_element_inner(
                        el=el,
                        document_number=document_number,
                        width_mm=width_mm,
                        is_gst=is_gst,
                        is_thermal=is_thermal,
                        items=items,
                        flat_fields=flat_fields,
                        context=page_ctx,
                        raw_custom=raw_custom,
                        attachment_data_uris=attachment_data_uris,
                        font_family=font_family,
                        biz_name=biz_name,
                        in_flow=True,
                    )
                )
            else:
                pending_static.append(el)

        if pending_static:
            segments.append(_flush_static_band(pending_static, is_first_band))

        page_blocks.append(f'<section class="page-flow">{"".join(segments)}</section>')

    if any_flow_page:
        cont_top = max(margin_top, 4.0 if is_thermal else 8.0)
        cont_bottom = max(margin_bottom, 6.0 if is_thermal else 10.0)
        footer_font_pt = 6.0 if is_thermal else 7.5
        page_css = (
            f"@page {{ size: {width_mm}mm {height_mm}mm; margin: {cont_top}mm 0 {cont_bottom}mm 0; "
            f"@bottom-right {{ content: \"Page \" counter(page) \" of \" counter(pages); "
            f"font-family: {body_font_stack}; font-size: {footer_font_pt}pt; color: #64748B; "
            f"padding-right: {margin_right}mm; padding-bottom: 2.5mm; }} }}\n"
            f"  @page :first {{ margin-top: 0mm; }}"
        )
    else:
        page_css = f"@page {{ size: {width_mm}mm {height_mm}mm; margin: 0; }}"

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  {page_css}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: {body_font_stack}; color: #111827; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .page {{ position: relative; width: {width_mm}mm; height: {height_mm}mm; page-break-after: always; break-after: page; overflow: hidden; background: #FFFFFF; }}
  .page:last-child {{ page-break-after: auto; break-after: auto; }}
  .page-flow {{ position: relative; width: {width_mm}mm; page-break-after: always; break-after: page; overflow: visible; background: #FFFFFF; }}
  .page-flow:last-child {{ page-break-after: auto; break-after: auto; }}
  .items-table {{ width: 100%; border-collapse: collapse; }}
  .items-table thead {{ display: table-header-group; }}
  .items-table tr {{ break-inside: avoid; page-break-inside: avoid; }}
  .items-table th, .items-table td {{ padding: {'1mm 1.2mm' if is_thermal else '1.5mm 2mm'}; border-bottom: 0.2mm solid #E2E8F0; text-align: left; vertical-align: top; }}
  .items-table th.num, .items-table td.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .items-table th.ctr, .items-table td.ctr {{ text-align: center; width: 7mm; }}
  .items-table td.strong {{ font-weight: 700; }}
</style>
</head>
<body>
{''.join(page_blocks)}
</body>
</html>"""
