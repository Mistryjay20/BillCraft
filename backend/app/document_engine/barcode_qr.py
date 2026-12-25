"""Pure-Python SVG QR code (via segno) and Code128B barcode generators for print-ready PDFs."""

import html
import io
import segno

# Standard Code 128 patterns (107 codes: 0-102 data/fn, 103 Start A, 104 Start B, 105 Start C, 106 Stop)
_CODE128_PATTERNS = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312",
    "132212", "221213", "221312", "231212", "112232", "122132", "122231", "113222",
    "123122", "123221", "223211", "221132", "221231", "213212", "223112", "312131",
    "311222", "321122", "321221", "312212", "322112", "322211", "212123", "212321",
    "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121",
    "313121", "211331", "231131", "213113", "213311", "213131", "311123", "311321",
    "331121", "312113", "312311", "332111", "314111", "221411", "431111", "111224",
    "111422", "121124", "121421", "141122", "141221", "112214", "112412", "122114",
    "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112",
    "421211", "212141", "214121", "412121", "111143", "111341", "131141", "114113",
    "114311", "411113", "411311", "113141", "114131", "311141", "411131", "211412",
    "211214", "211232", "2331112",
]


def generate_qr_svg(data: str, error_correction: str = "M") -> str:
    """Renders an inline SVG QR code with a standard quiet zone and no network access."""
    ec = str(error_correction or "M").strip().upper()
    if ec not in {"L", "M", "Q", "H"}:
        ec = "M"
    qr = segno.make(data or "BillCraft", error=ec.lower())
    buf = io.BytesIO()
    qr.save(buf, kind="svg", border=2, xmldecl=False, nl=False, dark="#111827", light="#FFFFFF")
    svg = buf.getvalue().decode("utf-8")
    return svg.replace(
        "<svg ",
        '<svg preserveAspectRatio="xMidYMid meet" style="width:100%;height:100%;display:block;" ',
        1,
    )


def generate_code128_svg(text: str) -> str:
    """Renders a scannable Code128B inline SVG barcode with leading/trailing quiet zones."""
    clean = "".join(ch for ch in (text or "BILLCRAFT") if 32 <= ord(ch) <= 126)
    if not clean:
        clean = "BILLCRAFT"

    codes = [104]  # Start Code B
    checksum = 104
    for pos, ch in enumerate(clean, start=1):
        val = ord(ch) - 32
        codes.append(val)
        checksum += pos * val
    codes.append(checksum % 103)
    codes.append(106)  # Stop

    bars: list[tuple[int, int]] = []
    cursor = 0
    for code in codes:
        pattern = _CODE128_PATTERNS[code]
        is_bar = True
        for digit in pattern:
            width = int(digit)
            if is_bar:
                bars.append((cursor, width))
            cursor += width
            is_bar = not is_bar

    quiet_zone = 10
    rects = "".join(f'<rect x="{x}" y="0" width="{w}" height="40" fill="#111827"/>' for x, w in bars)
    safe_label = html.escape(clean)
    return (
        f'<div style="width:100%;height:100%;display:flex;flex-direction:column;justify-content:space-between;align-items:center;background:#FFFFFF;">'
        f'<svg viewBox="-{quiet_zone} 0 {cursor + quiet_zone * 2} 40" preserveAspectRatio="none" '
        f'style="width:100%;height:calc(100% - 3.6mm);display:block;">{rects}</svg>'
        f'<div style="font-family:\'JetBrains Mono\',\'DejaVu Sans Mono\',\'Liberation Mono\',monospace;'
        f'font-size:6.8pt;letter-spacing:0.3pt;color:#111827;line-height:1.1;text-align:center;">{safe_label}</div>'
        f"</div>"
    )
