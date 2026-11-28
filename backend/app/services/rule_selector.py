from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import RuleApplicability, RuleSet, RuleVersion


@dataclass(frozen=True)
class RuleSelectionResult:
    selected: bool
    rule_version: RuleVersion | None
    is_amendment_edge: bool
    reason: str | None = None


def select_rule_version(
    db: Session,
    *,
    category_id: str,
    manufacture_date_iso: str | None,
) -> RuleSelectionResult:
    """Stage 8: Select and lock the applicable versioned LMPC rule set by category & mfg date."""
    if not manufacture_date_iso:
        return RuleSelectionResult(
            selected=False,
            rule_version=None,
            is_amendment_edge=False,
            reason="DATE_MISSING_FOR_RULE_SELECTION",
        )

    try:
        mfg_date = date.fromisoformat(manufacture_date_iso)
    except ValueError:
        return RuleSelectionResult(
            selected=False,
            rule_version=None,
            is_amendment_edge=False,
            reason="DATE_MISSING_FOR_RULE_SELECTION",
        )

    matches = (
        db.query(RuleVersion, RuleApplicability)
        .join(RuleSet, RuleVersion.rule_set_id == RuleSet.id)
        .join(RuleApplicability, RuleApplicability.rule_set_id == RuleSet.id)
        .filter(
            RuleApplicability.category_id == category_id,
            RuleVersion.is_active.is_(True),
            RuleVersion.effective_from <= mfg_date,
            or_(RuleVersion.effective_to >= mfg_date, RuleVersion.effective_to.is_(None)),
        )
        .order_by(RuleApplicability.priority.asc(), RuleVersion.effective_from.desc())
        .all()
    )

    if not matches:
        return RuleSelectionResult(
            selected=False,
            rule_version=None,
            is_amendment_edge=False,
            reason="RULE_SELECTION_FAILED",
        )

    chosen_version = matches[0][0]
    is_edge = chosen_version.effective_from == mfg_date
    return RuleSelectionResult(
        selected=True,
        rule_version=chosen_version,
        is_amendment_edge=is_edge,
    )
