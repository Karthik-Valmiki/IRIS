from datetime import date

import cv2
import numpy as np

from app.services.field_extractor import (
    extract_fields_from_tokens,
    normalize_date,
    normalize_mrp,
    normalize_net_quantity,
)
from app.services.ocr_pipeline import OcrToken, run_cascade_ocr


class _StubEngine:
    def __init__(self, responses):
        self._responses = list(responses)
        self._idx = 0

    def recognize(self, image: np.ndarray) -> list[OcrToken]:
        if self._idx < len(self._responses):
            res = self._responses[self._idx]
            self._idx += 1
            return res
        return self._responses[-1] if self._responses else []


def _dummy_png() -> bytes:
    img = np.full((600, 800, 3), 240, dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_cascade_ocr_tier1_variants_and_tier2_fallback():
    png = _dummy_png()

    # 1. Tier 1 passes directly (>= 0.85)
    t1_good = _StubEngine([[OcrToken("MRP Rs. 150", [10, 10, 200, 40], 0.92)]])
    out1 = run_cascade_ocr(png, tier1_engine=t1_good)
    assert out1.tier == "TIER1_FAST"
    assert out1.status == "PASS"

    # 2. Tier 1 low conf (0.60), Variant A restores to 0.91
    t1_var_recovers = _StubEngine(
        [
            [OcrToken("MRP Rs. 150", [10, 10, 200, 40], 0.60)],
            [OcrToken("MRP Rs. 150", [10, 10, 200, 40], 0.91)],
        ]
    )
    out2 = run_cascade_ocr(png, tier1_engine=t1_var_recovers)
    assert out2.tier == "TIER1_VARIANT_A"
    assert out2.status == "PASS"

    # 3. Tier 1 + variants stay at 0.55, Tier 2 reaches 0.76 -> LOW_CONFIDENCE
    t1_weak = _StubEngine([[OcrToken("MRP 150", [10, 10, 200, 40], 0.55)]])
    t2_ok = _StubEngine([[OcrToken("MRP Rs. 150", [10, 10, 200, 40], 0.76)]])
    out3 = run_cascade_ocr(png, tier1_engine=t1_weak, tier2_engine=t2_ok)
    assert out3.tier == "TIER2_FALLBACK"
    assert out3.status == "LOW_CONFIDENCE"

    # 4. Tier 2 < 0.70 -> REVIEW_REQUIRED
    t2_bad = _StubEngine([[OcrToken("???", [10, 10, 200, 40], 0.50)]])
    out4 = run_cascade_ocr(png, tier1_engine=t1_weak, tier2_engine=t2_bad)
    assert out4.status == "REVIEW_REQUIRED"


def test_field_extraction_and_canonical_normalization():
    tokens = [
        # Noise token (< 0.50) should be dropped
        OcrToken("garbage_noise", [10, 10, 50, 30], 0.30),
        # Inline MRP with Hindi/fuzzy anchor
        OcrToken("M.R.P", [50, 100, 150, 140], 0.95),
        OcrToken("Rs. 250.00", [170, 100, 320, 140], 0.93),
        # Net Qty with non-standard alias "0.5 Litres" -> 500 ml SI
        OcrToken("Net Wt", [50, 200, 160, 240], 0.92),
        OcrToken("0.5 Litres", [180, 200, 340, 240], 0.90),
        # Mfg Date vertical below anchor
        OcrToken("MFG DATE", [50, 300, 200, 340], 0.94),
        OcrToken("JAN 2026", [60, 350, 210, 390], 0.91),
        # Manufacturer inline
        OcrToken("Manufactured by: IRIS Foods Pvt Ltd", [50, 450, 600, 490], 0.89),
    ]
    extracted = extract_fields_from_tokens(tokens, 1000, 1000, today=date(2026, 11, 27))
    by_name = {e.field_name: e for e in extracted}

    assert by_name["mrp"].canonical_value == "250.00"
    assert by_name["mrp"].unit == "INR"
    assert by_name["net_quantity"].canonical_value == "0.5"
    assert by_name["net_quantity"].unit == "l"
    assert by_name["net_quantity"].si_base_value == 500.0
    assert by_name["net_quantity"].si_base_unit == "ml"
    assert by_name["manufacture_date"].canonical_value == "2026-01-01"
    assert by_name["manufacturer"].status == "VALID"


def test_normalization_immediate_violations():
    # Non-statutory unit (oz / lbs) -> NON_COMPLIANT
    _, unit, _, _, status, flag = normalize_net_quantity("16 oz")
    assert status == "NON_COMPLIANT"
    assert flag == "NON_STANDARD_UNIT_DECLARATION"

    # Post-dated manufacture date -> NON_COMPLIANT
    iso, d_status, d_flag = normalize_date("12/2099", forbid_future=True, today=date(2026, 11, 27))
    assert iso == "2099-12-01"
    assert d_status == "NON_COMPLIANT"
    assert d_flag == "POST_DATED_PACKAGING"

    # Currency helper
    mrp_val, curr, m_status, _ = normalize_mrp("₹ 99.50")
    assert mrp_val == "99.50"
    assert curr == "INR"
    assert m_status == "VALID"


def test_inspection_ocr_endpoint(client):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "officer@iris.gov.in", "password": "Officer@123"},
    )
    token = login.json()["access_token"]

    # Create clean synthetic PNG
    img = np.full((600, 800, 3), 235, dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (760, 560), (30, 30, 30), 4)
    cv2.putText(img, "MRP Rs. 150.00", (70, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 3)
    cv2.putText(img, "NET QTY: 500 g", (70, 260), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 3)
    ok, buf = cv2.imencode(".png", img)
    assert ok

    create_res = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {token}"},
        files=[("files", ("label.png", buf.tobytes(), "image/png"))],
        data={"enforce_batch_min": "false"},
    )
    assert create_res.status_code == 201
    insp_id = create_res.json()["id"]

    ocr_res = client.post(
        f"/api/v1/inspections/{insp_id}/ocr",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "tokens_by_frame": {
                "1": [
                    {"text": "MRP Rs. 150.00", "bbox": [70, 120, 400, 170], "confidence": 0.94},
                    {"text": "NET QTY: 500 g", "bbox": [70, 230, 400, 280], "confidence": 0.92},
                ]
            }
        },
    )
    assert ocr_res.status_code == 200
    body = ocr_res.json()
    assert body["status"] == "OCR_COMPLETED"
    assert len(body["ocr_results"]) == 1
    names = {f["field_name"]: f for f in body["extracted_fields"]}
    assert names["mrp"]["canonical_value"] == "150.00"
    assert names["net_quantity"]["si_base_value"] == 500.0
    assert names["net_quantity"]["si_base_unit"] == "g"

    get_res = client.get(
        f"/api/v1/inspections/{insp_id}/fields",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert get_res.status_code == 200
    assert len(get_res.json()["extracted_fields"]) == 2
