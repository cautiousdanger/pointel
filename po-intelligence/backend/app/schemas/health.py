"""Health and readiness response schemas."""

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Liveness probe payload."""

    status: str = Field(description="always 'ok' when the process is up")
    version: str
    env: str


class ReadyResponse(BaseModel):
    """Readiness probe payload including dependency checks."""

    status: str
    database: str
    version: str
