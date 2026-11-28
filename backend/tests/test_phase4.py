import cv2
import numpy as np

from app.db.session import SessionLocal
from app.services.decision_engine import DecisionInput, compute_final_decision
from app.services.evidence_fusion import FieldInput, fuse_multi_image_evidence
from app.services.evidence_gate import evaluate_evidence_gate
from app.services.product_classifier import classify_product
from app.services.rule_evaluator import evaluate_rules_ast
from app.services.rule_selector import select_rule_version


def _make_clean_png() -> bytes:
    img = np.full((600, 800, 3), 235, dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (760, 560), (30, 30, 30), 4)
    cv2.putText(img, "MRP Rs. 150.00", (70, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 3)
    cv2.putText(img, "NET QTY: 500 g", (70, 260), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 3)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_evidence_fusion_overstickering_multipack_and_delta():
    # 1. Over-stickering: sticker MRP 180 > primary MRP 150 -> NON_COMPLIANT
    oversticker = fuse_multi_image_evidence(
        [
            FieldInput("mrp", "Rs. 150", "150.00", "INR", 150.0, "INR", 0.92, [10, 10, 50, 30], "PRIMARY", "VALID"),
            FieldInput("mrp", "Rs. 180", "180.00", "INR", 180.0, "INR", 0.94, [10, 10, 50, 30], "STICKER_OVERLAY", "VALID"),
        ]
    )
    assert oversticker.tamper_detected is True
    assert oversticker.tamper_reason == "ILLEGAL_PRICE_OVERSTICKERING"

    # 2. Packaging hierarchy: 500 g primary + 1 kg outer carton with Pack of 2 -> CONSENSUS_MATCH
    multipack = fuse_multi_image_evidence(
        [
            FieldInput("net_quantity", "500 g", "500", "g", 500.0, "g", 0.95, [10, 10, 50, 30], "PRIMARY", "VALID"),
            FieldInput("net_quantity", "1 kg", "1", "kg", 1000.0, "g", 0.93, [10, 10, 50, 30], "OUTER_CARTON", "VALID"),
        ],
        raw_texts=["Pack of 2 x 500g"],
    )
    assert multipack.nodes[0].resolution_status == "CONSENSUS_MATCH"
    assert multipack.nodes[0].resolved_value == "500"

    # 3. Confidence delta <= 0.35 on same layer -> UNRESOLVED_AMBIGUITY
    ambig = fuse_multi_image_evidence(
        [
            FieldInput("mrp", "Rs. 100", "100.00", "INR", 100.0, "INR", 0.90, [10, 10, 50, 30], "PRIMARY", "VALID"),
            FieldInput("mrp", "Rs. 120", "120.00", "INR", 120.0, "INR", 0.85, [10, 10, 50, 30], "PRIMARY", "VALID"),
        ]
    )
    assert ambig.has_unresolved_conflict is True
    assert ambig.nodes[0].resolution_status == "UNRESOLVED_AMBIGUITY"


def test_evidence_gate_severity_tiers():
    # Missing Major field (consumer_care) -> REVIEW_REQUIRED
    fusion_missing_major = fuse_multi_image_evidence(
        [
            FieldInput("mrp", "Rs. 100", "100.00", "INR", 100.0, "INR", 0.95, None, "PRIMARY", "VALID"),
            FieldInput("net_quantity", "500 g", "500", "g", 500.0, "g", 0.95, None, "PRIMARY", "VALID"),
            FieldInput("manufacturer", "IRIS Foods", "IRIS Foods", None, None, None, 0.90, None, "PRIMARY", "VALID"),
            FieldInput("manufacture_date", "01/2026", "2026-01-01", "ISO_DATE", None, None, 0.90, None, "PRIMARY", "VALID"),
        ]
    )
    gate = evaluate_evidence_gate(fusion_missing_major)
    assert gate.status == "REVIEW_REQUIRED"
    assert gate.reason == "INCOMPLETE_DECLARATIONS"


def test_classifier_and_temporal_rule_selection():
    with SessionLocal() as db:
        # Barcode lookup -> COSMETICS @ 1.0
        cls_bar = classify_product(db, barcodes=["8901030895528"], all_texts=[])
        assert cls_bar.resolved is True
        assert cls_bar.category_id == "COSMETICS"
        assert cls_bar.confidence == 1.0

        # Lexicon lookup -> FOOD_BEVERAGE_PACKAGED
        cls_lex = classify_product(
            db,
            barcodes=[],
            all_texts=["Ingredients: Wheat, Sugar", "Nutritional Information 250 kcal FSSAI Best Before"],
        )
        assert cls_lex.resolved is True
        assert cls_lex.category_id == "FOOD_BEVERAGE_PACKAGED"

        # Temporal rule selection: 2024-01-01 is amendment edge
        edge = select_rule_version(db, category_id="FOOD_BEVERAGE_PACKAGED", manufacture_date_iso="2024-01-01")
        assert edge.selected is True
        assert edge.is_amendment_edge is True

        # Out-of-bounds date -> RULE_SELECTION_FAILED
        oob = select_rule_version(db, category_id="FOOD_BEVERAGE_PACKAGED", manufacture_date_iso="2010-01-01")
        assert oob.selected is False
        assert oob.reason == "RULE_SELECTION_FAILED"


def test_decision_engine_forbidden_auto_conditions():
    # Low confidence 0.68 -> forced REVIEW_REQUIRED
    d1 = compute_final_decision(DecisionInput("PASS", "ALL_PASS", False, "PASS", 0.68))
    assert d1.status == "REVIEW_REQUIRED"
    assert d1.reason == "LOW_CONFIDENCE"

    # Rule version edge -> forced REVIEW_REQUIRED
    d2 = compute_final_decision(DecisionInput("PASS", "ALL_PASS", False, "PASS", 0.95, is_rule_version_edge=True))
    assert d2.status == "REVIEW_REQUIRED"
    assert d2.reason == "RULE_VERSION_EDGE"

    # Font boundary tolerance -> forced REVIEW_REQUIRED
    d3 = compute_final_decision(DecisionInput("PASS", "ALL_PASS", False, "PASS", 0.95, is_font_boundary=True))
    assert d3.status == "REVIEW_REQUIRED"
    assert d3.reason == "BOUNDARY_TOLERANCE"

    # Font ratio evaluation: PDP 80cm2 requires 2.0mm; 1.5mm fails
    ast = {
        "nodes": [
            {
                "rule_code": "LMPC_FONT_HEIGHT_PDP",
                "field_name": "font_height_mm",
                "primitive": "FONT_RATIO",
                "severity": "CRITICAL",
                "constraint": {"tolerance_factor": 0.98, "boundary_warning_pct": 0.05},
            }
        ]
    }
    fusion = fuse_multi_image_evidence(
        [FieldInput("font_height_mm", "1.5", "1.5", "mm", 1.5, "mm", 0.95, None, "PRIMARY", "VALID")]
    )
    ev = evaluate_rules_ast(ast, fusion.nodes, pdp_area_cm2=80.0)
    assert ev.r_eval == "HAS_FAILURES"
    assert ev.v_visual == "FAIL"


def test_end_to_end_compliant_and_non_compliant_api(client):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "officer@iris.gov.in", "password": "Officer@123"},
    )
    token = login.json()["access_token"]
    png = _make_clean_png()

    # 1. Create inspection
    create_res = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {token}"},
        files=[("files", ("front.png", png, "image/png"))],
        data={"enforce_batch_min": "false", "pdp_area_cm2": "80.0"},
    )
    assert create_res.status_code == 201
    insp_id = create_res.json()["id"]

    # 2. Run OCR with full statutory declarations + FSSAI food keywords
    ocr_res = client.post(
        f"/api/v1/inspections/{insp_id}/ocr",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "tokens_by_frame": {
                "1": [
                    {"text": "Generic Name: Salted Chips", "bbox": [50, 50, 400, 90], "confidence": 0.95},
                    {"text": "MRP Rs. 50.00", "bbox": [50, 110, 300, 150], "confidence": 0.96},
                    {"text": "NET QTY: 150 g", "bbox": [50, 170, 300, 210], "confidence": 0.94},
                    {"text": "MFG DATE: 06/2025", "bbox": [50, 230, 320, 270], "confidence": 0.93},
                    {"text": "Mfd by: CrunchCo Foods Pvt Ltd", "bbox": [50, 290, 500, 330], "confidence": 0.92},
                    {"text": "Consumer Care: 1800-111-222", "bbox": [50, 350, 500, 390], "confidence": 0.91},
                    {"text": "Ingredients: Potatoes, Salt. Nutritional Information 500 kcal FSSAI", "bbox": [50, 410, 750, 450], "confidence": 0.92},
                ]
            }
        },
    )
    assert ocr_res.status_code == 200

    # 3. Evaluate Stages 5-10 -> COMPLIANT
    eval_res = client.post(
        f"/api/v1/inspections/{insp_id}/evaluate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert eval_res.status_code == 200
    body = eval_res.json()
    assert body["status"] == "COMPLIANT"
    assert body["category_id"] == "FOOD_BEVERAGE_PACKAGED"
    assert body["locked_rule_version_id"] is not None
    assert body["state_vector"]["E_gate"] == "PASS"
    assert body["state_vector"]["R_eval"] == "ALL_PASS"

    # 4. Over-stickering flow -> NON_COMPLIANT
    create_bad = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {token}"},
        files=[("files", ("front.png", png, "image/png")), ("files", ("sticker.png", png, "image/png"))],
        data={"enforce_batch_min": "false"},
    )
    bad_id = create_bad.json()["id"]
    client.post(
        f"/api/v1/inspections/{bad_id}/ocr",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "tokens_by_frame": {
                "1": [
                    {"text": "MRP Rs. 100.00", "bbox": [50, 110, 300, 150], "confidence": 0.96, "surface_layer": "PRIMARY"},
                    {"text": "NET QTY: 500 g", "bbox": [50, 170, 300, 210], "confidence": 0.94},
                ],
                "2": [
                    {"text": "MRP Rs. 150.00", "bbox": [50, 110, 300, 150], "confidence": 0.95, "surface_layer": "STICKER_OVERLAY"},
                ],
            }
        },
    )
    bad_eval = client.post(
        f"/api/v1/inspections/{bad_id}/evaluate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert bad_eval.status_code == 200
    assert bad_eval.json()["status"] == "NON_COMPLIANT"
    assert bad_eval.json()["decision_reason"] == "ILLEGAL_PRICE_OVERSTICKERING"
