"""Schemas for Google Drive sync."""

from __future__ import annotations

from pydantic import BaseModel, Field


class DriveSyncRequest(BaseModel):
    folder_url: str = Field(..., min_length=8, description="Google Drive folder link or folder id")
    # Default True: re-extract existing files so DB stays fresh (no permanent "duplicate" skip)
    force_update: bool = Field(
        default=True,
        description="Re-queue extraction for files already in the database and replace old rows",
    )


class DriveFileResult(BaseModel):
    filename: str
    drive_file_id: str | None = None
    status: str
    job_id: str | None = None
    document_id: str | None = None
    message: str | None = None
    error: str | None = None


class DriveSyncResponse(BaseModel):
    folder_id: str
    queued: int
    updated: int = 0
    duplicates: int = 0
    failed: int
    skipped: int
    files: list[DriveFileResult]
    excel_export_url: str = "/api/pos/export?format=xlsx"
    message: str
