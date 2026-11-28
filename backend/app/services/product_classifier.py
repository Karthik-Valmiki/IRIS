from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import BarcodeRegistry

CATEGORY_LEXICONS: dict[str, list[str]] = {
    "FOOD_BEVERAGE_PACKAGED": [
        "ingredients", "nutritional information", "kcal", "fssai", "best before", "veg logo",
        "nutrition", "protein", "carbohydrate", "sugar",
    ],
    "COSMETICS": [
        "shampoo", "lotion", "serum", "dermatologically tested", "ml", "fl oz",
        "cosmetic", "skin", "hair", "apply",
    ],
    "ELECTRONICS": [
        "voltage", "watts", "serial no", "import date", "model no", "bis",
        "hz", "watt", "adapter", "warranty",
    ],
}

CLASSIFY_HIGH_CONF = 0.85
CLASSIFY_MIN_DELTA = 0.20
CLASSIFY_MIN_SCORE = 0.60


@dataclass(frozen=True)
class ClassificationResult:
    resolved: bool
    category_id: str | None
    confidence: float
    method: str  # "barcode" | "lexicon"
    reason: str | None = None
    candidates: list[dict[str, float | str]] | None = None


def classify_product(
    db: Session,
    *,
    barcodes: list[str],
    all_texts: list[str],
) -> ClassificationResult:
    """Stage 7: Layer 1 Barcode lookup, then Layer 2 keyword lexicon matching."""
    # Layer 1: Authoritative Barcode / GTIN lookup
    for code in barcodes:
        row = db.query(BarcodeRegistry).filter(BarcodeRegistry.gtin == code.strip()).first()
        if row:
            return ClassificationResult(
                resolved=True,
                category_id=row.category_id,
                confidence=1.0,
                method="barcode",
            )

    # Layer 2: Keyword lexicon matching
    blob = " ".join(all_texts).lower()
    raw_scores: dict[str, int] = {}
    for cat_id, keywords in CATEGORY_LEXICONS.items():
        hits = sum(1 for kw in keywords if kw in blob)
        if hits > 0:
            raw_scores[cat_id] = hits

    if not raw_scores:
        return ClassificationResult(
            resolved=False,
            category_id=None,
            confidence=0.0,
            method="lexicon",
            reason="CATEGORY_UNIDENTIFIED",
            candidates=[],
        )

    total_hits = sum(raw_scores.values())
    norm_scores = sorted(
        ((cat, round(cnt / float(total_hits), 4)) for cat, cnt in raw_scores.items()),
        key=lambda x: x[1],
        reverse=True,
    )
    top1_cat, top1_score = norm_scores[0]
    top2_score = norm_scores[1][1] if len(norm_scores) > 1 else 0.0
    delta = top1_score - top2_score

    candidates = [{"category_id": c, "score": s} for c, s in norm_scores]

    if top1_score < CLASSIFY_MIN_SCORE:
        return ClassificationResult(
            resolved=False,
            category_id=None,
            confidence=top1_score,
            method="lexicon",
            reason="CATEGORY_UNIDENTIFIED",
            candidates=candidates,
        )

    if top1_score >= CLASSIFY_HIGH_CONF and delta >= CLASSIFY_MIN_DELTA:
        return ClassificationResult(
            resolved=True,
            category_id=top1_cat,
            confidence=top1_score,
            method="lexicon",
            candidates=candidates,
        )

    return ClassificationResult(
        resolved=False,
        category_id=None,
        confidence=top1_score,
        method="lexicon",
        reason="AMBIGUOUS_CATEGORY",
        candidates=candidates,
    )
