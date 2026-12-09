"""Shared pagination and response helpers."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageMeta(BaseModel):
    """Pagination metadata."""

    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=200)
    total: int = Field(ge=0)


class Paginated(BaseModel, Generic[T]):
    """Generic paginated envelope."""

    items: list[T]
    total: int
    page: int
    page_size: int
