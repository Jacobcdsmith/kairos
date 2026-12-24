"""``kairos field`` — deterministic coherence-field computation.

The field is derived from relation variables only: typed relations,
mentions, and coherence-well membership. No embeddings, no similarity.
Every computed number returns its evidence span ids and formula terms.

Published formula (v1):

- Per-relation tension is the predicate weight below. ``corroborates``
  pulls endpoints together (+1.0); ``paste_carried_from`` is discounted
  corroboration (+0.25, copied text counts less than independent
  restatement); ``contradicts`` is a ridge (-1.0); ``supersedes`` is
  directional (+0.5 to the subject, -0.5 to the object); ``authored_by``
  and ``migrated_to`` carry no depth weight (0.0) and exist as boundary
  crossings. Structural (parser-derived) relations weigh +0.1.
- Entity depth = sum of incident relation contributions (symmetric
  predicates count for both endpoints) + 0.05 per mention grounding the
  entity to a span.
- Well depth (evidence mass) = sum of signed tensions of relations whose
  evidence span lies inside the well + 0.05 per mention whose span lies
  inside the well. A span is inside a well if it is a member or belongs
  to a member artifact.
- Boundary crossings: a relation crosses an artifact boundary when its
  endpoints resolve to disjoint artifact sets (entities resolve through
  their mentions; artifacts and spans resolve directly). It crosses a
  well boundary when exactly one endpoint's spans lie inside some well
  (or the scoped well). Speaker boundaries are unavailable: the schema
  records no speaker, and the report says so instead of guessing.
- Flat entities have no mentions and no incident relations: no evidence
  recorded, depth exactly 0.
"""

from __future__ import annotations

from collections import defaultdict
from heapq import nsmallest

from kairos.domain.enums import SEMANTIC_PREDICATES, RelationPredicate
from kairos.domain.errors import WellNotFoundError
from kairos.infrastructure.database.engine import session_scope
from kairos.infrastructure.database.orm import RelationRow
from kairos.infrastructure.database.repositories import (
    get_well_by_name,
    list_all_entities,
    list_all_mentions,
    list_all_relations,
    list_all_spans,
    list_all_well_members,
    list_wells,
)
from kairos.schemas.field import (
    EntityDepth,
    FieldReport,
    FormulaTerm,
    RelationTension,
    WellDepth,
)
from kairos.services.context import RuntimeContext

#: Published predicate weights. Changing these changes the field; the
#: report echoes them so any number can be re-derived by hand.
PREDICATE_WEIGHTS: dict[str, float] = {
    RelationPredicate.CORROBORATES.value: 1.0,
    RelationPredicate.PASTE_CARRIED_FROM.value: 0.25,
    RelationPredicate.CONTRADICTS.value: -1.0,
    RelationPredicate.SUPERSEDES.value: 0.5,
    RelationPredicate.AUTHORED_BY.value: 0.0,
    RelationPredicate.MIGRATED_TO.value: 0.0,
}
STRUCTURAL_WEIGHT = 0.1
MENTION_WEIGHT = 0.05
_SEMANTIC_VALUES = {p.value for p in SEMANTIC_PREDICATES}
_SYMMETRIC = {
    RelationPredicate.CORROBORATES.value,
    RelationPredicate.PASTE_CARRIED_FROM.value,
    RelationPredicate.CONTRADICTS.value,
}


def relation_tension(predicate: str) -> float:
    """Signed tension of one relation instance under the published formula."""
    return PREDICATE_WEIGHTS.get(predicate, STRUCTURAL_WEIGHT)


def _terms(counts: dict[str, int], weights: dict[str, float]) -> list[FormulaTerm]:
    return [
        FormulaTerm(
            term=term,
            count=count,
            weight=weights[term],
            contribution=round(count * weights[term], 6),
        )
        for term, count in sorted(counts.items())
        if count
    ]


