from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, record_audit
from app.core.config import settings
from app.db.session import get_db
from app.models import (
    ExtractedField,
    Image,
    Inspection,
    OcrResult,
    ProductCategory,
    Report,
    Review,
    User,
)
from app.schemas.inspection import (
    CategoryOut,
    EvaluateRequest,
    EvidenceOut,
    ExtractedFieldOut,
    FindingOut,
    ImageOut,
    InspectionDetailOut,
    InspectionFieldsOut,
    InspectionResultsOut,
    InspectionSummaryOut,
    OcrResultOut,
    OcrRunRequest,
    ReportOut,
    ReviewOut,
    ReviewRequest,
)
from app.services.field_extractor import extract_fields_from_tokens
from app.services.image_preprocess import preprocess_image
from app.services.image_quality import assess_image_quality
from app.services.ocr_pipeline import OcrToken, run_cascade_ocr
from app.services.pipeline_orchestrator import run_evaluation_pipeline
from app.services.storage import get_storage

router = APIRouter(prefix="/inspections", tags=["inspections"])

ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}


def _to_image_out(img: Image) -> ImageOut:
    return ImageOut(
        id=img.id,
        frame_index=img.frame_index,
        mime_type=img.mime_type,
        file_size=img.file_size,
        width=img.width,
        height=img.height,
        quality_status=img.quality_status,
        quality_metrics=img.quality_metrics,
        has_preprocessed=bool(img.preprocessed_key),
    )


def _to_detail_out(insp: Inspection) -> InspectionDetailOut:
    return InspectionDetailOut(
        id=insp.id,
        officer_id=insp.officer_id,
        status=insp.status,
        decision_reason=insp.decision_reason,
        category_id=insp.category_id,
        pdp_area_cm2=insp.pdp_area_cm2,
        created_at=insp.created_at,
        updated_at=insp.updated_at,
        image_count=len(insp.images),
        images=[_to_image_out(i) for i in sorted(insp.images, key=lambda x: x.frame_index)],
    )


def _check_ownership(insp: Inspection, user: User) -> None:
    if user.role.name != "ADMIN" and insp.officer_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this inspection.",
        )


@router.post("", response_model=InspectionDetailOut, status_code=status.HTTP_201_CREATED)
async def create_inspection(
    request: Request,
    files: Annotated[list[UploadFile], File(...)],
    idempotency_key: Annotated[str | None, Form()] = None,
    pdp_area_cm2: Annotated[float | None, Form()] = None,
    enforce_batch_min: Annotated[bool, Form()] = True,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(status_code=400, detail="At least one image must be uploaded.")
    if len(files) > settings.MAX_UPLOAD_IMAGES:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {settings.MAX_UPLOAD_IMAGES} images allowed per inspection.",
        )

    if idempotency_key:
        existing = db.query(Inspection).filter(Inspection.idempotency_key == idempotency_key).first()
        if existing:
            _check_ownership(existing, current_user)
            return _to_detail_out(existing)

    raw_payloads: list[tuple[int, str, str, bytes]] = []
    for idx, upload in enumerate(files, start=1):
        mime = (upload.content_type or "").lower()
        if mime not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported MIME type '{mime}' on file #{idx}. Allowed: {sorted(ALLOWED_MIME_TYPES)}",
            )
        data = await upload.read()
        if not data:
            raise HTTPException(status_code=400, detail=f"Uploaded file #{idx} is empty.")
        if len(data) > settings.MAX_IMAGE_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File #{idx} exceeds max size of {settings.MAX_IMAGE_SIZE_BYTES} bytes.",
            )
        ext = Path(upload.filename or "frame.jpg").suffix or ".jpg"
        raw_payloads.append((idx, mime, ext, data))

    inspection = Inspection(
        officer_id=current_user.id,
        idempotency_key=idempotency_key,
        status="PROCESSING",
        pdp_area_cm2=pdp_area_cm2,
    )
    db.add(inspection)
    db.flush()

    storage = get_storage()
    passing_count = 0

    for idx, mime, ext, data in raw_payloads:
        raw_key = f"inspections/{inspection.id}/raw/frame_{idx}{ext}"
        storage.put_bytes(raw_key, data, mime)

        qa = assess_image_quality(data)
        quality_status = qa.status
        metrics = qa.to_dict()
        preprocessed_key: str | None = None

        if qa.passed:
            prep = preprocess_image(data)
            metrics["preprocess"] = {
                "success": prep.success,
                "deskew_angle_deg": prep.deskew_angle_deg,
                "upscaled": prep.upscaled,
                "reason": prep.reason,
            }
            if prep.success and prep.image_bytes is not None:
                preprocessed_key = f"inspections/{inspection.id}/preprocessed/frame_{idx}.png"
                storage.put_bytes(preprocessed_key, prep.image_bytes, "image/png")
                passing_count += 1
            else:
                quality_status = "PREPROCESSING_FAILED"

        db.add(
            Image(
                inspection_id=inspection.id,
                frame_index=idx,
                object_key=raw_key,
                preprocessed_key=preprocessed_key,
                mime_type=mime,
                file_size=len(data),
                width=qa.width,
                height=qa.height,
                quality_status=quality_status,
                quality_metrics=metrics,
            )
        )

    # Partial Batch Grace Protocol: 6 of 8 (or all if <6 uploaded when enforce_batch_min=False)
    required_passing = settings.MIN_PASSING_FRAMES if (enforce_batch_min and len(raw_payloads) >= 6) else 1
    if passing_count < required_passing:
        inspection.status = "REVIEW_REQUIRED"
        inspection.decision_reason = "INSUFFICIENT_IMAGE_COVERAGE"
    else:
        inspection.status = "PREPROCESSED"
        inspection.decision_reason = None

    record_audit(
        db,
        actor_id=current_user.id,
        action="INSPECTION_CREATED",
        resource_type="INSPECTION",
        resource_id=inspection.id,
        details={
            "total_frames": len(raw_payloads),
            "passing_frames": passing_count,
            "status": inspection.status,
        },
        request=request,
    )
    db.commit()
    db.refresh(inspection)
    return _to_detail_out(inspection)


