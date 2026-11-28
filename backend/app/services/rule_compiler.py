from datetime import date
from typing import Any

import yaml

VALID_PRIMITIVES = {"PRESENCE", "REGEX", "RANGE", "FONT_RATIO", "VISUAL_OVERLAY"}
VALID_SEVERITIES = {"CRITICAL", "MAJOR", "MINOR"}


class RuleCompilationError(ValueError):
    pass


def compile_yaml_rules(yaml_text: str) -> dict[str, Any]:
    """Compile human-authored YAML LMPC rules into a validated JSONB AST."""
    try:
        data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise RuleCompilationError(f"Invalid YAML syntax: {exc}") from exc

    if not isinstance(data, dict):
        raise RuleCompilationError("Rule YAML root must be a mapping.")

    rule_set = data.get("rule_set")
    if not isinstance(rule_set, dict) or not rule_set.get("code") or not rule_set.get("name"):
        raise RuleCompilationError("Missing required 'rule_set.code' or 'rule_set.name'.")

    version = str(data.get("version") or "").strip()
    if not version:
        raise RuleCompilationError("Missing required 'version'.")

    eff_from_raw = data.get("effective_from")
    if not eff_from_raw:
        raise RuleCompilationError("Missing required 'effective_from' date.")
    try:
        eff_from = date.fromisoformat(str(eff_from_raw))
    except ValueError as exc:
        raise RuleCompilationError(f"Invalid effective_from date: {eff_from_raw}") from exc

    eff_to_raw = data.get("effective_to")
    eff_to: date | None = None
    if eff_to_raw is not None:
        try:
            eff_to = date.fromisoformat(str(eff_to_raw))
        except ValueError as exc:
            raise RuleCompilationError(f"Invalid effective_to date: {eff_to_raw}") from exc
        if eff_to < eff_from:
            raise RuleCompilationError("effective_to cannot be earlier than effective_from.")

    raw_rules = data.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise RuleCompilationError("'rules' must be a non-empty list.")

    compiled_nodes: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for idx, r in enumerate(raw_rules):
        if not isinstance(r, dict):
            raise RuleCompilationError(f"Rule at index {idx} must be a mapping.")
        code = str(r.get("rule_code") or "").strip()
        field_name = str(r.get("field_name") or "").strip()
        primitive = str(r.get("primitive") or "").strip().upper()
        severity = str(r.get("severity") or "CRITICAL").strip().upper()
        constraint = r.get("constraint") or {}

        if not code or not field_name:
            raise RuleCompilationError(f"Rule at index {idx} missing rule_code or field_name.")
        if code in seen_codes:
            raise RuleCompilationError(f"Duplicate rule_code '{code}'.")
        seen_codes.add(code)

        if primitive not in VALID_PRIMITIVES:
            raise RuleCompilationError(f"Invalid primitive '{primitive}' in rule '{code}'.")
        if severity not in VALID_SEVERITIES:
            raise RuleCompilationError(f"Invalid severity '{severity}' in rule '{code}'.")
        if not isinstance(constraint, dict):
            raise RuleCompilationError(f"Constraint in rule '{code}' must be a mapping.")

        compiled_nodes.append(
            {
                "rule_code": code,
                "field_name": field_name,
                "primitive": primitive,
                "severity": severity,
                "constraint": constraint,
                "description": r.get("description", ""),
            }
        )

    return {
        "rule_set": {
            "code": str(rule_set["code"]).strip(),
            "name": str(rule_set["name"]).strip(),
            "description": rule_set.get("description", ""),
            "categories": [str(c).strip() for c in (rule_set.get("categories") or [])],
        },
        "version": version,
        "effective_from": eff_from.isoformat(),
        "effective_to": eff_to.isoformat() if eff_to else None,
        "nodes": compiled_nodes,
    }
