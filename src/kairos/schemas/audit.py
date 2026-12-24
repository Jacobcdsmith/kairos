"""Result schemas for evidence/audit MCP tools.

These tools are deliberately corpus-bound: a verdict says what this
workspace can show, never whether a claim is true in the world.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class EvidenceItem(BaseModel):
    span_id: str
    artifact_id: str
    source_path: str
    locator: dict[str, object]
    text: str
    matched_terms: list[str]
    coverage: float


class RelationEvidence(BaseModel):
    relation_id: str
    subject_id: str
    subject_label: str
    subject_kind: str
    predicate: str
    object_id: str
    object_label: str
    object_kind: str
    origin: str
    confidence: float
    evidence_span_id: str | None
    evidence: EvidenceItem | None


class ClaimCheckResult(BaseModel):
    claim: str
    verdict: Literal["supported_in_corpus", "weak_in_corpus", "no_evidence_in_corpus"]
    basis: str
    terms: list[str]
    best_coverage: float
    evidence: list[EvidenceItem]
    contradictions: list[RelationEvidence]
    corroborations: list[RelationEvidence]
    returned: int
    truncated: bool


class AuditClaimSummary(BaseModel):
    claim: str
    verdict: str
    best_coverage: float
    evidence_span_ids: list[str]
    contradiction_count: int
    corroboration_count: int


class AuditResult(BaseModel):
    claims: list[AuditClaimSummary]
    supported: int
    weak: int
    no_evidence: int
    contradiction_count: int


class ReceiptResult(BaseModel):
    receipt_id: str
    sha256: str
    generated_at: datetime
    claim: str
    verdict: str
    evidence_span_ids: list[str]
    contradiction_relation_ids: list[str]
    corroboration_relation_ids: list[str]
    canonical_payload: dict[str, object]


class ContradictionsResult(BaseModel):
    query: str | None
    contradictions: list[RelationEvidence]
    returned: int
    truncated: bool


class TimelineItem(BaseModel):
    occurred_at: datetime
    kind: str
    id: str
    label: str
    detail: str | None = None


class TimelineResult(BaseModel):
    query: str | None
    items: list[TimelineItem]
    returned: int
    truncated: bool


class EntitySummary(BaseModel):
    entity_id: str
    canonical_name: str
    entity_type: str
    origin: str
    mention_count: int


class EntitiesResult(BaseModel):
    query: str | None
    entities: list[EntitySummary]
    returned: int
    truncated: bool


class NeighborEdge(BaseModel):
    direction: Literal["outgoing", "incoming"]
    relation: RelationEvidence


class NeighborsResult(BaseModel):
    target_id: str
    target_label: str
    target_kind: str
    neighbors: list[NeighborEdge]
    returned: int
    truncated: bool


class WhatChangedResult(BaseModel):
    since: datetime
    items: list[TimelineItem]
    counts: dict[str, int]
    returned: int
    truncated: bool