@router.get("", response_model=list[InspectionSummaryOut])
def list_inspections(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Inspection)
    if current_user.role.name != "ADMIN":
        query = query.filter(Inspection.officer_id == current_user.id)
    rows = query.order_by(Inspection.created_at.desc()).all()
    return [
        InspectionSummaryOut(
            id=r.id,
            officer_id=r.officer_id,
            status=r.status,
            decision_reason=r.decision_reason,
            category_id=r.category_id,
            pdp_area_cm2=r.pdp_area_cm2,
            created_at=r.created_at,
            updated_at=r.updated_at,
            image_count=len(r.images),
        )
        for r in rows
    ]


@router.get("/{inspection_id}", response_model=InspectionDetailOut)
def get_inspection(
    inspection_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)
    return _to_detail_out(insp)


@router.get("/{inspection_id}/images/{image_id}/file")
def get_image_file(
    inspection_id: str,
    image_id: str,
    variant: str = "raw",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)

    img = db.query(Image).filter(Image.id == image_id, Image.inspection_id == inspection_id).first()
    if not img:
        raise HTTPException(status_code=404, detail="Image not found.")

    key = img.preprocessed_key if variant == "preprocessed" and img.preprocessed_key else img.object_key
    media_type = "image/png" if key == img.preprocessed_key else img.mime_type
    data = get_storage().get_bytes(key)
    return Response(content=data, media_type=media_type)


