"""Document upload, list, and PDF download."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, require_role
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.hashing import sha256_file
from app.models.document import Document
from app.models.job import Job
from app.schemas.common import Paginated
from app.schemas.document import DocumentOut, UploadResponse
from app.services.upload_normalize import allowed_upload, normalize_to_pdf

router = APIRouter(prefix="/documents", tags=["documents"])


async def _queue_one_file(
    db: Session,
    user: CurrentUser,
    settings: Settings,
    file: UploadFile,
) -> UploadResponse:
    if not file.filename or not allowed_upload(file.filename):
        raise HTTPException(
            status_code=400,
            detail="Supported uploads: PDF, Word (.docx), PNG, JPG, TIFF, WEBP",
        )

    upload_root = Path(settings.upload_dir)
    upload_root.mkdir(parents=True, exist_ok=True)
    raw_dest = upload_root / f"{uuid.uuid4().hex}_{file.filename}"
    with raw_dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    try:
        pdf_path = normalize_to_pdf(raw_dest, upload_root / "normalized")
    except Exception as exc:  # noqa: BLE001
        raw_dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not process file: {exc}") from exc

    digest = sha256_file(pdf_path)
    existing = db.scalars(select(Document).where(Document.sha256 == digest)).first()
    if existing:
        if pdf_path != raw_dest:
            pdf_path.unlink(missing_ok=True)
        raw_dest.unlink(missing_ok=True)
        return UploadResponse(
            document_id=existing.id,
            job_id="",
            filename=existing.filename,
            status="duplicate",
            message="Document already ingested (same SHA-256).",
        )

    job = Job(
        job_type="ingest_document",
        status="pending",
        payload={
            "path": str(pdf_path),
            "original_path": str(raw_dest),
            "filename": file.filename,
            "sha256": digest,
            "uploaded_by": user.id,
        },
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return UploadResponse(
        document_id=None,
        job_id=job.id,
        filename=file.filename,
        status="queued",
        message="Extraction job queued.",
    )


@router.get("", response_model=Paginated[DocumentOut])
def list_documents(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
) -> Paginated[DocumentOut]:
    """List ingested documents."""
    total = db.scalar(select(func.count()).select_from(Document)) or 0
    rows = db.scalars(
        select(Document)
        .order_by(Document.ingested_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Paginated(
        items=[DocumentOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=list[UploadResponse])
async def upload_documents(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("reviewer"))],
    settings: Annotated[Settings, Depends(get_settings)],
    files: list[UploadFile] = File(...),
) -> list[UploadResponse]:
    """Upload one or more PO files (PDF / Word / images) and queue extraction."""
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")
    results: list[UploadResponse] = []
    for file in files:
        results.append(await _queue_one_file(db, user, settings, file))
    return results


@router.post("/upload", response_model=UploadResponse)
async def upload_document(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("reviewer"))],
    settings: Annotated[Settings, Depends(get_settings)],
    file: UploadFile = File(...),
) -> UploadResponse:
    """Store a single file and enqueue an ingest job (compat endpoint)."""
    return await _queue_one_file(db, user, settings, file)


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> DocumentOut:
    """Get document metadata."""
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return DocumentOut.model_validate(doc)


@router.get("/{document_id}/download")
def download_document(
    document_id: str,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> FileResponse:
    """Stream the original/normalized PDF for in-app viewing."""
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    path = Path(doc.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="PDF file missing on disk")
    return FileResponse(path, media_type="application/pdf", filename=doc.filename)
