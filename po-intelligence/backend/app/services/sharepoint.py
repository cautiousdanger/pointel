"""SharePoint connector interfaces (local folder + Graph stub)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class RemoteFile:
    """File metadata from a connector listing."""

    name: str
    path: str
    modified_at: datetime | None = None
    size_bytes: int | None = None
    content_hash: str | None = None
    download_url: str | None = None


class SharePointConnector(ABC):
    """Abstract connector for ingesting PO PDFs from SharePoint or local mirrors."""

    @abstractmethod
    def list_files(self, *, since: datetime | None = None) -> list[RemoteFile]:
        """List available PDF files, optionally after a watermark timestamp."""

    @abstractmethod
    def download(self, remote_path: str, local_dir: Path) -> Path:
        """Download a remote file into local_dir and return the local path."""


class LocalFolderConnector(SharePointConnector):
    """Read PDFs from a local directory tree (dev / manual sync)."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def list_files(self, *, since: datetime | None = None) -> list[RemoteFile]:
        files: list[RemoteFile] = []
        for path in sorted(self.root.rglob("*.pdf")):
            stat = path.stat()
            mtime = datetime.fromtimestamp(stat.st_mtime)
            if since and mtime < since:
                continue
            rel = str(path.relative_to(self.root)).replace("\\", "/")
            files.append(
                RemoteFile(
                    name=path.name,
                    path=rel,
                    modified_at=mtime,
                    size_bytes=stat.st_size,
                )
            )
        return files

    def download(self, remote_path: str, local_dir: Path) -> Path:
        source = self.root / remote_path
        if not source.is_file():
            raise FileNotFoundError(remote_path)
        local_dir.mkdir(parents=True, exist_ok=True)
        target = local_dir / source.name
        if source.resolve() != target.resolve():
            target.write_bytes(source.read_bytes())
        return target


@dataclass
class GraphSharePointConnector(SharePointConnector):
    """Microsoft Graph SharePoint stub — delta query design only.

    Full implementation requires Azure AD app registration with Sites.Selected,
  OAuth client credentials or delegated flow, and drive delta pagination.
    """

    site_id: str
    drive_id: str
    tenant_id: str = ""
    client_id: str = ""
    _delta_link: str | None = field(default=None, init=False, repr=False)

    def list_files(self, *, since: datetime | None = None) -> list[RemoteFile]:
        """Not implemented — returns empty until Graph credentials are configured."""
        _ = since
        return []

    def download(self, remote_path: str, local_dir: Path) -> Path:
        raise NotImplementedError(
            "GraphSharePointConnector.download requires Sites.Selected Graph integration "
            f"(site_id={self.site_id}, drive_id={self.drive_id}, path={remote_path})"
        )

    def delta_query_design(self) -> dict[str, Any]:
        """Document intended Graph delta sync flow for Phase 8+ implementation."""
        return {
            "initial": f"/sites/{self.site_id}/drives/{self.drive_id}/root/delta",
            "paging": "follow @odata.nextLink until @odata.deltaLink is returned",
            "persist": "store deltaLink in job payload or connector state table",
            "filter": "include only *.pdf, map remote item id to document.sharepoint_url",
            "auth": "Entra ID app with Sites.Selected + admin consent",
        }