def compute_field(
    ctx: RuntimeContext,
    *,
    well_name: str | None = None,
    limit: int = 10,
    evidence_limit: int = 100,
) -> FieldReport:
    """Compute the field as a bounded summary.

    ``limit`` caps every list in the report (tensions, ridges, crossings,
    flat ids, deepest entities/wells) and ``evidence_limit`` caps the
    evidence span ids carried per entity/well. Full counts always ride
    alongside, and ``truncated`` names every section that was cut, so a
    summary never poses as the whole field. This is load-bearing at
    scale: serializing every tension of a million-relation workspace
    produced a multi-gigabyte JSON document.
    """
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if evidence_limit < 1:
        raise ValueError("evidence_limit must be at least 1")
    with session_scope(ctx.session_factory) as session:
        entities = list_all_entities(session)
        mentions = list_all_mentions(session)
        relations = list_all_relations(session)
        spans = list_all_spans(session)
        wells = list_wells(session)
        all_members = list_all_well_members(session)

        scoped_well_id: str | None = None
        if well_name is not None:
            well_row = get_well_by_name(session, well_name)
            if well_row is None:
                raise WellNotFoundError(f"No coherence well named: {well_name}")
            scoped_well_id = well_row.id

    span_artifact: dict[str, str] = {s.id: s.artifact_id for s in spans}
    artifact_spans: dict[str, set[str]] = defaultdict(set)
    for span in spans:
        artifact_spans[span.artifact_id].add(span.id)

    entity_mention_spans: dict[str, set[str]] = defaultdict(set)
    for mention in mentions:
        entity_mention_spans[mention.entity_id].add(mention.source_span_id)

    def endpoint_spans(target_id: str, target_kind: str) -> set[str]:
        if target_kind == "entity":
            return set(entity_mention_spans.get(target_id, set()))
        if target_kind == "span":
            return {target_id}
        if target_kind == "artifact":
            return set(artifact_spans.get(target_id, set()))
        return set()

    def endpoint_artifacts(target_id: str, target_kind: str) -> set[str]:
        if target_kind == "artifact":
            return {target_id}
        return {
            span_artifact[s] for s in endpoint_spans(target_id, target_kind) if s in span_artifact
        }

    # Well membership expanded to span sets.
    members_by_well: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for member in all_members:
        members_by_well[member.well_id].append((member.target_id, member.target_kind))

    def well_span_set(well_id: str) -> set[str]:
        result: set[str] = set()
        for target_id, target_kind in members_by_well.get(well_id, []):
            result |= endpoint_spans(target_id, target_kind)
        return result

    well_spans: dict[str, set[str]] = {w.id: well_span_set(w.id) for w in wells}
    boundary_well_ids = [scoped_well_id] if scoped_well_id else [w.id for w in wells]

    def crossings(row: RelationRow) -> list[str]:
        found: list[str] = []
        subject_artifacts = endpoint_artifacts(row.subject_id, row.subject_kind)
        object_artifacts = endpoint_artifacts(row.object_id, row.object_kind)
        if (
            subject_artifacts
            and object_artifacts
            and subject_artifacts.isdisjoint(object_artifacts)
        ):
            found.append("artifact")
        subject_spans = endpoint_spans(row.subject_id, row.subject_kind)
        object_spans = endpoint_spans(row.object_id, row.object_kind)
        for well_id in boundary_well_ids:
            inside = well_spans.get(well_id, set())
            if bool(subject_spans & inside) != bool(object_spans & inside):
                found.append("well")
                break
        return found

    # Rank tensions by magnitude so semantic relations surface ahead of
    # structural mass, but only materialize the rows the bounded report
    # will actually carry (top ``limit`` overall / ridges / crossings).
    ranked: list[tuple[float, str, str, RelationRow, list[str]]] = []
    for row in relations:
        ranked.append(
            (-abs(relation_tension(row.predicate)), row.predicate, row.id, row, crossings(row))
        )
    ranked.sort(key=lambda item: (item[0], item[1], item[2]))
    ridge_rows = [
        item for item in ranked if item[3].predicate == RelationPredicate.CONTRADICTS.value
    ]
    crossing_rows = [item for item in ranked if item[4]]
    selected_ids = {item[2] for item in ranked[:limit] + ridge_rows[:limit] + crossing_rows[:limit]}

    def materialize(item: tuple[float, str, str, RelationRow, list[str]]) -> RelationTension:
        row = item[3]
        return RelationTension(
            relation_id=row.id,
            subject_id=row.subject_id,
            subject_kind=row.subject_kind,
            predicate=row.predicate,
            object_id=row.object_id,
            object_kind=row.object_kind,
            origin=row.origin,
            tension=relation_tension(row.predicate),
            evidence_span_ids=[row.evidence_span_id] if row.evidence_span_id else [],
            boundary_crossings=item[4],
        )

    materialized = {item[2]: materialize(item) for item in ranked if item[2] in selected_ids}
    tensions = [materialized[item[2]] for item in ranked[:limit]]
    ridges = [materialized[item[2]] for item in ridge_rows[:limit]]
    crossing_list = [materialized[item[2]] for item in crossing_rows[:limit]]

    # Entity depth.
    depth_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    depth_evidence: dict[str, set[str]] = defaultdict(set)
    incident: dict[str, int] = defaultdict(int)
    for row in relations:
        weight = relation_tension(row.predicate)
        term = row.predicate if row.predicate in _SEMANTIC_VALUES else "structural"
        endpoints: list[tuple[str, str, float]] = [(row.subject_id, row.subject_kind, weight)]
        if row.predicate in _SYMMETRIC or row.predicate not in _SEMANTIC_VALUES:
            endpoints.append((row.object_id, row.object_kind, weight))
        elif row.predicate == RelationPredicate.SUPERSEDES.value:
            endpoints.append((row.object_id, row.object_kind, -weight))
        for target_id, target_kind, contribution in endpoints:
            if target_kind != "entity":
                continue
            incident[target_id] += 1
            if contribution:
                # Sign is carried by the term weight; supersedes-object is
                # recorded under its own term so the formula stays legible.
                key = term
                if term == RelationPredicate.SUPERSEDES.value and contribution < 0:
                    key = "superseded_by"
                depth_counts[target_id][key] += 1
            if row.evidence_span_id:
                depth_evidence[target_id].add(row.evidence_span_id)
    for mention in mentions:
        depth_counts[mention.entity_id]["mention"] += 1
        depth_evidence[mention.entity_id].add(mention.source_span_id)

    entity_weights: dict[str, float] = {
        **PREDICATE_WEIGHTS,
        "structural": STRUCTURAL_WEIGHT,
        "mention": MENTION_WEIGHT,
        "superseded_by": -PREDICATE_WEIGHTS[RelationPredicate.SUPERSEDES.value],
    }
    entity_depths: list[EntityDepth] = []
    flat_ids: list[str] = []
    for entity in entities:
        counts = depth_counts.get(entity.id, {})
        terms = _terms(counts, entity_weights)
        depth = round(sum(t.contribution for t in terms), 6)
        if not entity_mention_spans.get(entity.id) and not incident.get(entity.id):
            flat_ids.append(entity.id)
        entity_depths.append(
            EntityDepth(
                entity_id=entity.id,
                canonical_name=entity.canonical_name,
                entity_type=entity.entity_type,
                depth=depth,
                terms=terms,
                evidence_span_ids=nsmallest(evidence_limit, depth_evidence.get(entity.id, set())),
                evidence_span_count=len(depth_evidence.get(entity.id, set())),
            )
        )
    entity_depths.sort(key=lambda e: (-e.depth, e.canonical_name, e.entity_id))

    # Well depth (evidence mass inside the well).
    well_depths: list[WellDepth] = []
    for well in wells:
        inside = well_spans[well.id]
        counts: dict[str, int] = defaultdict(int)
        evidence: set[str] = set()
        for row in relations:
            if row.evidence_span_id and row.evidence_span_id in inside:
                term = row.predicate if row.predicate in _SEMANTIC_VALUES else "structural"
                counts[term] += 1
                evidence.add(row.evidence_span_id)
        for mention in mentions:
            if mention.source_span_id in inside:
                counts["mention"] += 1
                evidence.add(mention.source_span_id)
        terms = _terms(counts, entity_weights)
        well_depths.append(
            WellDepth(
                well_id=well.id,
                name=well.name,
                member_count=len(members_by_well.get(well.id, [])),
                depth=round(sum(t.contribution for t in terms), 6),
                terms=terms,
                evidence_span_ids=nsmallest(evidence_limit, evidence),
                evidence_span_count=len(evidence),
            )
        )
    well_depths.sort(key=lambda w: (-w.depth, w.name))
    if scoped_well_id is not None:
        well_depths = [w for w in well_depths if w.well_id == scoped_well_id]

    formula: dict[str, float] = {
        **PREDICATE_WEIGHTS,
        "structural": STRUCTURAL_WEIGHT,
        "mention": MENTION_WEIGHT,
    }
    shown_entities = entity_depths[:limit]
    shown_wells = well_depths[:limit]
    truncated: list[str] = []
    if len(ranked) > len(tensions):
        truncated.append("tensions")
    if len(entity_depths) > len(shown_entities):
        truncated.append("deepest_entities")
    if len(well_depths) > len(shown_wells):
        truncated.append("deepest_wells")
    if len(ridge_rows) > len(ridges):
        truncated.append("contradiction_ridges")
    if len(crossing_rows) > len(crossing_list):
        truncated.append("boundary_crossings")
    if len(flat_ids) > limit:
        truncated.append("flat_entity_ids")
    if any(
        item.evidence_span_count > len(item.evidence_span_ids)
        for item in [*shown_entities, *shown_wells]
    ):
        truncated.append("evidence_span_ids")
    return FieldReport(
        well_scope=well_name,
        formula=formula,
        relation_count=len(relations),
        semantic_relation_count=sum(1 for r in relations if r.predicate in _SEMANTIC_VALUES),
        tensions=tensions,
        tension_count=len(ranked),
        deepest_entities=shown_entities,
        deepest_wells=shown_wells,
        contradiction_ridges=ridges,
        contradiction_ridge_count=len(ridge_rows),
        boundary_crossings=crossing_list,
        boundary_crossing_count=len(crossing_rows),
        flat_entity_count=len(flat_ids),
        flat_entity_ids=nsmallest(limit, flat_ids),
        limit=limit,
        evidence_limit=evidence_limit,
        truncated=truncated,
        unavailable=["speaker boundary: schema records no speaker"],
    )
