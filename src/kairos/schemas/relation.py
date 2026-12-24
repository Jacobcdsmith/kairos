"""Result schema for ``kairos relate``."""

from __future__ import annotations

from pydantic import BaseModel


class RelationResult(BaseModel):
    id: str
    subject_id: str
    subject_kind: str
    predicate: str
    object_id: str
    object_kind: str
    evidence_span_id: str
    origin: str
    note: str | None
    created: bool
