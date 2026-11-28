from dataclasses import asdict, dataclass
from datetime import date
import re
from typing import Any

from app.services.evidence_fusion import FusedEvidenceNode

FONT_TOLERANCE_FACTOR = 0.98
FONT_BOUNDARY_WARNING_PCT = 0.05


@dataclass(frozen=True)
class RuleFindingResult:
    rule_code: str
    field_name: str
    primitive: str
    status: str  # "PASS" | "FAIL" | "REVIEW" | "WARNING"
    violation_flag: str | None
    message: str
    details: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RuleEvaluationOutput:
    r_eval: str  # "ALL_PASS" | "HAS_FAILURES" | "UNEVALUATED"
    v_visual: str  # "PASS" | "FAIL"
    font_boundary_triggered: bool
    findings: list[RuleFindingResult]


def _statutory_font_height_mm(pdp_area_cm2: float, tiers: list[dict[str, Any]]) -> float:
    for tier in tiers:
        max_pdp = tier.get("max_pdp_cm2")
        if max_pdp is None or pdp_area_cm2 <= float(max_pdp):
            return float(tier["min_height_mm"])
    return 3.0


def evaluate_rules_ast(
    compiled_ast: dict[str, Any],
    evidence_nodes: list[FusedEvidenceNode],
    *,
    pdp_area_cm2: float | None = None,
    tamper_detected: bool = False,
    today: date | None = None,
) -> RuleEvaluationOutput:
    """Stage 9: Deterministically evaluate canonical evidence against locked Rule AST."""
    by_field = {n.field_name: n for n in evidence_nodes}
    nodes = compiled_ast.get("nodes") or []
    if not nodes:
        return RuleEvaluationOutput(
            r_eval="UNEVALUATED",
            v_visual="PASS",
            font_boundary_triggered=False,
            findings=[],
        )

    findings: list[RuleFindingResult] = []
    has_failures = False
    v_visual = "PASS"
    font_boundary_triggered = False
    ref_today = today or date.today()

    for rule in nodes:
        code = rule["rule_code"]
        fname = rule["field_name"]
        primitive = rule["primitive"]
        constraint = rule.get("constraint") or {}
        node = by_field.get(fname)

        if primitive == "PRESENCE":
            if node is None or node.resolution_status == "MISSING" or not node.resolved_value:
                has_failures = True
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="FAIL",
                        violation_flag=f"MISSING_{fname.upper()}",
                        message=f"Required field '{fname}' is missing.",
                        details={},
                    )
                )
            else:
                allowed_units = constraint.get("allowed_units")
                if allowed_units and node.unit and node.unit not in allowed_units:
                    has_failures = True
                    findings.append(
                        RuleFindingResult(
                            rule_code=code,
                            field_name=fname,
                            primitive=primitive,
                            status="FAIL",
                            violation_flag="NON_STANDARD_UNIT_DECLARATION",
                            message=f"Unit '{node.unit}' is not in statutory whitelist {allowed_units}.",
                            details={"unit": node.unit},
                        )
                    )
                else:
                    findings.append(
                        RuleFindingResult(
                            rule_code=code,
                            field_name=fname,
                            primitive=primitive,
                            status="PASS",
                            violation_flag=None,
                            message=f"Field '{fname}' is present.",
                            details={"value": node.resolved_value},
                        )
                    )

        elif primitive == "REGEX":
            if node is None or not node.resolved_value:
                continue
            pattern = constraint.get("pattern", ".*")
            if not re.match(pattern, node.resolved_value):
                has_failures = True
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="FAIL",
                        violation_flag=f"INVALID_FORMAT_{fname.upper()}",
                        message=f"Field '{fname}' value '{node.resolved_value}' failed pattern check.",
                        details={"pattern": pattern, "value": node.resolved_value},
                    )
                )
                continue

            if constraint.get("forbid_future"):
                try:
                    dt = date.fromisoformat(node.resolved_value)
                    if dt > ref_today:
                        has_failures = True
                        findings.append(
                            RuleFindingResult(
                                rule_code=code,
                                field_name=fname,
                                primitive=primitive,
                                status="FAIL",
                                violation_flag="POST_DATED_PACKAGING",
                                message=f"Manufacture date '{node.resolved_value}' is in the future.",
                                details={"value": node.resolved_value},
                            )
                        )
                        continue
                except ValueError:
                    pass

            findings.append(
                RuleFindingResult(
                    rule_code=code,
                    field_name=fname,
                    primitive=primitive,
                    status="PASS",
                    violation_flag=None,
                    message=f"Field '{fname}' matches statutory format.",
                    details={"value": node.resolved_value},
                )
            )

        elif primitive == "RANGE":
            if node is None or node.resolved_value is None:
                continue
            try:
                num = float(node.si_base_value if node.si_base_value is not None else node.resolved_value)
            except (TypeError, ValueError):
                has_failures = True
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="FAIL",
                        violation_flag=f"NON_NUMERIC_{fname.upper()}",
                        message=f"Field '{fname}' value '{node.resolved_value}' is not numeric.",
                        details={},
                    )
                )
                continue

            min_v = constraint.get("min")
            max_v = constraint.get("max")
            in_bounds = (min_v is None or num >= float(min_v)) and (max_v is None or num <= float(max_v))
            if not in_bounds:
                has_failures = True
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="FAIL",
                        violation_flag=f"OUT_OF_RANGE_{fname.upper()}",
                        message=f"Field '{fname}' value {num} outside [{min_v}, {max_v}].",
                        details={"value": num, "min": min_v, "max": max_v},
                    )
                )
            else:
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="PASS",
                        violation_flag=None,
                        message=f"Field '{fname}' within valid range.",
                        details={"value": num},
                    )
                )

        elif primitive == "VISUAL_OVERLAY":
            if tamper_detected or (node and node.resolution_status == "LEGAL_VIOLATION"):
                has_failures = True
                v_visual = "FAIL"
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="FAIL",
                        violation_flag="ILLEGAL_PRICE_OVERSTICKERING",
                        message="Over-stickering detected on MRP declaration.",
                        details=node.conflict_detail if node and node.conflict_detail else {},
                    )
                )
            else:
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="PASS",
                        violation_flag=None,
                        message="No illegal over-stickering detected.",
                        details={},
                    )
                )

        elif primitive == "FONT_RATIO":
            # Evaluate only if font_height_mm & pdp_area_cm2 are measured; otherwise pass with info
            if node is None or node.resolved_value is None or pdp_area_cm2 is None:
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="PASS",
                        violation_flag=None,
                        message="Font ratio check skipped (PDP area or font height not supplied).",
                        details={},
                    )
                )
                continue

            h_extracted = float(node.resolved_value)
            tiers = constraint.get("tiers") or [
                {"max_pdp_cm2": 50.0, "min_height_mm": 1.5},
                {"max_pdp_cm2": 100.0, "min_height_mm": 2.0},
                {"max_pdp_cm2": None, "min_height_mm": 3.0},
            ]
            h_stat = _statutory_font_height_mm(pdp_area_cm2, tiers)
            tol = float(constraint.get("tolerance_factor", FONT_TOLERANCE_FACTOR))
            warn_pct = float(constraint.get("boundary_warning_pct", FONT_BOUNDARY_WARNING_PCT))

            # Forced review if within 5% of statutory threshold
            if abs(h_extracted - h_stat) <= (h_stat * warn_pct):
                font_boundary_triggered = True

            if h_extracted >= (h_stat * tol):
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="PASS",
                        violation_flag=None,
                        message=f"Font height {h_extracted}mm meets statutory {h_stat}mm (PDP {pdp_area_cm2}cm²).",
                        details={"extracted_mm": h_extracted, "statutory_mm": h_stat, "pdp_cm2": pdp_area_cm2},
                    )
                )
            else:
                has_failures = True
                v_visual = "FAIL"
                findings.append(
                    RuleFindingResult(
                        rule_code=code,
                        field_name=fname,
                        primitive=primitive,
                        status="FAIL",
                        violation_flag="FONT_HEIGHT_BELOW_STATUTORY",
                        message=f"Font height {h_extracted}mm below statutory {h_stat}mm for PDP {pdp_area_cm2}cm².",
                        details={"extracted_mm": h_extracted, "statutory_mm": h_stat, "pdp_cm2": pdp_area_cm2},
                    )
                )

    return RuleEvaluationOutput(
        r_eval="HAS_FAILURES" if has_failures else "ALL_PASS",
        v_visual=v_visual,
        font_boundary_triggered=font_boundary_triggered,
        findings=findings,
    )
