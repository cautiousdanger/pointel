"""Document upload/list schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class DocumentOut(BaseModel):
    """Ingested document metadata."""

    id: str
    filename: str
    status: str
    page_count: int | None = None
    sha256: str
    is_scanned: bool
    sharepoint_url: str | None = None
    ingested_at: datetime
    job_id: str | None = None

    model_config = {"from_attributes": True}


class UploadResponse(BaseModel):
    """Response after queuing an upload for extraction."""

    document_id: str | None = None
    job_id: str
    filename: str
    status: str
    message: str
