"""Health and readiness endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import __version__
from app.core.auth import CurrentUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.schemas.auth import UserOut
from app.schemas.health import HealthResponse, ReadyResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Liveness check — process is running."""
    return HealthResponse(status="ok", version=__version__, env=settings.app_env)


@router.get("/ready", response_model=ReadyResponse)
def ready(
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> ReadyResponse:
    """Readiness check — database is reachable and pgvector is available."""
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
        db.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
    except Exception as exc:  # noqa: BLE001
        db_status = f"error: {exc}"

    overall = "ok" if db_status == "ok" else "degraded"
    return ReadyResponse(status=overall, database=db_status, version=__version__)


@router.get("/me", response_model=UserOut)
def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> UserOut:
    """Return the stub current user (prepares for future Entra ID SSO)."""
    return UserOut(id=user.id, email=user.email, name=user.name, role=user.role)
