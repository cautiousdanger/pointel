"""RFP matching schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class RfpMatchRequest(BaseModel):
    """Raw RFP text pasted by the user."""

    text: str = Field(min_length=1, max_length=200_000)


class EvidencePo(BaseModel):
    """PO cited as evidence for a requirement."""

    po_id: str
    po_number: str | None = None
    customer_name: str | None = None
    reason: str | None = None


class RequirementResult(BaseModel):
    """One RFP requirement with match outcome."""

    requirement: str
    result: str  # Exact | Partial | Not met | No evidence | Related
    evidence_pos: list[EvidencePo] = Field(default_factory=list)
    reason: str


class RfpMatchResponse(BaseModel):
    """Requirement-by-requirement RFP assessment."""

    requirements: list[RequirementResult]
    disclaimer: str
    currency_note: str
