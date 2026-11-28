from dataclasses import dataclass

import cv2
import numpy as np

from app.services.image_quality import decode_image_bytes

DESKEW_ANGLE_THRESHOLD_DEG = 1.5
MIN_LABEL_WIDTH_PX = 1200


@dataclass(frozen=True)
class PreprocessResult:
    success: bool
    image_bytes: bytes | None
    deskew_angle_deg: float
    upscaled: bool
    width: int
    height: int
    reason: str | None = None


def _compute_skew_angle(gray: np.ndarray) -> float:
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180.0,
        threshold=80,
        minLineLength=max(30, gray.shape[1] // 8),
        maxLineGap=10,
    )
    if lines is None or len(lines) == 0:
        return 0.0

    angles: list[float] = []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        dx = int(x2) - int(x1)
        dy = int(y2) - int(y1)
        if dx == 0:
            continue
        angle = float(np.degrees(np.arctan2(dy, dx)))
        if -30.0 <= angle <= 30.0:
            angles.append(angle)

    if not angles:
        return 0.0
    return float(np.median(angles))


def _rotate_image(img: np.ndarray, angle_deg: float) -> np.ndarray:
    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    return cv2.warpAffine(
        img,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def _sauvola_binarize(gray: np.ndarray, window_size: int = 25, k: float = 0.2, r: float = 128.0) -> np.ndarray:
    """Fast O(HW) Sauvola adaptive binarization using integral images."""
    pad = window_size // 2
    padded = cv2.copyMakeBorder(gray, pad, pad, pad, pad, cv2.BORDER_REPLICATE).astype(np.float64)
    integral = cv2.integral(padded)
    integral_sq = cv2.integral(padded * padded)

    h, w = gray.shape
    area = float(window_size * window_size)

    y1 = np.arange(h)[:, None]
    x1 = np.arange(w)[None, :]
    y2 = y1 + window_size
    x2 = x1 + window_size

    sum_val = integral[y2, x2] - integral[y1, x2] - integral[y2, x1] + integral[y1, x1]
    sum_sq = integral_sq[y2, x2] - integral_sq[y1, x2] - integral_sq[y2, x1] + integral_sq[y1, x1]

    mean = sum_val / area
    var = np.maximum(0.0, (sum_sq / area) - (mean * mean))
    std = np.sqrt(var)

    threshold = mean * (1.0 + k * ((std / r) - 1.0))
    binary = np.where(gray.astype(np.float64) > threshold, 255, 0).astype(np.uint8)
    return binary


def preprocess_image(image_bytes: bytes) -> PreprocessResult:
    """Stage 2 Fixed Ordered Pipeline: Deskew -> Upscale -> CLAHE -> Bilateral -> Sauvola."""
    img = decode_image_bytes(image_bytes)
    if img is None:
        return PreprocessResult(
            success=False,
            image_bytes=None,
            deskew_angle_deg=0.0,
            upscaled=False,
            width=0,
            height=0,
            reason="PREPROCESSING_FAILED_DECODE",
        )

    # 1. Geometric alignment (deskew)
    gray_initial = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    skew_angle = _compute_skew_angle(gray_initial)
    if abs(skew_angle) > DESKEW_ANGLE_THRESHOLD_DEG:
        img = _rotate_image(img, -skew_angle)

    # 2. Resolution normalization (< 1200 px -> cubic upscale)
    h, w = img.shape[:2]
    upscaled = False
    if w < MIN_LABEL_WIDTH_PX and w > 0:
        scale = MIN_LABEL_WIDTH_PX / float(w)
        new_h = max(1, int(round(h * scale)))
        img = cv2.resize(img, (MIN_LABEL_WIDTH_PX, new_h), interpolation=cv2.INTER_CUBIC)
        upscaled = True

    # 3. Illumination correction (CLAHE on L-channel in LAB space)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_clahe = clahe.apply(l_chan)
    lab_clahe = cv2.merge((l_clahe, a_chan, b_chan))
    img_clahe = cv2.cvtColor(lab_clahe, cv2.COLOR_LAB2BGR)

    # 4. Denoising & edge preservation (Bilateral filter)
    denoised = cv2.bilateralFilter(img_clahe, d=9, sigmaColor=75, sigmaSpace=75)

    # 5. Adaptive binarization (Sauvola)
    gray_denoised = cv2.cvtColor(denoised, cv2.COLOR_BGR2GRAY)
    binarized = _sauvola_binarize(gray_denoised)

    # Sanity check: ensure binarized output is not completely blank
    if np.std(binarized) < 1.0:
        return PreprocessResult(
            success=False,
            image_bytes=None,
            deskew_angle_deg=round(skew_angle, 2),
            upscaled=upscaled,
            width=binarized.shape[1],
            height=binarized.shape[0],
            reason="PREPROCESSING_FAILED_BLANK",
        )

    ok, encoded = cv2.imencode(".png", binarized)
    if not ok:
        return PreprocessResult(
            success=False,
            image_bytes=None,
            deskew_angle_deg=round(skew_angle, 2),
            upscaled=upscaled,
            width=binarized.shape[1],
            height=binarized.shape[0],
            reason="PREPROCESSING_FAILED_ENCODE",
        )

    return PreprocessResult(
        success=True,
        image_bytes=encoded.tobytes(),
        deskew_angle_deg=round(skew_angle, 2),
        upscaled=upscaled,
        width=binarized.shape[1],
        height=binarized.shape[0],
    )
