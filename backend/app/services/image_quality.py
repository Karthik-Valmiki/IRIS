from dataclasses import asdict, dataclass
from typing import Any

import cv2
import numpy as np

BLUR_MIN_THRESHOLD = 100.0
GLARE_MAX_RATIO = 0.15
MIN_TEXT_HEIGHT_PX = 20.0
MIN_FRAMING_RATIO = 0.40


@dataclass(frozen=True)
class QualityAssessmentResult:
    passed: bool
    status: str  # "PASS" | "UNREADABLE_VIEW_FLAGGED"
    failed_metric: str | None
    blur_score: float
    glare_ratio: float
    estimated_text_height_px: float
    framing_ratio: float
    width: int
    height: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def decode_image_bytes(image_bytes: bytes) -> np.ndarray | None:
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    if arr.size == 0:
        return None
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def _estimate_text_block_height(gray: np.ndarray) -> float:
    """Estimate target text block height using morphological gradient and horizontal dilation."""
    grad_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, grad_kernel)
    _, bw = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 1))
    connected = cv2.dilate(bw, horiz_kernel, iterations=1)
    contours, _ = cv2.findContours(connected, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    heights: list[int] = []
    img_h, img_w = gray.shape
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if w >= 12 and 6 <= h <= img_h * 0.25 and w <= img_w * 0.85:
            heights.append(h)

    if not heights:
        return 0.0
    return float(np.percentile(heights, 75))


def _estimate_framing_ratio(gray: np.ndarray) -> float:
    """Estimate fraction of frame occupied by the primary package canvas."""
    h, w = gray.shape
    total_area = float(h * w)
    if total_area == 0:
        return 0.0

    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 30, 120)
    dilated = cv2.dilate(edges, np.ones((7, 7), np.uint8), iterations=2)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return 0.0

    largest = max(contours, key=cv2.contourArea)
    x, y, bw, bh = cv2.boundingRect(largest)
    bbox_area = float(bw * bh)
    return min(1.0, bbox_area / total_area)


def assess_image_quality(image_bytes: bytes) -> QualityAssessmentResult:
    """Stage 1 Gatekeeper: run blur, glare, text resolution, and framing checks in sequence."""
    img = decode_image_bytes(image_bytes)
    if img is None:
        return QualityAssessmentResult(
            passed=False,
            status="UNREADABLE_VIEW_FLAGGED",
            failed_metric="INVALID_IMAGE",
            blur_score=0.0,
            glare_ratio=1.0,
            estimated_text_height_px=0.0,
            framing_ratio=0.0,
            width=0,
            height=0,
        )

    height, width = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 1. Blur (Variance of Laplacian)
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    # 2. Glare / overexposure ratio: pixels(I > 245) / total_pixels
    glare_ratio = float(np.count_nonzero(gray > 245)) / float(gray.size)

    # 3. Minimum text resolution
    text_height_px = _estimate_text_block_height(gray)

    # 4. Framing ratio
    framing_ratio = _estimate_framing_ratio(gray)

    failed_metric: str | None = None
    if blur_score < BLUR_MIN_THRESHOLD:
        failed_metric = "BLUR_RETAKE"
    elif glare_ratio > GLARE_MAX_RATIO:
        failed_metric = "GLARE_RETAKE"
    elif text_height_px < MIN_TEXT_HEIGHT_PX:
        failed_metric = "LOW_RESOLUTION_RETAKE"
    elif framing_ratio < MIN_FRAMING_RATIO:
        failed_metric = "FRAMING_RETAKE"

    passed = failed_metric is None
    return QualityAssessmentResult(
        passed=passed,
        status="PASS" if passed else "UNREADABLE_VIEW_FLAGGED",
        failed_metric=failed_metric,
        blur_score=round(blur_score, 2),
        glare_ratio=round(glare_ratio, 4),
        estimated_text_height_px=round(text_height_px, 2),
        framing_ratio=round(framing_ratio, 4),
        width=width,
        height=height,
    )
