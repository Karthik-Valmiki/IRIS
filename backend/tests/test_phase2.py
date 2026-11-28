import cv2
import numpy as np

from app.services.image_preprocess import preprocess_image
from app.services.image_quality import assess_image_quality


def _make_clean_label_png(width: int = 800, height: int = 600, angle: float = 0.0) -> bytes:
    """Create a synthetic high-contrast product label image that passes all quality gates."""
    img = np.full((height, width, 3), 235, dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (width - 40, height - 40), (30, 30, 30), 4)
    cv2.putText(img, "MRP Rs. 150.00 (Incl. of all taxes)", (70, 140), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 3)
    cv2.putText(img, "NET QTY: 500 g", (70, 230), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 3)
    cv2.putText(img, "MFG DATE: 01/2026", (70, 320), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (10, 10, 10), 3)
    cv2.putText(img, "Mfd by: IRIS Foods Pvt Ltd, Pune", (70, 410), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (10, 10, 10), 3)

    if angle != 0.0:
        m = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
        img = cv2.warpAffine(img, m, (width, height), borderValue=(235, 235, 235))

    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _make_blurry_png() -> bytes:
    raw = _make_clean_label_png()
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    blurred = cv2.GaussianBlur(img, (35, 35), 15)
    ok, buf = cv2.imencode(".png", blurred)
    assert ok
    return buf.tobytes()


def _make_glare_png() -> bytes:
    raw = _make_clean_label_png()
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    img[:300, :500] = 255
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _get_token(client, email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def test_quality_gate_metrics():
    clean = _make_clean_label_png()
    qa_clean = assess_image_quality(clean)
    assert qa_clean.passed is True
    assert qa_clean.status == "PASS"
    assert qa_clean.blur_score >= 100.0
    assert qa_clean.glare_ratio <= 0.15
    assert qa_clean.estimated_text_height_px >= 20.0
    assert qa_clean.framing_ratio >= 0.40

    blurry = _make_blurry_png()
    qa_blur = assess_image_quality(blurry)
    assert qa_blur.passed is False
    assert qa_blur.failed_metric == "BLUR_RETAKE"

    glare = _make_glare_png()
    qa_glare = assess_image_quality(glare)
    assert qa_glare.passed is False
    assert qa_glare.failed_metric == "GLARE_RETAKE"


def test_preprocessing_pipeline_deskew_and_upscale():
    skewed = _make_clean_label_png(width=800, height=600, angle=6.0)
    prep = preprocess_image(skewed)
    assert prep.success is True
    assert prep.upscaled is True
    assert prep.width == 1200
    assert abs(prep.deskew_angle_deg) > 1.5
    assert prep.image_bytes is not None


def test_partial_batch_grace_protocol_and_api(client):
    officer_token = _get_token(client, "officer@iris.gov.in", "Officer@123")
    admin_token = _get_token(client, "admin@iris.gov.in", "Admin@123")
    clean = _make_clean_label_png()
    blurry = _make_blurry_png()

    # 6 good + 2 blurry = 8 images -> PREPROCESSED
    files = [("files", (f"clean_{i}.png", clean, "image/png")) for i in range(6)] + [
        ("files", (f"blur_{i}.png", blurry, "image/png")) for i in range(2)
    ]
    res = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {officer_token}"},
        files=files,
        data={"idempotency_key": "batch-grace-pass-1", "pdp_area_cm2": "80.0"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "PREPROCESSED"
    assert body["image_count"] == 8
    statuses = [img["quality_status"] for img in body["images"]]
    assert statuses.count("PASS") == 6
    assert statuses.count("UNREADABLE_VIEW_FLAGGED") == 2

    # Idempotency check
    res_dup = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {officer_token}"},
        files=files,
        data={"idempotency_key": "batch-grace-pass-1"},
    )
    assert res_dup.status_code == 201
    assert res_dup.json()["id"] == body["id"]

    # Stream preprocessed image
    passing_img = next(i for i in body["images"] if i["quality_status"] == "PASS")
    img_res = client.get(
        f"/api/v1/inspections/{body['id']}/images/{passing_img['id']}/file?variant=preprocessed",
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert img_res.status_code == 200
    assert img_res.headers["content-type"] == "image/png"

    # Admin can view officer's inspection
    admin_get = client.get(
        f"/api/v1/inspections/{body['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_get.status_code == 200

    # 5 good + 3 blurry = 8 images -> REVIEW_REQUIRED (insufficient coverage)
    files_fail = [("files", (f"clean_{i}.png", clean, "image/png")) for i in range(5)] + [
        ("files", (f"blur_{i}.png", blurry, "image/png")) for i in range(3)
    ]
    res_fail = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {officer_token}"},
        files=files_fail,
    )
    assert res_fail.status_code == 201
    assert res_fail.json()["status"] == "REVIEW_REQUIRED"
    assert res_fail.json()["decision_reason"] == "INSUFFICIENT_IMAGE_COVERAGE"


def test_upload_validation_rejects_bad_mime_and_too_many(client):
    officer_token = _get_token(client, "officer@iris.gov.in", "Officer@123")
    bad_mime = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {officer_token}"},
        files=[("files", ("doc.pdf", b"%PDF-1.4", "application/pdf"))],
    )
    assert bad_mime.status_code == 400

    clean = _make_clean_label_png()
    too_many = client.post(
        "/api/v1/inspections",
        headers={"Authorization": f"Bearer {officer_token}"},
        files=[("files", (f"f{i}.png", clean, "image/png")) for i in range(9)],
    )
    assert too_many.status_code == 400
