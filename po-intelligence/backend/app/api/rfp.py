"""RFP capability matching and Excel export."""

from __future__ import annotations

import io
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, require_role
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.schemas.rfp import (
    EvidencePo,
    RequirementResult,
    RfpMatchRequest,
    RfpMatchResponse,
)
from app.services.constants import RFP_DISCLAIMER
from app.services.rfp_matcher import match_rfp_text

router = APIRouter(prefix="/rfp", tags=["rfp"])


def _to_response(raw: dict[str, Any], currency_note: str) -> RfpMatchResponse:
    requirements: list[RequirementResult] = []
    for item in raw.get("requirements") or raw.get("results") or []:
        if isinstance(item, dict):
            evidence = [
                EvidencePo(
                    po_id=str(e.get("po_id") or e.get("id") or ""),
                    po_number=e.get("po_number"),
                    customer_name=e.get("customer_name"),
                    reason=e.get("reason"),
                )
                for e in (item.get("evidence_pos") or item.get("evidence") or [])
                if e
            ]
            requirements.append(
                RequirementResult(
                    requirement=item.get("requirement") or item.get("requirement_text") or item.get("text") or "",
                    result=item.get("result") or item.get("tier") or "No evidence",
                    evidence_pos=evidence,
                    reason=item.get("reason") or "",
                )
            )
    return RfpMatchResponse(
        requirements=requirements,
        disclaimer=raw.get("disclaimer") or RFP_DISCLAIMER,
        currency_note=currency_note,
    )


@router.post("/match", response_model=RfpMatchResponse)
def match(
    body: RfpMatchRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> RfpMatchResponse:
    """Extract RFP requirements and match against historical POs."""
    raw = _normalize_match(match_rfp_text(db, body.text))
    return _to_response(raw, settings.currency_conversion_note)


def _normalize_match(raw: dict[str, Any]) -> dict[str, Any]:
    """Flatten match_rfp_text output into requirement rows for the UI."""
    reqs = raw.get("requirements") or []
    matches = {m.get("requirement_id"): m for m in (raw.get("matches") or []) if isinstance(m, dict)}
    rows: list[dict[str, Any]] = []
    for req in reqs:
        rid = str(req.get("id") or "")
        text = str(req.get("text") or "")
        hit = matches.get(rid)
        if not hit:
            rows.append(
                {
                    "requirement": text,
                    "result": "No evidence",
                    "evidence_pos": [],
                    "reason": "No matching historical PO line found.",
                }
            )
            continue
        rows.append(
            {
                "requirement": text,
                "result": hit.get("tier") or "Related",
                "evidence_pos": [
                    {
                        "po_id": hit.get("po_id"),
                        "po_number": hit.get("po_number"),
                        "customer_name": hit.get("customer_name"),
                        "reason": hit.get("line_description"),
                    }
                ],
                "reason": (
                    f"Similarity {hit.get('similarity')} on line: "
                    f"{hit.get('line_description') or 'n/a'}"
                ),
            }
        )
    return {
        "requirements": rows,
        "disclaimer": raw.get("disclaimer") or RFP_DISCLAIMER,
    }


@router.post("/export")
def export_excel(
    body: RfpMatchRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> StreamingResponse:
    """Run match and return an Excel workbook."""
    raw = _normalize_match(match_rfp_text(db, body.text))
    if not isinstance(raw, dict):
        raw = {"requirements": []}
    response = _to_response(raw, settings.currency_conversion_note)

    wb = Workbook()
    ws = wb.active
    ws.title = "RFP_Match"
    ws.append(["Requirement", "Result", "Evidence POs", "Reason", "Disclaimer"])
    for row in response.requirements:
        evidence = "; ".join(
            e.po_number or e.po_id for e in row.evidence_pos
        )
        ws.append([row.requirement, row.result, evidence, row.reason, response.disclaimer])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="rfp_match.xlsx"'},
    )
