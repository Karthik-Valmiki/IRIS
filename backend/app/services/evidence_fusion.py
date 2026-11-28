from dataclasses import asdict, dataclass
import re
from typing import Any

from app.services.field_extractor import levenshtein_distance

CONF_DELTA_AUTO_SELECT = 0.35
MIN_AUTO_SELECT_CONF = 0.75


@dataclass(frozen=True)
class FieldInput:
    field_name: str
    raw_value: str
    canonical_value: str | None
    unit: str | None
    si_base_value: float | None
    si_base_unit: str | None
    confidence: float
    bbox_norm: list[int] | None
    surface_layer: str
    status: str
    image_id: str | None = None


@dataclass(frozen=True)
class FusedEvidenceNode:
    field_name: str
    resolution_status: str  # CONSENSUS_MATCH | LEGAL_VIOLATION | UNRESOLVED_AMBIGUITY | MISSING
    resolved_value: str | None
    unit: str | None
    si_base_value: float | None
    si_base_unit: str | None
    confidence: float
    candidates: list[dict[str, Any]]
    conflict_detail: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FusionOutput:
    nodes: list[FusedEvidenceNode]
    tamper_detected: bool
    tamper_reason: str | None
    immediate_violation: str | None
    has_unresolved_conflict: bool


def _deduplicate_candidates(field_name: str, items: list[FieldInput]) -> list[FieldInput]:
    """Stage 1: Merge duplicate candidates on the same surface layer.

    Numeric/date fields require exact canonical equality (so 100.00 vs 120.00 are never merged);
    free-text fields allow Levenshtein <= 1.
    """
    exact_fields = {"mrp", "net_quantity", "manufacture_date", "expiry_date", "font_height_mm"}
    clusters: list[FieldInput] = []
    for cand in items:
        cval = (cand.canonical_value or cand.raw_value).strip()
        merged = False
        for idx, existing in enumerate(clusters):
            if existing.surface_layer != cand.surface_layer:
                continue
            eval_str = (existing.canonical_value or existing.raw_value).strip()
            if field_name in exact_fields:
                is_same = cval.lower() == eval_str.lower()
            else:
                is_same = levenshtein_distance(cval, eval_str) <= 1
            if is_same:
                if cand.confidence > existing.confidence:
                    clusters[idx] = cand
                merged = True
                break
        if not merged:
            clusters.append(cand)
    return clusters


def _numeric_or_none(val: str | None) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except ValueError:
        return None