@router.post("/{inspection_id}/ocr", response_model=InspectionFieldsOut)
def run_inspection_ocr(
    inspection_id: str,
    request: Request,
    payload: OcrRunRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)

    passing_images = [
        img for img in sorted(insp.images, key=lambda x: x.frame_index) if img.quality_status == "PASS"
    ]
    if not passing_images:
        raise HTTPException(status_code=400, detail="No passing images available for OCR.")

    # Clear prior OCR / extracted fields if re-running
    db.query(ExtractedField).filter(ExtractedField.inspection_id == insp.id).delete()
    db.query(OcrResult).filter(OcrResult.inspection_id == insp.id).delete()
    db.flush()

    storage = get_storage()
    tokens_map = payload.tokens_by_frame if payload and payload.tokens_by_frame else {}

    ocr_rows: list[OcrResult] = []
    field_rows: list[ExtractedField] = []
    any_ocr_success = False

    for img in passing_images:
        key = img.preprocessed_key or img.object_key
        img_bytes = storage.get_bytes(key)
        raw_toks = tokens_map.get(img.frame_index)
        prebuilt = (
            [
                OcrToken(
                    text=t.text,
                    bbox=t.bbox,
                    confidence=t.confidence,
                    surface_layer=t.surface_layer,
                )
                for t in raw_toks
            ]
            if raw_toks is not None
            else None
        )

        ocr_out = run_cascade_ocr(img_bytes, prebuilt_tokens=prebuilt)
        if ocr_out.status in ("PASS", "LOW_CONFIDENCE"):
            any_ocr_success = True

        ocr_row = OcrResult(
            image_id=img.id,
            inspection_id=insp.id,
            tier=ocr_out.tier,
            mean_confidence=ocr_out.mean_confidence,
            tokens=[t.to_dict() for t in ocr_out.tokens],
        )
        db.add(ocr_row)
        ocr_rows.append(ocr_row)

        extracted = extract_fields_from_tokens(
            ocr_out.tokens,
            ocr_out.frame_width or (img.width or 1200),
            ocr_out.frame_height or (img.height or 900),
        )
        for cand in extracted:
            ef = ExtractedField(
                inspection_id=insp.id,
                image_id=img.id,
                field_name=cand.field_name,
                raw_value=cand.raw_value,
                canonical_value=cand.canonical_value,
                unit=cand.unit,
                si_base_value=cand.si_base_value,
                si_base_unit=cand.si_base_unit,
                confidence=cand.confidence,
                bbox_norm=cand.bbox_norm,
                surface_layer=cand.surface_layer,
                status=cand.violation_flag or cand.status,
            )
            db.add(ef)
            field_rows.append(ef)

    if any_ocr_success and insp.status != "REVIEW_REQUIRED":
        insp.status = "OCR_COMPLETED"
    elif not any_ocr_success:
        insp.status = "REVIEW_REQUIRED"
        insp.decision_reason = "OCR_EXTRACTION_INSUFFICIENT"

    record_audit(
        db,
        actor_id=current_user.id,
        action="INSPECTION_OCR_COMPLETED",
        resource_type="INSPECTION",
        resource_id=insp.id,
        details={"frames_processed": len(passing_images), "fields_extracted": len(field_rows)},
        request=request,
    )
    db.commit()
    for r in ocr_rows:
        db.refresh(r)
    for f in field_rows:
        db.refresh(f)

    return InspectionFieldsOut(
        inspection_id=insp.id,
        status=insp.status,
        ocr_results=[OcrResultOut.model_validate(r) for r in ocr_rows],
        extracted_fields=[ExtractedFieldOut.model_validate(f) for f in field_rows],
    )


@router.get("/{inspection_id}/fields", response_model=InspectionFieldsOut)
def get_inspection_fields(
    inspection_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)
    return InspectionFieldsOut(
        inspection_id=insp.id,
        status=insp.status,
        ocr_results=[OcrResultOut.model_validate(r) for r in insp.ocr_results],
        extracted_fields=[ExtractedFieldOut.model_validate(f) for f in insp.extracted_fields],
    )


def _to_results_out(insp: Inspection) -> InspectionResultsOut:
    return InspectionResultsOut(
        inspection_id=insp.id,
        status=insp.status,
        decision_reason=insp.decision_reason,
        category_id=insp.category_id,
        category_confidence=insp.category_confidence,
        category_method=insp.category_method,
        locked_rule_version_id=insp.locked_rule_version_id,
        state_vector=insp.state_vector,
        evidences=[EvidenceOut.model_validate(e) for e in insp.evidences],
        findings=[FindingOut.model_validate(f) for f in insp.findings],
    )


@router.post("/{inspection_id}/evaluate", response_model=InspectionResultsOut)
def evaluate_inspection(
    inspection_id: str,
    payload: EvaluateRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)

    if payload and payload.async_mode:
        from app.worker import enqueue_inspection

        insp.status = "QUEUED"
        db.commit()
        enqueue_inspection(insp.id, actor_id=current_user.id)
        db.refresh(insp)
        return _to_results_out(insp)

    updated = run_evaluation_pipeline(
        db,
        insp.id,
        actor_id=current_user.id,
        override_category_id=payload.override_category_id if payload else None,
    )
    return _to_results_out(updated)


@router.get("/{inspection_id}/results", response_model=InspectionResultsOut)
def get_inspection_results(
    inspection_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)
    return _to_results_out(insp)


