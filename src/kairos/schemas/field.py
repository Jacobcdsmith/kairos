"""Result schemas for ``kairos field``.

Every computed number carries the evidence span ids and formula terms that
produced it. A number that cannot show its evidence does not ship.
"""

from __future__ import annotations

from pydantic import BaseModel


class FormulaTerm(BaseModel):
    term: str
    count: int
    weight: float
    contribution: float


class RelationTension(BaseModel):
    relation_id: str
    subject_id: str
    subject_kind: str
    predicate: str
    object_id: str
    object_kind: str
    origin: str
    tension: float
    evidence_span_ids: list[str]
    boundary_crossings: list[str]


class EntityDepth(BaseModel):
    entity_id: str
    canonical_name: str
    entity_type: str
    depth: float
    terms: list[FormulaTerm]
    evidence_span_ids: list[str]
    evidence_span_count: int


class WellDepth(BaseModel):
    well_id: str
    name: str
    member_count: int
    depth: float
    terms: list[FormulaTerm]
    evidence_span_ids: list[str]
    evidence_span_count: int


class FieldReport(BaseModel):
    well_scope: str | None
    formula: dict[str, float]
    relation_count: int
    semantic_relation_count: int
    tensions: list[RelationTension]
    tension_count: int
    deepest_entities: list[EntityDepth]
    deepest_wells: list[WellDepth]
    contradiction_ridges: list[RelationTension]
    contradiction_ridge_count: int
    boundary_crossings: list[RelationTension]
    boundary_crossing_count: int
    flat_entity_count: int
    flat_entity_ids: list[str]
    limit: int
    evidence_limit: int
    truncated: list[str]
    unavailable: list[str]
