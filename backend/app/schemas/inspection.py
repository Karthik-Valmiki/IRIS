from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    frame_index: int
    mime_type: str
    file_size: int
    width: int | None
    height: int | None
    quality_status: str
    quality_metrics: dict[str, Any] | None
    has_preprocessed: bool


class InspectionSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    officer_id: str
    status: str
    decision_reason: str | None
    category_id: str | None
    pdp_area_cm2: float | None
    created_at: datetime
    updated_at: datetime
    image_count: int


class InspectionDetailOut(InspectionSummaryOut):
    images: list[ImageOut]


class OcrTokenIn(BaseModel):
    text: str
    bbox: list[int]
    confidence: float
    surface_layer: str = "PRIMARY"


class OcrRunRequest(BaseModel):
    tokens_by_frame: dict[int, list[OcrTokenIn]] | None = None


class ExtractedFieldOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    image_id: str
    field_name: str
    raw_value: str
    canonical_value: str | None
    unit: str | None
    si_base_value: float | None
    si_base_unit: str | None
    confidence: float
    bbox_norm: list[int] | None
    surface_layer: str
    status: str


class OcrResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    image_id: str
    tier: str
    mean_confidence: float
    tokens: list[dict[str, Any]]


class InspectionFieldsOut(BaseModel):
    inspection_id: str
    status: str
    ocr_results: list[OcrResultOut]
    extracted_fields: list[ExtractedFieldOut]


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    field_name: str
    resolution_status: str
    resolved_value: str | None
    unit: str | None
    confidence: float | None
    candidates: list[dict[str, Any]] | None
    conflict_detail: dict[str, Any] | None


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    rule_code: str
    field_name: str
    primitive: str
    status: str
    violation_flag: str | None
    message: str
    details: dict[str, Any] | None


class EvaluateRequest(BaseModel):
    async_mode: bool = False
    override_category_id: str | None = None


class InspectionResultsOut(BaseModel):
    inspection_id: str
    status: str
    decision_reason: str | None
    category_id: str | None
    category_confidence: float | None
    category_method: str | None
    locked_rule_version_id: str | None
    state_vector: dict[str, Any] | None
    evidences: list[EvidenceOut]
    findings: list[FindingOut]


class ReviewRequest(BaseModel):
    action: str  # ACCEPT | OVERRIDE_COMPLIANT | OVERRIDE_NON_COMPLIANT | REQUEST_REINSPECTION | SELECT_CATEGORY
    notes: str | None = None
    selected_category_id: str | None = None


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    inspection_id: str
    officer_id: str
    action: str
    previous_status: str
    new_status: str
    notes: str | None
    selected_category_id: str | None
    created_at: datetime


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    inspection_id: str
    report_number: str
    terminal_status: str
    summary: dict[str, Any]
    created_at: datetime


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    description: str | None
