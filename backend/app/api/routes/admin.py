from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import record_audit, require_role
from app.db.session import get_db
from app.models import (
    AuditLog,
    Inspection,
    ProductCategory,
    Rule,
    RuleApplicability,
    RuleSet,
    RuleVersion,
    User,
)
from app.services.rule_compiler import RuleCompilationError, compile_yaml_rules

router = APIRouter(prefix="/admin", tags=["admin"])


class CompileYamlRequest(BaseModel):
    yaml_source: str


class RuleVersionOut(BaseModel):
    id: str
    rule_set_code: str
    rule_set_name: str
    version: str
    effective_from: date
    effective_to: date | None
    is_active: bool
    rule_count: int
    created_at: datetime


class AuditLogOut(BaseModel):
    id: str
    actor_id: str | None
    action: str
    resource_type: str
    resource_id: str | None
    details: dict[str, Any] | None
    created_at: datetime


class ComplaintOut(BaseModel):
    inspection_id: str
    officer_id: str
    category_id: str | None
    decision_reason: str | None
    violations: list[str]
    created_at: datetime


@router.get("/rules", response_model=list[RuleVersionOut])
def list_rule_versions(
    _: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    rows = db.query(RuleVersion).order_by(RuleVersion.created_at.desc()).all()
    return [
        RuleVersionOut(
            id=rv.id,
            rule_set_code=rv.rule_set.code,
            rule_set_name=rv.rule_set.name,
            version=rv.version,
            effective_from=rv.effective_from,
            effective_to=rv.effective_to,
            is_active=rv.is_active,
            rule_count=len(rv.rules),
            created_at=rv.created_at,
        )
        for rv in rows
    ]


@router.post("/rules/compile-yaml", response_model=RuleVersionOut, status_code=status.HTTP_201_CREATED)
def compile_and_publish_yaml(
    payload: CompileYamlRequest,
    request: Request,
    admin: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    try:
        ast = compile_yaml_rules(payload.yaml_source)
    except RuleCompilationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    rs_info = ast["rule_set"]
    rule_set = db.query(RuleSet).filter(RuleSet.code == rs_info["code"]).first()
    if not rule_set:
        rule_set = RuleSet(
            code=rs_info["code"],
            name=rs_info["name"],
            description=rs_info.get("description"),
        )
        db.add(rule_set)
        db.flush()

    existing_ver = (
        db.query(RuleVersion)
        .filter(RuleVersion.rule_set_id == rule_set.id, RuleVersion.version == ast["version"])
        .first()
    )
    if existing_ver:
        raise HTTPException(
            status_code=400,
            detail=f"Version '{ast['version']}' already exists for rule set '{rs_info['code']}'.",
        )

    for cat_code in rs_info.get("categories", []):
        cat = db.query(ProductCategory).filter(ProductCategory.id == cat_code).first()
        if not cat:
            raise HTTPException(status_code=400, detail=f"Unknown product category '{cat_code}'.")
        app_exists = (
            db.query(RuleApplicability)
            .filter(RuleApplicability.rule_set_id == rule_set.id, RuleApplicability.category_id == cat_code)
            .first()
        )
        if not app_exists:
            db.add(RuleApplicability(rule_set_id=rule_set.id, category_id=cat_code, priority=100))

    rv = RuleVersion(
        rule_set_id=rule_set.id,
        version=ast["version"],
        effective_from=date.fromisoformat(ast["effective_from"]),
        effective_to=date.fromisoformat(ast["effective_to"]) if ast["effective_to"] else None,
        compiled_ast=ast,
        yaml_source=payload.yaml_source,
        is_active=True,
        created_by=admin.id,
    )
    db.add(rv)
    db.flush()

    for node in ast["nodes"]:
        db.add(
            Rule(
                rule_version_id=rv.id,
                rule_code=node["rule_code"],
                field_name=node["field_name"],
                primitive=node["primitive"],
                severity=node["severity"],
                constraint_json=node["constraint"],
                description=node.get("description"),
            )
        )

    record_audit(
        db,
        actor_id=admin.id,
        action="RULE_VERSION_PUBLISHED",
        resource_type="RULE_VERSION",
        resource_id=rv.id,
        details={"rule_set": rs_info["code"], "version": rv.version, "rules": len(ast["nodes"])},
        request=request,
    )
    db.commit()
    db.refresh(rv)
    return RuleVersionOut(
        id=rv.id,
        rule_set_code=rule_set.code,
        rule_set_name=rule_set.name,
        version=rv.version,
        effective_from=rv.effective_from,
        effective_to=rv.effective_to,
        is_active=rv.is_active,
        rule_count=len(rv.rules),
        created_at=rv.created_at,
    )


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    limit: int = 100,
    _: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500)).all()
    return [
        AuditLogOut(
            id=r.id,
            actor_id=r.actor_id,
            action=r.action,
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            details=r.details,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/complaints", response_model=list[ComplaintOut])
def list_non_compliant_complaints(
    _: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Inspection)
        .filter(Inspection.status == "NON_COMPLIANT")
        .order_by(Inspection.created_at.desc())
        .all()
    )
    return [
        ComplaintOut(
            inspection_id=r.id,
            officer_id=r.officer_id,
            category_id=r.category_id,
            decision_reason=r.decision_reason,
            violations=[f.violation_flag for f in r.findings if f.violation_flag],
            created_at=r.created_at,
        )
        for r in rows
    ]
