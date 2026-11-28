from dataclasses import dataclass

from app.services.evidence_fusion import FusionOutput

CRITICAL_FIELDS = ("mrp", "net_quantity", "manufacturer")
MAJOR_FIELDS = ("manufacture_date", "consumer_care", "generic_name")
MINOR_FIELDS = ("country_of_origin", "batch_number", "storage_instructions")


@dataclass(frozen=True)
class GateResult:
    status: str  # "GATE_PASS" | "REVIEW_REQUIRED" | "NON_COMPLIANT"
    e_gate: str  # "PASS" | "FAIL_INSUFFICIENT" | "FAIL_AMBIGUOUS"
    reason: str | None
    warnings: list[str]


def evaluate_evidence_gate(fusion: FusionOutput) -> GateResult:
    """Stage 6: Evaluate field severity tiers and immediate NON_COMPLIANT escalations."""
    by_field = {n.field_name: n for n in fusion.nodes}

    # Immediate NON_COMPLIANT escalation (tampering / non-standard unit / post-dated)
    if fusion.tamper_detected or fusion.immediate_violation:
        return GateResult(
            status="NON_COMPLIANT",
            e_gate="PASS",
            reason=fusion.tamper_reason or fusion.immediate_violation,
            warnings=[],
        )

    # 1. Critical fields present & unambiguous
    for fname in CRITICAL_FIELDS:
        node = by_field.get(fname)
        if node is None or node.resolution_status == "MISSING" or not node.resolved_value:
            return GateResult(
                status="REVIEW_REQUIRED",
                e_gate="FAIL_INSUFFICIENT",
                reason="INSUFFICIENT_EVIDENCE",
                warnings=[f"Missing critical field: {fname}"],
            )
        if node.resolution_status == "UNRESOLVED_AMBIGUITY":
            return GateResult(
                status="REVIEW_REQUIRED",
                e_gate="FAIL_AMBIGUOUS",
                reason="UNRESOLVED_CONFLICT",
                warnings=[f"Ambiguous critical field: {fname}"],
            )

    # 2. Major fields present & unambiguous
    for fname in MAJOR_FIELDS:
        node = by_field.get(fname)
        if node is None or node.resolution_status == "MISSING" or not node.resolved_value:
            return GateResult(
                status="REVIEW_REQUIRED",
                e_gate="FAIL_INSUFFICIENT",
                reason="INCOMPLETE_DECLARATIONS",
                warnings=[f"Missing major field: {fname}"],
            )
        if node.resolution_status == "UNRESOLVED_AMBIGUITY":
            return GateResult(
                status="REVIEW_REQUIRED",
                e_gate="FAIL_AMBIGUOUS",
                reason="UNRESOLVED_CONFLICT",
                warnings=[f"Ambiguous major field: {fname}"],
            )

    # 3. Minor fields -> warnings only
    warnings: list[str] = []
    for fname in MINOR_FIELDS:
        node = by_field.get(fname)
        if node is None or node.resolution_status == "MISSING":
            warnings.append(f"Minor field absent: {fname}")

    return GateResult(
        status="GATE_PASS",
        e_gate="PASS",
        reason=None,
        warnings=warnings,
    )
