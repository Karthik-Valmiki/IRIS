from dataclasses import asdict, dataclass
from datetime import date
import re
from typing import Any

from app.services.ocr_pipeline import OcrToken

TOKEN_MIN_CONFIDENCE = 0.50
VERTICAL_IOU_THRESHOLD = 0.70
ANCHOR_MAX_LEVENSHTEIN = 2

STATUTORY_UNITS = {"g", "kg", "ml", "l", "n", "units"}
NON_STATUTORY_UNITS = {"lbs", "lb", "oz", "fl oz"}
UNIT_ALIASES = {
    "gms": "g",
    "gm": "g",
    "grams": "g",
    "gram": "g",
    "g": "g",
    "kgs": "kg",
    "kg": "kg",
    "kilograms": "kg",
    "ml": "ml",
    "millilitres": "ml",
    "milliliters": "ml",
    "l": "l",
    "ltr": "l",
    "ltrs": "l",
    "litres": "l",
    "liters": "l",
    "litre": "l",
    "liter": "l",
    "n": "N",
    "units": "units",
    "unit": "units",
    "pcs": "units",
}

ANCHOR_LEXICONS: dict[str, list[str]] = {
    "mrp": ["MRP", "M.R.P", "Max Ret Price", "Maximum Retail Price", "अधिकतम खुदरा मूल्य"],
    "net_quantity": ["Net Qty", "Net Vol", "Net Weight", "Net Wt", "शुद्ध मात्रा"],
    "manufacture_date": ["Mfg Date", "Mfd", "MFG DATE", "Packed", "Pkd Date", "निर्माण तिथि"],
    "expiry_date": ["Exp Date", "Best Before", "Use By", "समाप्ति तिथि"],
    "manufacturer": ["Mfg by", "Mfd by", "Manufactured by", "Packed by", "Marketed by", "निर्मित"],
    "consumer_care": ["Consumer Care", "Customer Care", "Helpline", "Toll Free"],
    "generic_name": ["Generic Name", "Commodity", "Product Name"],
}

MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


@dataclass(frozen=True)
class NormalizedToken:
    text: str
    bbox_norm: list[int]  # 1000x1000 normalized [x_min, y_min, x_max, y_max]
    confidence: float
    surface_layer: str


@dataclass(frozen=True)
class ExtractedFieldCandidate:
    field_name: str
    raw_value: str
    canonical_value: str | None
    unit: str | None
    si_base_value: float | None
    si_base_unit: str | None
    confidence: float
    bbox_norm: list[int]
    surface_layer: str
    status: str  # "VALID" | "MISSING" | "NON_COMPLIANT"
    violation_flag: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def levenshtein_distance(a: str, b: str) -> int:
    a, b = a.lower().strip(), b.lower().strip()
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def normalize_bbox(bbox: list[int], frame_w: int, frame_h: int) -> list[int]:
    if frame_w <= 0 or frame_h <= 0:
        return [0, 0, 0, 0]
    return [
        int(bbox[0] / frame_w * 1000),
        int(bbox[1] / frame_h * 1000),
        int(bbox[2] / frame_w * 1000),
        int(bbox[3] / frame_h * 1000),
    ]


def vertical_overlap(b1: list[int], b2: list[int]) -> float:
    h1 = max(1, b1[3] - b1[1])
    h2 = max(1, b2[3] - b2[1])
    inter = max(0, min(b1[3], b2[3]) - max(b1[1], b2[1]))
    return inter / float(min(h1, h2))


def build_logical_lines(tokens: list[NormalizedToken]) -> list[list[NormalizedToken]]:
    """Group tokens into logical lines via vertical IoU overlap > 0.70."""
    sorted_toks = sorted(tokens, key=lambda t: (t.bbox_norm[1], t.bbox_norm[0]))
    lines: list[list[NormalizedToken]] = []
    for tok in sorted_toks:
        placed = False
        for line in lines:
            if vertical_overlap(line[0].bbox_norm, tok.bbox_norm) > VERTICAL_IOU_THRESHOLD:
                line.append(tok)
                placed = True
                break
        if not placed:
            lines.append([tok])
    for line in lines:
        line.sort(key=lambda t: t.bbox_norm[0])
    return lines


def _matches_anchor(text: str, anchors: list[str]) -> str | None:
    norm_text = re.sub(r"[.:]", "", text.lower())
    words = re.findall(r"[\w]+", norm_text)
    for anchor in anchors:
        al = re.sub(r"[.:]", "", anchor.lower()).strip()
        if not al:
            continue
        if al in norm_text:
            return anchor
        # Scale Levenshtein tolerance by anchor length so short 3-char anchors (MRP, Mfd) don't cross-match
        max_dist = 1 if len(al) <= 4 else ANCHOR_MAX_LEVENSHTEIN
        anchor_len = len(al.split())
        for i in range(max(1, len(words) - anchor_len + 1)):
            chunk = " ".join(words[i : i + anchor_len])
            if levenshtein_distance(chunk, al) <= max_dist:
                return anchor
    return None


