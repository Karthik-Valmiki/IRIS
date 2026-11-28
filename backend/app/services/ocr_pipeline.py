from dataclasses import asdict, dataclass
from typing import Any, Protocol

import cv2
import numpy as np

TIER1_CONF_PASS = 0.85
TIER2_CONF_MIN = 0.70


@dataclass(frozen=True)
class OcrToken:
    text: str
    bbox: list[int]  # [x_min, y_min, x_max, y_max]
    confidence: float
    surface_layer: str = "PRIMARY"  # PRIMARY | STICKER_OVERLAY | OUTER_CARTON

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FrameOcrOutput:
    tier: str  # "TIER1_FAST" | "TIER1_VARIANT_A" | "TIER1_VARIANT_B" | "TIER1_VARIANT_C" | "TIER2_FALLBACK" | "OCR_FAILED"
    mean_confidence: float
    status: str  # "PASS" | "LOW_CONFIDENCE" | "REVIEW_REQUIRED" | "OCR_FAILED"
    tokens: list[OcrToken]
    frame_width: int
    frame_height: int


class OcrEngine(Protocol):
    def recognize(self, image: np.ndarray) -> list[OcrToken]: ...


def apply_variant_a_sauvola(roi: np.ndarray) -> np.ndarray:
    """Variant A: Adaptive thresholding for low contrast / glossy glare."""
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
    return cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 21, 10
    )


def apply_variant_b_morphological(roi: np.ndarray) -> np.ndarray:
    """Variant B: Morphological dilation/erosion for broken dot-matrix / thermal prints."""
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    dilated = cv2.dilate(gray, kernel, iterations=1)
    return cv2.erode(dilated, kernel, iterations=1)


def apply_variant_c_gamma_clahe(roi: np.ndarray, gamma: float = 1.5) -> np.ndarray:
    """Variant C: Gamma + CLAHE adjustment for reflective metallic foil text."""
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
    inv_gamma = 1.0 / gamma
    table = np.array([((i / 255.0) ** inv_gamma) * 255 for i in range(256)], dtype=np.uint8)
    gamma_corrected = cv2.LUT(gray, table)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    return clahe.apply(gamma_corrected)


class PaddleOcrBackend:
    """Optional PaddleOCR backend when installed in the worker container."""

    def __init__(self) -> None:
        from paddleocr import PaddleOCR  # type: ignore

        self._ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)

    def recognize(self, image: np.ndarray) -> list[OcrToken]:
        result = self._ocr.ocr(image, cls=True)
        tokens: list[OcrToken] = []
        if not result:
            return tokens
        for line in result[0] or []:
            box, (text, conf) = line
            xs = [int(pt[0]) for pt in box]
            ys = [int(pt[1]) for pt in box]
            tokens.append(
                OcrToken(
                    text=str(text),
                    bbox=[min(xs), min(ys), max(xs), max(ys)],
                    confidence=float(conf),
                )
            )
        return tokens


def get_default_tier1_engine() -> OcrEngine | None:
    try:
        return PaddleOcrBackend()
    except Exception:
        return None


def _mean_conf(tokens: list[OcrToken]) -> float:
    if not tokens:
        return 0.0
    return round(sum(t.confidence for t in tokens) / len(tokens), 4)


