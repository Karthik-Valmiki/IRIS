import cv2
import numpy as np


def _make_clean_png() -> bytes:
    img = np.full((600, 800, 3), 235, dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (760, 560), (30, 30, 30), 4)
    cv2.putText(img, "MRP Rs. 150.00", (70, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 3)
    cv2.putText(img, "NET QTY: 500 g", (70, 260), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 3)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _login(client, email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def test_officer_review_select_category_override_and_report(client):
    officer_token = _login(client, "officer@iris.gov.in", "Officer@123")
    png = _make_clean_png()

    # 1. Create inspection without category keywords -> REVIEW_REQUIRED (CATEGORY_UNIDENTIFIED)
    c_res = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {officer_token}"},
        files=[("files", ("front.png", png, "image/png"))],
        data={"enforce_batch_min": "false"},
    )
    insp_id = c_res.json()["id"]

    client.post(
        f"/api/v1/inspections/{insp_id}/ocr",
        headers={"Authorization": f"Bearer {officer_token}"},
        json={
            "tokens_by_frame": {
                "1": [
                    {"text": "Generic Name: Household Cleaner", "bbox": [50, 50, 400, 90], "confidence": 0.95},
                    {"text": "MRP Rs. 150.00", "bbox": [50, 110, 300, 150], "confidence": 0.96},
                    {"text": "NET QTY: 200 g", "bbox": [50, 170, 300, 210], "confidence": 0.94},
                    {"text": "MFG DATE: 06/2025", "bbox": [50, 230, 320, 270], "confidence": 0.93},
                    {"text": "Mfd by: NatureCo", "bbox": [50, 290, 400, 330], "confidence": 0.92},
                    {"text": "Consumer Care: 1800-000-111", "bbox": [50, 350, 450, 390], "confidence": 0.91},
                ]
            }
        },
    )
    ev_res = client.post(f"/api/v1/inspections/{insp_id}/evaluate", headers={"Authorization": f"Bearer {officer_token}"})
    assert ev_res.json()["status"] == "REVIEW_REQUIRED"
    assert ev_res.json()["decision_reason"] == "CATEGORY_UNIDENTIFIED"

    # 2. Officer selects category -> auto re-evaluates to COMPLIANT
    rev_res = client.post(
        f"/api/v1/inspections/{insp_id}/review",
        headers={"Authorization": f"Bearer {officer_token}"},
        json={"action": "SELECT_CATEGORY", "selected_category_id": "COSMETICS", "notes": "Verified bottle label"},
    )
    assert rev_res.status_code == 201
    assert rev_res.json()["new_status"] == "COMPLIANT"

    # 3. Override to NON_COMPLIANT and generate report
    ov_res = client.post(
        f"/api/v1/inspections/{insp_id}/review",
        headers={"Authorization": f"Bearer {officer_token}"},
        json={"action": "OVERRIDE_NON_COMPLIANT", "notes": "Physical seal damaged"},
    )
    assert ov_res.status_code == 201
    assert ov_res.json()["new_status"] == "NON_COMPLIANT"

    rep_res = client.post(
        f"/api/v1/inspections/{insp_id}/report",
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert rep_res.status_code == 201
    assert rep_res.json()["terminal_status"] == "NON_COMPLIANT"
    assert rep_res.json()["report_number"].startswith("LMPC-")


def test_admin_yaml_publish_audit_and_complaints(client):
    admin_token = _login(client, "admin@iris.gov.in", "Admin@123")
    officer_token = _login(client, "officer@iris.gov.in", "Officer@123")

    # Officer forbidden on admin endpoints
    assert client.get("/api/v1/admin/rules", headers={"Authorization": f"Bearer {officer_token}"}).status_code == 403

    yaml_src = """
rule_set:
  code: LMPC_PACKAGED_COMMODITIES_2011
  name: Legal Metrology (Packaged Commodities) Rules, 2011
  categories:
    - COSMETICS
version: "3.0.0"
effective_from: "2026-01-01"
effective_to: null
rules:
  - rule_code: LMPC_MRP_PRESENCE
    field_name: mrp
    primitive: PRESENCE
    severity: CRITICAL
    constraint:
      required: true
"""
    pub = client.post(
        "/api/v1/admin/rules/compile-yaml",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"yaml_source": yaml_src},
    )
    assert pub.status_code == 201
    assert pub.json()["version"] == "3.0.0"
    assert pub.json()["rule_count"] == 1

    rules_list = client.get("/api/v1/admin/rules", headers={"Authorization": f"Bearer {admin_token}"})
    assert rules_list.status_code == 200
    assert any(r["version"] == "3.0.0" for r in rules_list.json())

    logs = client.get("/api/v1/admin/audit-logs", headers={"Authorization": f"Bearer {admin_token}"})
    assert logs.status_code == 200
    assert any(l["action"] == "RULE_VERSION_PUBLISHED" for l in logs.json())

    complaints = client.get("/api/v1/admin/complaints", headers={"Authorization": f"Bearer {admin_token}"})
    assert complaints.status_code == 200
    assert len(complaints.json()) >= 1