@router.get("/meta/categories", response_model=list[CategoryOut])
def list_categories(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return [CategoryOut.model_validate(c) for c in db.query(ProductCategory).order_by(ProductCategory.name).all()]


@router.post("/{inspection_id}/review", response_model=ReviewOut, status_code=status.HTTP_201_CREATED)
def submit_officer_review(
    inspection_id: str,
    payload: ReviewRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)

    action = payload.action.upper().strip()
    valid_actions = {
        "ACCEPT",
        "OVERRIDE_COMPLIANT",
        "OVERRIDE_NON_COMPLIANT",
        "REQUEST_REINSPECTION",
        "SELECT_CATEGORY",
    }
    if action not in valid_actions:
        raise HTTPException(status_code=400, detail=f"Invalid review action '{action}'.")

    prev_status = insp.status

    if action == "SELECT_CATEGORY":
        if not payload.selected_category_id:
            raise HTTPException(status_code=400, detail="selected_category_id is required for SELECT_CATEGORY.")
        cat = db.query(ProductCategory).filter(ProductCategory.id == payload.selected_category_id).first()
        if not cat:
            raise HTTPException(status_code=400, detail="Unknown product category.")
        insp.category_id = cat.id
        insp.category_method = "officer_override"
        insp.category_confidence = 1.0
        db.flush()
        insp = run_evaluation_pipeline(db, insp.id, actor_id=current_user.id, override_category_id=cat.id)
        new_status = insp.status
    elif action == "OVERRIDE_COMPLIANT":
        insp.status = "COMPLIANT"
        insp.decision_reason = "OFFICER_OVERRIDE_COMPLIANT"
        insp.completed_at = datetime.now(timezone.utc)
        new_status = "COMPLIANT"
    elif action == "OVERRIDE_NON_COMPLIANT":
        insp.status = "NON_COMPLIANT"
        insp.decision_reason = "OFFICER_OVERRIDE_NON_COMPLIANT"
        insp.completed_at = datetime.now(timezone.utc)
        new_status = "NON_COMPLIANT"
    elif action == "REQUEST_REINSPECTION":
        insp.status = "REINSPECTION_REQUESTED"
        insp.decision_reason = "OFFICER_REQUESTED_REINSPECTION"
        new_status = "REINSPECTION_REQUESTED"
    else:  # ACCEPT
        new_status = insp.status
        insp.completed_at = insp.completed_at or datetime.now(timezone.utc)

    review = Review(
        inspection_id=insp.id,
        officer_id=current_user.id,
        action=action,
        previous_status=prev_status,
        new_status=new_status,
        notes=payload.notes,
        selected_category_id=payload.selected_category_id,
    )
    db.add(review)
    record_audit(
        db,
        actor_id=current_user.id,
        action=f"OFFICER_REVIEW_{action}",
        resource_type="INSPECTION",
        resource_id=insp.id,
        details={"previous_status": prev_status, "new_status": new_status, "notes": payload.notes},
        request=request,
    )
    db.commit()
    db.refresh(review)
    return ReviewOut.model_validate(review)


@router.post("/{inspection_id}/report", response_model=ReportOut, status_code=status.HTTP_201_CREATED)
def generate_report(
    inspection_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)

    summary = {
        "inspection_id": insp.id,
        "officer_id": insp.officer_id,
        "terminal_status": insp.status,
        "decision_reason": insp.decision_reason,
        "category_id": insp.category_id,
        "locked_rule_version_id": insp.locked_rule_version_id,
        "state_vector": insp.state_vector,
        "evidences": [
            {
                "field_name": e.field_name,
                "resolution_status": e.resolution_status,
                "resolved_value": e.resolved_value,
                "unit": e.unit,
                "confidence": e.confidence,
            }
            for e in insp.evidences
        ],
        "findings": [
            {
                "rule_code": f.rule_code,
                "field_name": f.field_name,
                "status": f.status,
                "violation_flag": f.violation_flag,
                "message": f.message,
            }
            for f in insp.findings
        ],
        "reviews": [
            {
                "action": r.action,
                "previous_status": r.previous_status,
                "new_status": r.new_status,
                "notes": r.notes,
            }
            for r in insp.reviews
        ],
    }

    report_num = f"LMPC-{insp.id[:8].upper()}-{len(insp.reports) + 1}"
    obj_key = f"inspections/{insp.id}/reports/{report_num}.json"
    get_storage().put_bytes(obj_key, json.dumps(summary, indent=2).encode("utf-8"), "application/json")

    report = Report(
        inspection_id=insp.id,
        report_number=report_num,
        terminal_status=insp.status,
        summary=summary,
        object_key=obj_key,
        generated_by=current_user.id,
    )
    db.add(report)
    record_audit(
        db,
        actor_id=current_user.id,
        action="REPORT_GENERATED",
        resource_type="REPORT",
        resource_id=report_num,
        details={"inspection_id": insp.id, "terminal_status": insp.status},
        request=request,
    )
    db.commit()
    db.refresh(report)
    return ReportOut.model_validate(report)


@router.get("/{inspection_id}/report", response_model=list[ReportOut])
def get_reports(
    inspection_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    _check_ownership(insp, current_user)
    return [ReportOut.model_validate(r) for r in sorted(insp.reports, key=lambda x: x.created_at, reverse=True)]
