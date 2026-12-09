"""Tests for the auth stub and role checks."""

from fastapi import HTTPException
import pytest

from app.core.auth import CurrentUser, ROLE_RANK, get_current_user
from app.core.config import Settings


def test_role_rank_ordering() -> None:
    """Admin outranks reviewer outranks viewer."""
    assert ROLE_RANK["admin"] > ROLE_RANK["reviewer"] > ROLE_RANK["viewer"]


def test_current_user_has_role() -> None:
    """Role hierarchy checks work for elevation."""
    reviewer = CurrentUser(id="1", email="a@b.com", name="A", role="reviewer")
    assert reviewer.has_role("viewer") is True
    assert reviewer.has_role("reviewer") is True
    assert reviewer.has_role("admin") is False


def test_stub_role_header_override() -> None:
    """X-Stub-Role header can lower the effective role for local RBAC tests."""
    settings = Settings(auth_stub_user_role="admin")
    user = get_current_user(settings=settings, x_stub_role="viewer")
    assert user.role == "viewer"


def test_invalid_stub_role_raises() -> None:
    """Invalid X-Stub-Role is rejected."""
    settings = Settings()
    with pytest.raises(HTTPException) as exc:
        get_current_user(settings=settings, x_stub_role="superuser")
    assert exc.value.status_code == 400