def run_cascade_ocr(
    image_bytes: bytes,
    *,
    tier1_engine: OcrEngine | None = None,
    tier2_engine: OcrEngine | None = None,
    prebuilt_tokens: list[OcrToken] | None = None,
) -> FrameOcrOutput:
    """Stage 3 Two-Tier Cascade OCR with per-box preprocessing variants A/B/C."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR) if arr.size > 0 else None
    if img is None:
        return FrameOcrOutput(
            tier="OCR_FAILED",
            mean_confidence=0.0,
            status="OCR_FAILED",
            tokens=[],
            frame_width=0,
            frame_height=0,
        )

    h, w = img.shape[:2]

    # Deterministic token injection (used in unit tests or pre-extracted OCR payloads)
    if prebuilt_tokens is not None:
        mean_c = _mean_conf(prebuilt_tokens)
        if not prebuilt_tokens or mean_c < TIER2_CONF_MIN:
            return FrameOcrOutput(
                tier="TIER1_FAST",
                mean_confidence=mean_c,
                status="REVIEW_REQUIRED",
                tokens=prebuilt_tokens,
                frame_width=w,
                frame_height=h,
            )
        status = "PASS" if mean_c >= TIER1_CONF_PASS else "LOW_CONFIDENCE"
        return FrameOcrOutput(
            tier="TIER1_FAST",
            mean_confidence=mean_c,
            status=status,
            tokens=prebuilt_tokens,
            frame_width=w,
            frame_height=h,
        )

    engine1 = tier1_engine or get_default_tier1_engine()
    if engine1 is None:
        return FrameOcrOutput(
            tier="OCR_FAILED",
            mean_confidence=0.0,
            status="OCR_FAILED",
            tokens=[],
            frame_width=w,
            frame_height=h,
        )

    tokens = engine1.recognize(img)
    mean_c = _mean_conf(tokens)
    if tokens and mean_c >= TIER1_CONF_PASS:
        return FrameOcrOutput(
            tier="TIER1_FAST",
            mean_confidence=mean_c,
            status="PASS",
            tokens=tokens,
            frame_width=w,
            frame_height=h,
        )

    # Low confidence: apply targeted preprocessing variants A, B, C on low-conf ROIs (or full frame if empty)
    variants = [
        ("TIER1_VARIANT_A", apply_variant_a_sauvola),
        ("TIER1_VARIANT_B", apply_variant_b_morphological),
        ("TIER1_VARIANT_C", apply_variant_c_gamma_clahe),
    ]
    best_tokens = tokens
    best_conf = mean_c
    best_tier = "TIER1_FAST"

    for tier_name, fn in variants:
        if tokens:
            updated: list[OcrToken] = []
            for tok in tokens:
                if tok.confidence >= TIER1_CONF_PASS:
                    updated.append(tok)
                    continue
                x1, y1, x2, y2 = tok.bbox
                x1c, y1c = max(0, x1), max(0, y1)
                x2c, y2c = min(w, x2), min(h, y2)
                if x2c <= x1c or y2c <= y1c:
                    updated.append(tok)
                    continue
                roi_proc = fn(img[y1c:y2c, x1c:x2c])
                roi_tokens = engine1.recognize(roi_proc)
                if roi_tokens and _mean_conf(roi_tokens) > tok.confidence:
                    merged_text = " ".join(rt.text for rt in roi_tokens)
                    updated.append(
                        OcrToken(
                            text=merged_text,
                            bbox=tok.bbox,
                            confidence=_mean_conf(roi_tokens),
                            surface_layer=tok.surface_layer,
                        )
                    )
                else:
                    updated.append(tok)
            cand_conf = _mean_conf(updated)
        else:
            updated = engine1.recognize(fn(img))
            cand_conf = _mean_conf(updated)

        if cand_conf > best_conf:
            best_tokens = updated
            best_conf = cand_conf
            best_tier = tier_name

        if best_tokens and best_conf >= TIER1_CONF_PASS:
            return FrameOcrOutput(
                tier=best_tier,
                mean_confidence=best_conf,
                status="PASS",
                tokens=best_tokens,
                frame_width=w,
                frame_height=h,
            )

    # Tier 2 Fallback OCR
    if tier2_engine is not None:
        try:
            t2_tokens = tier2_engine.recognize(img)
            t2_conf = _mean_conf(t2_tokens)
            if t2_conf > best_conf:
                best_tokens = t2_tokens
                best_conf = t2_conf
                best_tier = "TIER2_FALLBACK"
        except Exception:
            return FrameOcrOutput(
                tier="OCR_FAILED",
                mean_confidence=best_conf,
                status="OCR_FAILED",
                tokens=best_tokens,
                frame_width=w,
                frame_height=h,
            )

    if not best_tokens or best_conf < TIER2_CONF_MIN:
        return FrameOcrOutput(
            tier=best_tier,
            mean_confidence=best_conf,
            status="REVIEW_REQUIRED",
            tokens=best_tokens,
            frame_width=w,
            frame_height=h,
        )

    return FrameOcrOutput(
        tier=best_tier,
        mean_confidence=best_conf,
        status="LOW_CONFIDENCE",
        tokens=best_tokens,
        frame_width=w,
        frame_height=h,
    )