def fuse_multi_image_evidence(
    fields: list[FieldInput],
    *,
    raw_texts: list[str] | None = None,
) -> FusionOutput:
    """Stage 5: Four-stage deterministic resolution waterfall."""
    by_field: dict[str, list[FieldInput]] = {}
    for f in fields:
        by_field.setdefault(f.field_name, []).append(f)

    all_text_blob = " ".join(raw_texts or []).lower()
    has_multipack_indicator = bool(
        re.search(r"(pack\s+of\s+\d+|\d+\s*[x×]\s*\d+\s*(g|kg|ml|l))", all_text_blob)
    )

    nodes: list[FusedEvidenceNode] = []
    tamper_detected = False
    tamper_reason: str | None = None
    immediate_violation: str | None = None
    has_unresolved_conflict = False

    for field_name, raw_cands in by_field.items():
        # Check for immediate field-level violations from Stage 4
        non_compliant = [c for c in raw_cands if c.status in ("NON_STANDARD_UNIT_DECLARATION", "POST_DATED_PACKAGING", "NON_COMPLIANT")]
        if non_compliant:
            first_bad = non_compliant[0]
            immediate_violation = immediate_violation or first_bad.status
            nodes.append(
                FusedEvidenceNode(
                    field_name=field_name,
                    resolution_status="LEGAL_VIOLATION",
                    resolved_value=first_bad.canonical_value,
                    unit=first_bad.unit,
                    si_base_value=first_bad.si_base_value,
                    si_base_unit=first_bad.si_base_unit,
                    confidence=first_bad.confidence,
                    candidates=[asdict(c) for c in raw_cands],
                    conflict_detail={"violation": first_bad.status},
                )
            )
            continue

        deduped = _deduplicate_candidates(field_name, raw_cands)

        # Stage 2: Surface Hierarchy / Over-stickering check (MRP sticker > primary)
        if field_name == "mrp":
            primary_cands = [c for c in deduped if c.surface_layer == "PRIMARY"]
            sticker_cands = [c for c in deduped if c.surface_layer == "STICKER_OVERLAY"]
            if primary_cands and sticker_cands:
                p_val = _numeric_or_none(primary_cands[0].canonical_value)
                s_val = _numeric_or_none(sticker_cands[0].canonical_value)
                if p_val is not None and s_val is not None and s_val > p_val:
                    tamper_detected = True
                    tamper_reason = "ILLEGAL_PRICE_OVERSTICKERING"
                    immediate_violation = "ILLEGAL_PRICE_OVERSTICKERING"
                    nodes.append(
                        FusedEvidenceNode(
                            field_name="mrp",
                            resolution_status="LEGAL_VIOLATION",
                            resolved_value=sticker_cands[0].canonical_value,
                            unit="INR",
                            si_base_value=s_val,
                            si_base_unit="INR",
                            confidence=sticker_cands[0].confidence,
                            candidates=[asdict(c) for c in deduped],
                            conflict_detail={
                                "violation": "ILLEGAL_PRICE_OVERSTICKERING",
                                "primary_mrp": p_val,
                                "sticker_mrp": s_val,
                            },
                        )
                    )
                    continue

        # Stage 3: Packaging Hierarchy Mapping (PRIMARY vs OUTER_CARTON)
        if field_name == "net_quantity":
            layers = {c.surface_layer for c in deduped}
            if "PRIMARY" in layers and "OUTER_CARTON" in layers and has_multipack_indicator:
                primary_q = next(c for c in deduped if c.surface_layer == "PRIMARY")
                outer_q = next(c for c in deduped if c.surface_layer == "OUTER_CARTON")
                nodes.append(
                    FusedEvidenceNode(
                        field_name="net_quantity",
                        resolution_status="CONSENSUS_MATCH",
                        resolved_value=primary_q.canonical_value,
                        unit=primary_q.unit,
                        si_base_value=primary_q.si_base_value,
                        si_base_unit=primary_q.si_base_unit,
                        confidence=primary_q.confidence,
                        candidates=[asdict(c) for c in deduped],
                        conflict_detail={
                            "packaging_hierarchy": "MULTI_PACK",
                            "inner_unit_net_qty": primary_q.canonical_value,
                            "outer_pack_net_qty": outer_q.canonical_value,
                        },
                    )
                )
                continue

        # Single deduplicated candidate -> Consensus Match
        if len(deduped) == 1:
            only = deduped[0]
            nodes.append(
                FusedEvidenceNode(
                    field_name=field_name,
                    resolution_status="CONSENSUS_MATCH" if only.canonical_value is not None else "MISSING",
                    resolved_value=only.canonical_value,
                    unit=only.unit,
                    si_base_value=only.si_base_value,
                    si_base_unit=only.si_base_unit,
                    confidence=only.confidence,
                    candidates=[asdict(only)],
                )
            )
            continue

        # Stage 4: Confidence Delta Check
        ranked = sorted(deduped, key=lambda c: c.confidence, reverse=True)
        top1, top2 = ranked[0], ranked[1]
        delta_conf = top1.confidence - top2.confidence
        if delta_conf > CONF_DELTA_AUTO_SELECT and top1.confidence >= MIN_AUTO_SELECT_CONF:
            nodes.append(
                FusedEvidenceNode(
                    field_name=field_name,
                    resolution_status="CONSENSUS_MATCH",
                    resolved_value=top1.canonical_value,
                    unit=top1.unit,
                    si_base_value=top1.si_base_value,
                    si_base_unit=top1.si_base_unit,
                    confidence=top1.confidence,
                    candidates=[asdict(c) for c in ranked],
                    conflict_detail={
                        "auto_selected": True,
                        "delta_confidence": round(delta_conf, 4),
                        "discarded_value": top2.canonical_value,
                    },
                )
            )
        else:
            has_unresolved_conflict = True
            nodes.append(
                FusedEvidenceNode(
                    field_name=field_name,
                    resolution_status="UNRESOLVED_AMBIGUITY",
                    resolved_value=None,
                    unit=top1.unit,
                    si_base_value=None,
                    si_base_unit=top1.si_base_unit,
                    confidence=top1.confidence,
                    candidates=[asdict(c) for c in ranked],
                    conflict_detail={
                        "delta_confidence": round(delta_conf, 4),
                        "values": [c.canonical_value or c.raw_value for c in ranked],
                    },
                )
            )

    return FusionOutput(
        nodes=nodes,
        tamper_detected=tamper_detected,
        tamper_reason=tamper_reason,
        immediate_violation=immediate_violation,
        has_unresolved_conflict=has_unresolved_conflict,
    )
