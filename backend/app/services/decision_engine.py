from dataclasses import dataclass
from typing import Any

CONF_MIN_COMPLIANT = 0.75
LOW_CONF_FORCE_MIN = 0.60
LOW_CONF_FORCE_MAX = 0.74


@dataclass(frozen=True)
class DecisionInput:
    e_gate: str  # PASS | FAIL_INSUFFICIENT | FAIL_AMBIGUOUS
    r_eval: str  # ALL_PASS | HAS_FAILURES | UNEVALUATED
    c_tamper: bool
    v_visual: str  # PASS | FAIL
    conf_min: float
    pipeline_error: bool = False
    is_rule_version_edge: bool = False
    is_font_boundary: bool = False
    has_unresolved_mrp_conflict: bool = False
    gate_reason: str | None = None


@dataclass(frozen=True)
class DecisionOutput:
    status: str  # COMPLIANT | NON_COMPLIANT | REVIEW_REQUIRED | PROCESSING_FAILED
    reason: str
    state_vector: dict[str, Any]


def compute_final_decision(inp: DecisionInput) -> DecisionOutput:
    """Stage 10: Deterministic Decision Function with strict priority & forbidden auto-decision guards."""
    state_vec = {
        "E_gate": inp.e_gate,
        "R_eval": inp.r_eval,
        "C_tamper": inp.c_tamper,
        "V_visual": inp.v_visual,
        "Conf_min": round(inp.conf_min, 4),
    }

    # Priority 1: Unhandled exception / unrecoverable pipeline failure
    if inp.pipeline_error:
        return DecisionOutput(
            status="PROCESSING_FAILED",
            reason="PIPELINE_EXECUTION_ERROR",
            state_vector=state_vec,
        )

    # Priority 2: Definite breach (tampering, visual fail, or rule failure)
    if inp.c_tamper or inp.v_visual == "FAIL" or inp.r_eval == "HAS_FAILURES":
        return DecisionOutput(
            status="NON_COMPLIANT",
            reason=inp.gate_reason or "STATUTORY_VIOLATION_DETECTED",
            state_vector=state_vec,
        )

    # Strictly forbidden auto-approval/rejection conditions -> forced REVIEW_REQUIRED
    if inp.is_rule_version_edge:
        return DecisionOutput(
            status="REVIEW_REQUIRED",
            reason="RULE_VERSION_EDGE",
            state_vector=state_vec,
        )
    if inp.is_font_boundary:
        return DecisionOutput(
            status="REVIEW_REQUIRED",
            reason="BOUNDARY_TOLERANCE",
            state_vector=state_vec,
        )
    if inp.has_unresolved_mrp_conflict:
        return DecisionOutput(
            status="REVIEW_REQUIRED",
            reason="UNRESOLVED_CONFLICT",
            state_vector=state_vec,
        )
    if LOW_CONF_FORCE_MIN <= inp.conf_min <= LOW_CONF_FORCE_MAX:
        return DecisionOutput(
            status="REVIEW_REQUIRED",
            reason="LOW_CONFIDENCE",
            state_vector=state_vec,
        )

    # Priority 3: Gate failure, low confidence, or unevaluated rules
    if inp.e_gate != "PASS" or inp.conf_min < CONF_MIN_COMPLIANT or inp.r_eval == "UNEVALUATED":
        return DecisionOutput(
            status="REVIEW_REQUIRED",
            reason=inp.gate_reason or "INSUFFICIENT_OR_LOW_CONFIDENCE_EVIDENCE",
            state_vector=state_vec,
        )

    # Priority 4: All checks pass
    return DecisionOutput(
        status="COMPLIANT",
        reason="ALL_STATUTORY_CHECKS_PASSED",
        state_vector=state_vec,
    )
