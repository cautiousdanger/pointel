"""Multi-agent PO extract: 5 agents × 5 PDFs batches → full header + lines in DB."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, require_role
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.logging import get_logger
from app.schemas.agents import (
    AgentExtractRequest,
    AgentExtractResponse,
    AgentFileResultOut,
)
from app.services.google_drive import extract_folder_id, sync_folder_to_dir
from app.services.po_extract_agents import list_po_files, run_po_extract_agents

router = APIRouter(prefix="/agents", tags=["agents"])
logger = get_logger(__name__)


@router.post("/extract", response_model=AgentExtractResponse)
def run_extract_agents(
    body: AgentExtractRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("reviewer"))],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AgentExtractResponse:
    """Download (optional) + run N agents that each claim ``batch_size`` PDFs until done.

    Each success stores separated PO header and line items (description, item codes
    in extra_fields, qty, prices, vendor/customer, amounts, terms, source text).
    """
    _ = db  # auth/db session for RBAC consistency
    paths: list[Path] = []

    if body.folder_url:
        try:
            folder_id = extract_folder_id(body.folder_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        drive_dir = Path(settings.upload_dir) / "drive" / folder_id
        drive_dir.mkdir(parents=True, exist_ok=True)
        try:
            sync_folder_to_dir(body.folder_url, drive_dir, settings=settings)
        except Exception as exc:  # noqa: BLE001
            logger.error("agent_drive_sync_failed", error=str(exc))
            raise HTTPException(status_code=502, detail=f"Drive sync failed: {exc}") from exc
        paths.extend(list_po_files(drive_dir, recursive=True))

    if body.folder_path:
        root = Path(body.folder_path)
        if not root.is_absolute():
            root = Path(settings.upload_dir) / body.folder_path
        if not root.exists():
            raise HTTPException(status_code=400, detail=f"folder_path not found: {root}")
        paths.extend(list_po_files(root, recursive=body.recursive))

    if not body.folder_url and not body.folder_path:
        # Default: latest Drive sync tree under uploads/drive
        drive_root = Path(settings.upload_dir) / "drive"
        if drive_root.exists():
            paths.extend(list_po_files(drive_root, recursive=True))

    # Dedupe by resolved path
    seen: set[str] = set()
    unique: list[Path] = []
    for p in paths:
        key = str(p.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(p)

    if not unique:
        raise HTTPException(
            status_code=400,
            detail="No PO PDFs found. Pass folder_url and/or folder_path.",
        )

    logger.info(
        "agent_extract_start",
        user=user.email,
        files=len(unique),
        agents=body.agent_count,
        batch=body.batch_size,
    )
    summary = run_po_extract_agents(
        unique,
        agent_count=body.agent_count,
        batch_size=body.batch_size,
        force_replace=body.force_replace,
    )
    return AgentExtractResponse(
        agent_count=summary.agent_count,
        batch_size=summary.batch_size,
        total_files=summary.total_files,
        succeeded=summary.succeeded,
        failed=summary.failed,
        skipped=summary.skipped,
        elapsed_sec=summary.elapsed_sec,
        message=summary.message,
        results=[AgentFileResultOut(**r.__dict__) for r in summary.results],
    )


@router.get("/extract/help")
def extract_help() -> dict[str, str]:
    return {
        "flow": "understand list → 5 agents claim 5 PDFs each → extract → store header+lines → next batch",
        "post": "POST /api/agents/extract",
        "example": (
            '{"folder_url":"https://drive.google.com/drive/folders/...","agent_count":5,"batch_size":5}'
        ),
        "cli": "python -m app.workers.po_agents --dir /data/uploads/drive --agents 5 --batch 5",
    }
