"""Google Drive folder → download → queue PO ingest jobs."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, require_role
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.hashing import sha256_file
from app.core.logging import get_logger
from app.models.document import Document
from app.models.job import Job
from app.schemas.drive import DriveFileResult, DriveSyncRequest, DriveSyncResponse
from app.services.google_drive import extract_folder_id, sync_folder_to_dir
from app.services.upload_normalize import allowed_upload, normalize_to_pdf

router = APIRouter(prefix="/drive", tags=["drive"])
logger = get_logger(__name__)


@router.post("/sync", response_model=DriveSyncResponse)
def sync_drive_folder(
    body: DriveSyncRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("reviewer"))],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DriveSyncResponse:
    """Download all PO files from a Drive folder and queue extraction into Postgres."""
    try:
        folder_id = extract_folder_id(body.folder_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    upload_root = Path(settings.upload_dir)
    drive_dir = upload_root / "drive" / folder_id
    drive_dir.mkdir(parents=True, exist_ok=True)

    try:
        downloaded = sync_folder_to_dir(body.folder_url, drive_dir, settings=settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.error("drive_sync_failed", error=str(exc))
        raise HTTPException(status_code=502, detail=f"Drive sync failed: {exc}") from exc

    if not downloaded:
        return DriveSyncResponse(
            folder_id=folder_id,
            queued=0,
            updated=0,
            duplicates=0,
            failed=0,
            skipped=0,
            files=[],
            message="No supported PO files found in that Drive folder "
            "(PDF / Word / images).",
        )

    results: list[DriveFileResult] = []
    queued = updated = duplicates = failed = skipped = 0
    # Default True in schema: every Sync fully re-extracts and replaces DB rows
    # so new Drive POs and updates always persist dates/amounts/terms/source_text.
    force_update = True if body.force_update is None else bool(body.force_update)

    for item in downloaded:
        if item["status"] != "downloaded" or not item.get("local_path"):
            failed += 1
            results.append(
                DriveFileResult(
                    filename=item["filename"],
                    drive_file_id=item.get("drive_file_id"),
                    status="failed",
                    error=item.get("error") or "download failed",
                )
            )
            continue

        local = Path(item["local_path"])
        if not allowed_upload(local.name) and local.suffix.lower() != ".pdf":
            skipped += 1
            results.append(
                DriveFileResult(
                    filename=item["filename"],
                    drive_file_id=item.get("drive_file_id"),
                    status="skipped",
                    message="Unsupported file type",
                )
            )
            continue

        # Multi-PO experience/catalog PDFs are not single contracts — skip sync
        fname_l = (item.get("filename") or local.name or "").lower()
        if "all po copies" in fname_l or "all po copy" in fname_l:
            skipped += 1
            results.append(
                DriveFileResult(
                    filename=item["filename"],
                    drive_file_id=item.get("drive_file_id"),
                    status="skipped",
                    message="Skipped multi-PO catalog/experience PDF (not a single PO)",
                )
            )
            continue

        try:
            pdf_path = normalize_to_pdf(local, upload_root / "normalized")
            digest = sha256_file(pdf_path)
            existing = db.scalars(select(Document).where(Document.sha256 == digest)).first()

            if existing and not force_update:
                duplicates += 1
                results.append(
                    DriveFileResult(
                        filename=item["filename"],
                        drive_file_id=item.get("drive_file_id"),
                        status="duplicate",
                        document_id=existing.id,
                        message="Already in database (same file hash). Pass force_update to refresh.",
                    )
                )
                continue

            is_refresh = existing is not None
            job = Job(
                job_type="ingest_document",
                status="pending",
                payload={
                    "path": str(pdf_path),
                    "original_path": str(local),
                    "filename": item["filename"],
                    "sha256": digest,
                    "uploaded_by": user.id,
                    "source": "google_drive",
                    "drive_folder_id": folder_id,
                    "drive_file_id": item.get("drive_file_id"),
                    # Always replace on Drive sync so every field is refreshed
                    "force_replace": True if force_update else bool(is_refresh),
                    "full_extract": True,
                    "existing_document_id": existing.id if existing else None,
                },
            )
            db.add(job)
            db.commit()
            db.refresh(job)
            if is_refresh:
                updated += 1
                status = "updating"
                message = "Re-extraction queued — will replace existing DB rows."
            else:
                queued += 1
                status = "queued"
                message = "Extraction job queued."
            results.append(
                DriveFileResult(
                    filename=item["filename"],
                    drive_file_id=item.get("drive_file_id"),
                    status=status,
                    job_id=job.id,
                    document_id=existing.id if existing else None,
                    message=message,
                )
            )
        except Exception as exc:  # noqa: BLE001
            failed += 1
            logger.warning("drive_queue_failed", file=item["filename"], error=str(exc))
            results.append(
                DriveFileResult(
                    filename=item["filename"],
                    drive_file_id=item.get("drive_file_id"),
                    status="failed",
                    error=str(exc),
                )
            )

    return DriveSyncResponse(
        folder_id=folder_id,
        queued=queued,
        updated=updated,
        duplicates=duplicates,
        failed=failed,
        skipped=skipped,
        files=results,
        message=(
            f"Drive sync done: {queued} new queued, {updated} updating (full re-extract), "
            f"{duplicates} skipped duplicates, {failed} failed, {skipped} skipped. "
            "Each file is fully extracted (header, lines, amounts, dates, terms, source text) "
            "and saved/replaced in Postgres for chatbot Q&A."
        ),
    )


@router.get("/ping")
def drive_config_ping(
    settings: Annotated[Settings, Depends(get_settings)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> dict:
    """Quick check whether Drive credentials are configured."""
    has_key = bool((settings.google_drive_api_key or "").strip())
    has_sa = bool((settings.google_service_account_json or "").strip())
    return {
        "configured": has_key or has_sa,
        "mode": "service_account" if has_sa else ("api_key" if has_key else "none"),
        "request_id": uuid.uuid4().hex[:8],
    }
