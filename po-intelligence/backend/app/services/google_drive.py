"""Google Drive folder listing + file download for PO batch ingest.

Supports:
- Public / "anyone with the link" folders via GOOGLE_DRIVE_API_KEY
- Private folders shared with a service account (GOOGLE_SERVICE_ACCOUNT_JSON)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.services.upload_normalize import ALLOWED_EXTENSIONS

logger = get_logger(__name__)

_FOLDER_ID_RE = re.compile(r"/folders/([a-zA-Z0-9_-]+)")
_FILE_ID_RE = re.compile(r"/file/d/([a-zA-Z0-9_-]+)")
_DRIVE_API = "https://www.googleapis.com/drive/v3"


@dataclass
class DriveFile:
    id: str
    name: str
    mime_type: str
    size: int | None = None


def extract_folder_id(url_or_id: str) -> str:
    """Parse a Drive folder URL or bare folder id."""
    raw = (url_or_id or "").strip()
    if not raw:
        raise ValueError("Drive folder URL is empty")
    if re.fullmatch(r"[a-zA-Z0-9_-]{10,}", raw) and "/folders/" not in raw:
        return raw
    m = _FOLDER_ID_RE.search(raw)
    if m:
        return m.group(1)
    # query ?id=
    parsed = urlparse(raw)
    qs = parse_qs(parsed.query)
    if "id" in qs and qs["id"]:
        return qs["id"][0]
    raise ValueError(
        "Could not find a Google Drive folder id. "
        "Use a link like https://drive.google.com/drive/folders/...."
    )


def _service_account_token(settings: Settings) -> str | None:
    raw = (settings.google_service_account_json or "").strip()
    if not raw:
        return None
    try:
        from google.auth.transport.requests import Request  # noqa: PLC0415
        from google.oauth2 import service_account  # noqa: PLC0415

        info: dict[str, Any]
        if raw.startswith("{"):
            info = json.loads(raw)
        else:
            info = json.loads(Path(raw).read_text(encoding="utf-8"))
        creds = service_account.Credentials.from_service_account_info(
            info,
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
        )
        creds.refresh(Request())
        return creds.token
    except Exception as exc:  # noqa: BLE001
        logger.warning("drive_service_account_failed", error=str(exc))
        return None


def _auth_params_and_headers(settings: Settings) -> tuple[dict[str, str], dict[str, str]]:
    params: dict[str, str] = {}
    headers: dict[str, str] = {}
    token = _service_account_token(settings)
    if token:
        headers["Authorization"] = f"Bearer {token}"
        return params, headers
    api_key = (settings.google_drive_api_key or "").strip()
    if api_key:
        params["key"] = api_key
        return params, headers
    raise ValueError(
        "Google Drive is not configured. Set GOOGLE_DRIVE_API_KEY "
        "(for folders shared as 'Anyone with the link') or "
        "GOOGLE_SERVICE_ACCOUNT_JSON (and share the folder with that service account)."
    )


def list_folder_files(folder_url: str, settings: Settings | None = None) -> list[DriveFile]:
    """List downloadable PO files inside a Drive folder (non-recursive one level + shared drives)."""
    settings = settings or get_settings()
    folder_id = extract_folder_id(folder_url)
    params, headers = _auth_params_and_headers(settings)
    q = f"'{folder_id}' in parents and trashed=false"
    files: list[DriveFile] = []
    page_token: str | None = None

    with httpx.Client(timeout=60.0) as client:
        while True:
            query = {
                **params,
                "q": q,
                "fields": "nextPageToken,files(id,name,mimeType,size)",
                "pageSize": "100",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                query["pageToken"] = page_token
            resp = client.get(f"{_DRIVE_API}/files", params=query, headers=headers)
            if resp.status_code >= 400:
                detail = resp.text[:400]
                raise ValueError(
                    f"Drive list failed ({resp.status_code}). "
                    "Check that the folder is shared correctly and credentials are valid. "
                    f"Details: {detail}"
                )
            payload = resp.json()
            for item in payload.get("files") or []:
                name = item.get("name") or "file"
                mime = item.get("mimeType") or ""
                # Skip nested folders in v1 (one-level); still accept Google Docs export later if needed
                if mime == "application/vnd.google-apps.folder":
                    continue
                suffix = Path(name).suffix.lower()
                is_gdoc = mime.startswith("application/vnd.google-apps.")
                if suffix not in ALLOWED_EXTENSIONS and not is_gdoc:
                    # Allow unnamed PDFs / octet-stream with .pdf in name already covered
                    if "pdf" not in mime.lower() and "word" not in mime.lower() and "image" not in mime.lower():
                        continue
                size_raw = item.get("size")
                files.append(
                    DriveFile(
                        id=item["id"],
                        name=name,
                        mime_type=mime,
                        size=int(size_raw) if size_raw is not None else None,
                    )
                )
            page_token = payload.get("nextPageToken")
            if not page_token:
                break
    return files


def download_file(
    file: DriveFile,
    dest_dir: Path,
    settings: Settings | None = None,
) -> Path:
    """Download a Drive file into dest_dir; export Google Docs as PDF when needed."""
    settings = settings or get_settings()
    dest_dir.mkdir(parents=True, exist_ok=True)
    params, headers = _auth_params_and_headers(settings)

    safe_name = re.sub(r"[^\w.\- ()\[\]]+", "_", file.name).strip() or f"{file.id}.bin"
    mime = file.mime_type or ""

    with httpx.Client(timeout=180.0, follow_redirects=True) as client:
        if mime.startswith("application/vnd.google-apps."):
            # Export Docs/Sheets to PDF for extraction
            export_mime = "application/pdf"
            url = f"{_DRIVE_API}/files/{file.id}/export"
            query = {**params, "mimeType": export_mime}
            if not safe_name.lower().endswith(".pdf"):
                safe_name = f"{Path(safe_name).stem}.pdf"
            resp = client.get(url, params=query, headers=headers)
        else:
            url = f"{_DRIVE_API}/files/{file.id}"
            query = {**params, "alt": "media"}
            resp = client.get(url, params=query, headers=headers)

        if resp.status_code >= 400:
            raise ValueError(f"Download failed for {file.name}: {resp.status_code} {resp.text[:200]}")

        out = dest_dir / f"{file.id[:8]}_{safe_name}"
        out.write_bytes(resp.content)
        return out


def sync_folder_to_dir(
    folder_url: str,
    dest_dir: Path,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """List + download all supported files. Returns metadata per file."""
    settings = settings or get_settings()
    files = list_folder_files(folder_url, settings=settings)
    results: list[dict[str, Any]] = []
    for f in files:
        try:
            path = download_file(f, dest_dir, settings=settings)
            results.append(
                {
                    "drive_file_id": f.id,
                    "filename": f.name,
                    "mime_type": f.mime_type,
                    "local_path": str(path),
                    "status": "downloaded",
                    "error": None,
                }
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("drive_download_failed", file=f.name, error=str(exc))
            results.append(
                {
                    "drive_file_id": f.id,
                    "filename": f.name,
                    "mime_type": f.mime_type,
                    "local_path": None,
                    "status": "failed",
                    "error": str(exc),
                }
            )
    return results
