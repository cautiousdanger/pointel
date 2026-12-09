"""Schemas for multi-agent PO extract API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AgentExtractRequest(BaseModel):
    """Run 5 extract agents over a local folder and/or Drive folder URL."""

    folder_path: str | None = Field(
        default=None,
        description="Local directory of PO PDFs (inside container/host upload tree).",
    )
    folder_url: str | None = Field(
        default=None,
        description="Google Drive folder URL — download then extract with agents.",
    )
    agent_count: int = Field(default=5, ge=1, le=16)
    batch_size: int = Field(
        default=5,
        ge=1,
        le=20,
        description="PDFs claimed per agent before taking the next batch.",
    )
    force_replace: bool = Field(
        default=True,
        description="Replace existing DB rows for the same file/PO (full refresh).",
    )
    recursive: bool = True


class AgentFileResultOut(BaseModel):
    agent_id: int
    path: str
    filename: str
    status: str
    po_id: str | None = None
    po_number: str | None = None
    document_id: str | None = None
    line_item_count: int = 0
    error: str | None = None
    elapsed_sec: float | None = None


class AgentExtractResponse(BaseModel):
    agent_count: int
    batch_size: int
    total_files: int
    succeeded: int
    failed: int
    skipped: int
    elapsed_sec: float
    message: str
    results: list[AgentFileResultOut]
