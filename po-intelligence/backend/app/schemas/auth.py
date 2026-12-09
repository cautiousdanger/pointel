"""Auth-related response schemas."""

from pydantic import BaseModel, EmailStr


class UserOut(BaseModel):
    """Public representation of the current (stub) user."""

    id: str
    email: EmailStr
    name: str
    role: str
