"""Authentication stub with a fake current user.

Structure this module so Microsoft Entra ID (Azure AD) OIDC can replace
the stub without rewriting route handlers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Header, HTTPException, status

from app.core.config import Settings, get_settings

Role = Literal["admin", "reviewer", "viewer"]

ROLE_RANK: dict[Role, int] = {
    "viewer": 1,
    "reviewer": 2,
    "admin": 3,
}


@dataclass(frozen=True, slots=True)
class CurrentUser:
    """Authenticated user principal (stub or future OIDC claims)."""

    id: str
    email: str
    name: str
    role: Role

    def has_role(self, minimum: Role) -> bool:
        """Return True if this user meets or exceeds the required role."""
        return ROLE_RANK[self.role] >= ROLE_RANK[minimum]


def get_current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    x_stub_role: Annotated[str | None, Header(alias="X-Stub-Role")] = None,
) -> CurrentUser:
    """Return the stub current user.

    Optional header ``X-Stub-Role`` overrides the configured role for local
    testing of RBAC. Valid values: admin, reviewer, viewer.
    """
    role: Role = settings.auth_stub_user_role
    if x_stub_role is not None:
        normalized = x_stub_role.strip().lower()
        if normalized not in ROLE_RANK:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid X-Stub-Role: {x_stub_role}",
            )
        role = normalized  # type: ignore[assignment]

    return CurrentUser(
        id=settings.auth_stub_user_id,
        email=settings.auth_stub_user_email,
        name=settings.auth_stub_user_name,
        role=role,
    )


def require_role(minimum: Role):
    """FastAPI dependency factory enforcing a minimum role."""

    def _checker(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if not user.has_role(minimum):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role '{minimum}' or higher",
            )
        return user

    return _checker
