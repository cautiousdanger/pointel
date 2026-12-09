"""Technology category classification: rules first, LLM if uncertain."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.technology import TechnologyCategory
from app.services.constants import DEFAULT_TECH_CATEGORY_KEYWORDS
from app.services.llm_client import OllamaClient

LLM_CATEGORY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "categories": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["name", "confidence"],
            },
        }
    },
    "required": ["categories"],
}


@dataclass(frozen=True, slots=True)
class CategoryHit:
    """A matched technology category."""

    name: str
    category_id: str | None
    confidence: float
    method: str  # rule | llm


def _keyword_map_from_db(db: Session | None) -> dict[str, list[str]]:
    if db is None:
        return DEFAULT_TECH_CATEGORY_KEYWORDS
    rows = db.scalars(select(TechnologyCategory).where(TechnologyCategory.active.is_(True))).all()
    if not rows:
        return DEFAULT_TECH_CATEGORY_KEYWORDS
    return {row.name: list(row.keywords or []) for row in rows}


def _category_ids(db: Session | None) -> dict[str, str]:
    if db is None:
        return {}
    rows = db.scalars(select(TechnologyCategory)).all()
    return {row.name: row.id for row in rows}


def classify_text(
    text: str,
    *,
    db: Session | None = None,
    llm: OllamaClient | None = None,
    use_llm_if_uncertain: bool = True,
) -> list[CategoryHit]:
    """Return zero or more category hits for descriptive text."""
    if not (text or "").strip():
        return []

    lowered = text.lower()
    keyword_map = _keyword_map_from_db(db)
    id_map = _category_ids(db)
    hits: list[CategoryHit] = []

    for name, keywords in keyword_map.items():
        if not keywords:
            continue
        matched = [kw for kw in keywords if kw and kw.lower() in lowered]
        if matched:
            confidence = min(0.95, 0.55 + 0.08 * len(matched))
            hits.append(
                CategoryHit(
                    name=name,
                    category_id=id_map.get(name),
                    confidence=confidence,
                    method="rule",
                )
            )

    if hits:
        return _dedupe_hits(hits)

    if not use_llm_if_uncertain:
        return [
            CategoryHit(
                name="Other Technologies",
                category_id=id_map.get("Other Technologies"),
                confidence=0.4,
                method="rule",
            )
        ]

    names = list(keyword_map.keys())
    llm = llm or OllamaClient()
    if not llm.is_available():
        return [
            CategoryHit(
                name="Other Technologies",
                category_id=id_map.get("Other Technologies"),
                confidence=0.35,
                method="rule",
            )
        ]
    try:
        result = llm.chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "Classify IT purchase text into one or more categories from the allowed list. "
                        "Use only category names from the list. Never invent categories."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Allowed categories: {', '.join(names)}\n\nText:\n{text[:4000]}",
                },
            ],
            LLM_CATEGORY_SCHEMA,
        )
        for item in result.get("categories") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if name not in keyword_map:
                continue
            conf = float(item.get("confidence") or 0.5)
            hits.append(CategoryHit(name=name, category_id=id_map.get(name), confidence=conf, method="llm"))
    except Exception:  # noqa: BLE001
        pass

    if not hits:
        return [
            CategoryHit(
                name="Other Technologies",
                category_id=id_map.get("Other Technologies"),
                confidence=0.35,
                method="rule",
            )
        ]
    return _dedupe_hits(hits)


def classify_line_items(
    line_items: list[dict[str, Any]],
    *,
    db: Session | None = None,
    llm: OllamaClient | None = None,
    use_llm_if_uncertain: bool = True,
) -> dict[int, list[CategoryHit]]:
    """Classify each line item by description / product_details."""
    out: dict[int, list[CategoryHit]] = {}
    for index, item in enumerate(line_items):
        blob = " ".join(
            filter(
                None,
                [str(item.get("description") or ""), str(item.get("product_details") or "")],
            )
        )
        out[index] = classify_text(
            blob, db=db, llm=llm, use_llm_if_uncertain=use_llm_if_uncertain
        )
    return out


def _dedupe_hits(hits: list[CategoryHit]) -> list[CategoryHit]:
    by_name: dict[str, CategoryHit] = {}
    for hit in hits:
        prev = by_name.get(hit.name)
        if prev is None or hit.confidence > prev.confidence:
            by_name[hit.name] = hit
    return sorted(by_name.values(), key=lambda h: h.confidence, reverse=True)


def tokenize_for_match(text: str) -> set[str]:
    """Simple token set for tests and partial matching."""
    return set(re.findall(r"[a-z0-9]+", text.lower()))