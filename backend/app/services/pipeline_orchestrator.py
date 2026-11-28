from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.api.deps import record_audit
from app.models import Evidence, Finding, Inspection, OcrResult
from app.services.decision_engine import DecisionInput, compute_final_decision
from app.services.evidence_fusion import FieldInput, fuse_multi_image_evidence
from app.services.evidence_gate import CRITICAL_FIELDS, evaluate_evidence_gate
from app.services.product_classifier import classify_product
from app.services.rule_evaluator import evaluate_rules_ast
from app.services.rule_selector import select_rule_version


def run_evaluation_pipeline(
    db: Session,
    inspection_id: str,
    *,
    actor_id: str | None = None,
    override_category_id: str | None = None,
) -> Inspection:
    """Execute Stages 5–10 on an inspection and persist Evidence, Findings, and Terminal Decision."""
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise ValueError(f"Inspection '{inspection_id}' not found.")

    # Clear prior evaluation artifacts for clean re-evaluation
    db.query(Evidence).filter(Evidence.inspection_id == insp.id).delete()
    db.query(Finding).filter(Finding.inspection_id == insp.id).delete()
    db.flush()

    try:
        # Gather OCR raw texts and extracted field candidates
        ocr_rows = db.query(OcrResult).filter(OcrResult.inspection_id == insp.id).all()
        all_texts: list[str] = []
        for row in ocr_rows:
            for tok in row.tokens or []:
                if isinstance(tok, dict) and tok.get("text"):
                    all_texts.append(str(tok["text"]))

        field_inputs = [
            FieldInput(
                field_name=ef.field_name,
                raw_value=ef.raw_value,
                canonical_value=ef.canonical_value,
                unit=ef.unit,
                si_base_value=ef.si_base_value,
                si_base_unit=ef.si_base_unit,
                confidence=ef.confidence,
                bbox_norm=ef.bbox_norm,
                surface_layer=ef.surface_layer,
                status=ef.status,
                image_id=ef.image_id,
            )
            for ef in insp.extracted_fields
        ]

        # Stage 5: Multi-Image Evidence Fusion
        fusion = fuse_multi_image_evidence(field_inputs, raw_texts=all_texts)
        for node in fusion.nodes:
            db.add(
                Evidence(
                    inspection_id=insp.id,
                    field_name=node.field_name,
                    resolution_status=node.resolution_status,
                    resolved_value=node.resolved_value,
                    unit=node.unit,
                    confidence=node.confidence,
                    candidates=node.candidates,
                    conflict_detail=node.conflict_detail,
                )
            )

        by_field = {n.field_name: n for n in fusion.nodes}
        crit_confs = [
            by_field[f].confidence
            for f in CRITICAL_FIELDS
            if f in by_field and by_field[f].resolution_status != "MISSING"
        ]
        conf_min = min(crit_confs) if crit_confs else 0.0
        mrp_node = by_field.get("mrp")
        has_mrp_conflict = bool(mrp_node and mrp_node.resolution_status == "UNRESOLVED_AMBIGUITY")

        # Stage 6: Evidence Quality Gate
        gate = evaluate_evidence_gate(fusion)
        if gate.status == "NON_COMPLIANT":
            decision = compute_final_decision(
                DecisionInput(
                    e_gate=gate.e_gate,
                    r_eval="UNEVALUATED",
                    c_tamper=fusion.tamper_detected or bool(fusion.immediate_violation),
                    v_visual="FAIL" if fusion.tamper_detected else "PASS",
                    conf_min=conf_min,
                    has_unresolved_mrp_conflict=has_mrp_conflict,
                    gate_reason=gate.reason,
                )
            )
            return _finalize(db, insp, decision, actor_id=actor_id)

        if gate.status == "REVIEW_REQUIRED":
            decision = compute_final_decision(
                DecisionInput(
                    e_gate=gate.e_gate,
                    r_eval="UNEVALUATED",
                    c_tamper=False,
                    v_visual="PASS",
                    conf_min=conf_min,
                    has_unresolved_mrp_conflict=has_mrp_conflict,
                    gate_reason=gate.reason,
                )
            )
            return _finalize(db, insp, decision, actor_id=actor_id)

        # Stage 7: Product Classification
        cat_id = override_category_id or insp.category_id
        if cat_id is None:
            barcodes = [
                c.resolved_value
                for c in fusion.nodes
                if c.field_name == "barcode" and c.resolved_value
            ]
            cls_res = classify_product(db, barcodes=barcodes, all_texts=all_texts)
            if not cls_res.resolved or not cls_res.category_id:
                decision = compute_final_decision(
                    DecisionInput(
                        e_gate="PASS",
                        r_eval="UNEVALUATED",
                        c_tamper=False,
                        v_visual="PASS",
                        conf_min=conf_min,
                        gate_reason=cls_res.reason or "CATEGORY_UNIDENTIFIED",
                    )
                )
                return _finalize(db, insp, decision, actor_id=actor_id)
            insp.category_id = cls_res.category_id
            insp.category_confidence = cls_res.confidence
            insp.category_method = cls_res.method
            cat_id = cls_res.category_id

        # Stage 8: Rule Selection & Version Locking
        mfg_node = by_field.get("manufacture_date")
        mfg_iso = mfg_node.resolved_value if mfg_node else None
        rule_sel = select_rule_version(db, category_id=cat_id, manufacture_date_iso=mfg_iso)
        if not rule_sel.selected or not rule_sel.rule_version:
            decision = compute_final_decision(
                DecisionInput(
                    e_gate="PASS",
                    r_eval="UNEVALUATED",
                    c_tamper=False,
                    v_visual="PASS",
                    conf_min=conf_min,
                    gate_reason=rule_sel.reason or "RULE_SELECTION_FAILED",
                )
            )
            return _finalize(db, insp, decision, actor_id=actor_id)

        insp.locked_rule_version_id = rule_sel.rule_version.id

        # Stage 9: LMPC Rule Evaluation
        eval_out = evaluate_rules_ast(
            rule_sel.rule_version.compiled_ast,
            fusion.nodes,
            pdp_area_cm2=insp.pdp_area_cm2,
            tamper_detected=fusion.tamper_detected,
        )
        for f in eval_out.findings:
            db.add(
                Finding(
                    inspection_id=insp.id,
                    rule_code=f.rule_code,
                    field_name=f.field_name,
                    primitive=f.primitive,
                    status=f.status,
                    violation_flag=f.violation_flag,
                    message=f.message,
                    details=f.details,
                )
            )

        # Stage 10: Final Decision Engine
        decision = compute_final_decision(
            DecisionInput(
                e_gate=gate.e_gate,
                r_eval=eval_out.r_eval,
                c_tamper=fusion.tamper_detected,
                v_visual=eval_out.v_visual,
                conf_min=conf_min,
                is_rule_version_edge=rule_sel.is_amendment_edge,
                is_font_boundary=eval_out.font_boundary_triggered,
                has_unresolved_mrp_conflict=has_mrp_conflict,
            )
        )
        return _finalize(db, insp, decision, actor_id=actor_id)

    except Exception as exc:
        decision = compute_final_decision(
            DecisionInput(
                e_gate="FAIL_INSUFFICIENT",
                r_eval="UNEVALUATED",
                c_tamper=False,
                v_visual="PASS",
                conf_min=0.0,
                pipeline_error=True,
                gate_reason=str(exc)[:120],
            )
        )
        return _finalize(db, insp, decision, actor_id=actor_id)


def _finalize(db: Session, insp: Inspection, decision, *, actor_id: str | None) -> Inspection:
    insp.status = decision.status
    insp.decision_reason = decision.reason
    insp.state_vector = decision.state_vector
    insp.completed_at = datetime.now(timezone.utc)
    record_audit(
        db,
        actor_id=actor_id,
        action="INSPECTION_EVALUATED",
        resource_type="INSPECTION",
        resource_id=insp.id,
        details={"status": decision.status, "reason": decision.reason, "state_vector": decision.state_vector},
    )
    db.commit()
    db.refresh(insp)
    return insp