def _find_spatial_value(
    anchor_tok: NormalizedToken,
    all_tokens: list[NormalizedToken],
    eps_y: int = 35,
    eps_x: int = 80,
) -> NormalizedToken | None:
    ax1, ay1, ax2, ay2 = anchor_tok.bbox_norm
    ay_c = (ay1 + ay2) / 2.0
    ax_c = (ax1 + ax2) / 2.0

    best_tok: NormalizedToken | None = None
    best_dist = float("inf")
    for cand in all_tokens:
        if cand is anchor_tok or cand.surface_layer != anchor_tok.surface_layer:
            continue
        cx1, cy1, cx2, cy2 = cand.bbox_norm
        cy_c = (cy1 + cy2) / 2.0
        cx_c = (cx1 + cx2) / 2.0

        # Horizontal right on same line
        if cx1 >= ax2 - 5 and abs(cy_c - ay_c) <= eps_y:
            dist = cx1 - ax2
            if dist < best_dist:
                best_dist = dist
                best_tok = cand
        # Vertical below
        elif cy1 >= ay2 - 5 and abs(cx_c - ax_c) <= eps_x:
            dist = (cy1 - ay2) + abs(cx_c - ax_c) * 0.5
            if dist < best_dist:
                best_dist = dist
                best_tok = cand
    return best_tok


def normalize_mrp(raw: str) -> tuple[str | None, str | None, str, str | None]:
    m = re.search(r"(?:Rs\.?|₹|\bMRP\b)\s*[.:/-]?\s*(\d+(?:\.\d{1,2})?)", raw, re.IGNORECASE)
    if not m:
        m = re.search(r"(\d+(?:\.\d{1,2})?)", raw)
    if not m:
        return None, None, "MISSING", None
    val = f"{float(m.group(1)):.2f}"
    return val, "INR", "VALID", None


def normalize_net_quantity(raw: str) -> tuple[str | None, str | None, float | None, str | None, str, str | None]:
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*(fl\s*oz|lbs|lb|oz|kg|kgs|kilograms|gms|gm|grams|gram|g|ml|millilitres|milliliters|ltrs|ltr|litres|liters|litre|liter|l|units|unit|pcs|N)\b",
        raw,
        re.IGNORECASE,
    )
    if not m:
        # Check if numeric is present without unit
        num_only = re.search(r"\b(\d+(?:\.\d+)?)\b", raw)
        if num_only:
            return num_only.group(1), None, None, None, "NON_COMPLIANT", "NON_STANDARD_UNIT_DECLARATION"
        return None, None, None, None, "MISSING", None

    num = float(m.group(1))
    raw_unit = re.sub(r"\s+", " ", m.group(2).strip().lower())
    if raw_unit in NON_STATUTORY_UNITS:
        return str(num), raw_unit, None, None, "NON_COMPLIANT", "NON_STANDARD_UNIT_DECLARATION"

    unit = UNIT_ALIASES.get(raw_unit, raw_unit)
    if unit.lower() not in STATUTORY_UNITS:
        return str(num), raw_unit, None, None, "NON_COMPLIANT", "NON_STANDARD_UNIT_DECLARATION"

    si_val = num
    si_unit = unit
    if unit == "kg":
        si_val = num * 1000.0
        si_unit = "g"
    elif unit == "l":
        si_val = num * 1000.0
        si_unit = "ml"

    return f"{num:g}", unit, round(si_val, 4), si_unit, "VALID", None


def normalize_date(raw: str, *, forbid_future: bool = False, today: date | None = None) -> tuple[str | None, str, str | None]:
    ref_today = today or date.today()
    iso_val: str | None = None

    # ISO YYYY-MM-DD
    m_iso = re.search(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})\b", raw)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        try:
            iso_val = date(y, mo, d).isoformat()
        except ValueError:
            iso_val = None

    # DD/MM/YYYY or MM/YYYY
    if iso_val is None:
        m_dmy = re.search(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{2,4})\b", raw)
        if m_dmy:
            d, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
            if y < 100:
                y += 2000
            try:
                iso_val = date(y, mo, d).isoformat()
            except ValueError:
                iso_val = None

    if iso_val is None:
        m_my = re.search(r"\b(\d{1,2})[-/](20\d{2})\b", raw)
        if m_my:
            mo, y = int(m_my.group(1)), int(m_my.group(2))
            if 1 <= mo <= 12:
                iso_val = date(y, mo, 1).isoformat()

    if iso_val is None:
        m_mon = re.search(r"\b([A-Za-z]{3,9})\s+(20\d{2})\b", raw)
        if m_mon:
            mo = MONTH_MAP.get(m_mon.group(1).lower())
            y = int(m_mon.group(2))
            if mo:
                iso_val = date(y, mo, 1).isoformat()

    if iso_val is None:
        return None, "MISSING", None

    if forbid_future and date.fromisoformat(iso_val) > ref_today:
        return iso_val, "NON_COMPLIANT", "POST_DATED_PACKAGING"

    return iso_val, "VALID", None


def extract_fields_from_tokens(
    tokens: list[OcrToken],
    frame_w: int,
    frame_h: int,
    *,
    today: date | None = None,
) -> list[ExtractedFieldCandidate]:
    """Stage 4: Noise filter -> 1000x1000 norm -> line clustering -> anchor + K-NN -> canonical normalization."""
    filtered = [
        NormalizedToken(
            text=t.text.strip(),
            bbox_norm=normalize_bbox(t.bbox, frame_w, frame_h),
            confidence=t.confidence,
            surface_layer=t.surface_layer,
        )
        for t in tokens
        if t.confidence >= TOKEN_MIN_CONFIDENCE and t.text.strip()
    ]

    lines = build_logical_lines(filtered)
    candidates: list[ExtractedFieldCandidate] = []

    # Also detect barcode (EAN-13 / UPC-A)
    for tok in filtered:
        m_bar = re.search(r"\b(\d{12,14})\b", tok.text)
        if m_bar:
            candidates.append(
                ExtractedFieldCandidate(
                    field_name="barcode",
                    raw_value=m_bar.group(1),
                    canonical_value=m_bar.group(1),
                    unit=None,
                    si_base_value=None,
                    si_base_unit=None,
                    confidence=tok.confidence,
                    bbox_norm=tok.bbox_norm,
                    surface_layer=tok.surface_layer,
                    status="VALID",
                )
            )

    # Sort (field_name, anchor) by anchor length descending so specific anchors ("Mfd by") beat short ones ("Mfd")
    ranked_anchors = sorted(
        ((fname, anchor) for fname, alist in ANCHOR_LEXICONS.items() for anchor in alist),
        key=lambda pair: len(pair[1]),
        reverse=True,
    )

    for line in lines:
        for tok in line:
            for field_name, anchor in ranked_anchors:
                matched_anchor = _matches_anchor(tok.text, [anchor])
                if not matched_anchor:
                    continue

                # Check if value is inline in the same token after the anchor
                anchor_pattern = r"[\s.:/-]*".join(re.escape(ch) for ch in re.sub(r"[.:]", "", matched_anchor))
                stripped = re.sub(anchor_pattern, "", tok.text, flags=re.IGNORECASE).strip(" :.-")
                is_numeric_field = field_name in ("mrp", "net_quantity", "manufacture_date", "expiry_date")
                has_inline_val = (
                    any(ch.isdigit() for ch in stripped)
                    if is_numeric_field
                    else (len(stripped) >= 2 and any(ch.isalnum() for ch in stripped))
                )
                val_tok = tok if has_inline_val else None
                if val_tok is None:
                    val_tok = _find_spatial_value(tok, filtered)

                if val_tok is None:
                    continue

                raw_val = val_tok.text
                conf = min(tok.confidence, val_tok.confidence)

                if field_name == "mrp":
                    cval, unit, status, vflag = normalize_mrp(raw_val)
                    candidates.append(
                        ExtractedFieldCandidate(
                            field_name="mrp",
                            raw_value=raw_val,
                            canonical_value=cval,
                            unit=unit,
                            si_base_value=float(cval) if cval else None,
                            si_base_unit=unit,
                            confidence=conf,
                            bbox_norm=val_tok.bbox_norm,
                            surface_layer=val_tok.surface_layer,
                            status=status,
                            violation_flag=vflag,
                        )
                    )
                elif field_name == "net_quantity":
                    cval, unit, si_val, si_unit, status, vflag = normalize_net_quantity(raw_val)
                    candidates.append(
                        ExtractedFieldCandidate(
                            field_name="net_quantity",
                            raw_value=raw_val,
                            canonical_value=cval,
                            unit=unit,
                            si_base_value=si_val,
                            si_base_unit=si_unit,
                            confidence=conf,
                            bbox_norm=val_tok.bbox_norm,
                            surface_layer=val_tok.surface_layer,
                            status=status,
                            violation_flag=vflag,
                        )
                    )
                elif field_name in ("manufacture_date", "expiry_date"):
                    cval, status, vflag = normalize_date(
                        raw_val,
                        forbid_future=(field_name == "manufacture_date"),
                        today=today,
                    )
                    candidates.append(
                        ExtractedFieldCandidate(
                            field_name=field_name,
                            raw_value=raw_val,
                            canonical_value=cval,
                            unit="ISO_DATE",
                            si_base_value=None,
                            si_base_unit=None,
                            confidence=conf,
                            bbox_norm=val_tok.bbox_norm,
                            surface_layer=val_tok.surface_layer,
                            status=status,
                            violation_flag=vflag,
                        )
                    )
                else:
                    clean_text = stripped if val_tok is tok else raw_val
                    candidates.append(
                        ExtractedFieldCandidate(
                            field_name=field_name,
                            raw_value=raw_val,
                            canonical_value=clean_text,
                            unit=None,
                            si_base_value=None,
                            si_base_unit=None,
                            confidence=conf,
                            bbox_norm=val_tok.bbox_norm,
                            surface_layer=val_tok.surface_layer,
                            status="VALID",
                        )
                    )
                break  # One token matches at most one anchor field

    return candidates
