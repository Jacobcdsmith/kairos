"""``kairos relate`` — owner-asserted semantic relational variables.

A semantic relation (corroborates, contradicts, paste_carried_from,
supersedes, authored_by, migrated_to) is stored as a ``relations`` row with
``origin=user``. An evidence span is required: no evidence, no relation.
Asserting the exact same subject/predicate/object/evidence twice is
idempotent and returns the existing relation.
"""

from __future__ import annotations

from datetime import UTC, datetime

from kairos.domain.enums import SEMANTIC_PREDICATES, Origin, RelationPredicate
from kairos.domain.errors import EvidenceRequiredError, InvalidPredicateError
from kairos.domain.ids import new_id
from kairos.infrastructure.database.engine import session_scope
from kairos.infrastructure.database.orm import RelationRow
from kairos.infrastructure.database.repositories import (
    find_user_relation,
    get_span,
    insert_relation,
)
from kairos.schemas.relation import RelationResult
from kairos.services.context import RuntimeContext
from kairos.services.events import append_event
from kairos.services.target_resolution import resolve_any_kind


def _result(row: RelationRow, *, created: bool) -> RelationResult:
    note = row.metadata_json.get("note")
    return RelationResult(
        id=row.id,
        subject_id=row.subject_id,
        subject_kind=row.subject_kind,
        predicate=row.predicate,
        object_id=row.object_id,
        object_kind=row.object_kind,
        evidence_span_id=row.evidence_span_id or "",
        origin=row.origin,
        note=note if isinstance(note, str) else None,
        created=created,
    )


def relate(
    ctx: RuntimeContext,
    subject_id: str,
    predicate: str,
    object_id: str,
    *,
    evidence_span_id: str | None,
    note: str | None = None,
) -> RelationResult:
    try:
        parsed = RelationPredicate(predicate)
    except ValueError:
        parsed = None
    if parsed is None or parsed not in SEMANTIC_PREDICATES:
        allowed = ", ".join(sorted(p.value for p in SEMANTIC_PREDICATES))
        raise InvalidPredicateError(
            f"Predicate {predicate!r} is not owner-assertable. Semantic predicates: {allowed}."
        )
    if not evidence_span_id:
        raise EvidenceRequiredError(
            "A semantic relation requires an evidence span (--evidence <span-id>). "
            "No evidence, no relation."
        )

    with session_scope(ctx.session_factory) as session:
        subject_kind = resolve_any_kind(session, subject_id)
        object_kind = resolve_any_kind(session, object_id)
        if get_span(session, evidence_span_id) is None:
            raise EvidenceRequiredError(f"No source span with id: {evidence_span_id}")

        existing = find_user_relation(
            session, subject_id, parsed.value, object_id, evidence_span_id
        )
        if existing is not None:
            return _result(existing, created=False)

        metadata: dict[str, object] = {"asserted_at": datetime.now(UTC).isoformat()}
        if note is not None:
            metadata["note"] = note
        row = RelationRow(
            id=new_id(),
            subject_id=subject_id,
            subject_kind=subject_kind,
            predicate=parsed.value,
            object_id=object_id,
            object_kind=object_kind,
            evidence_span_id=evidence_span_id,
            origin=Origin.USER.value,
            derivation_rule=None,
            confidence=1.0,
            metadata_json=metadata,
        )
        insert_relation(session, row)
        append_event(
            session,
            ctx.workspace,
            "relation.assert",
            {
                "relation_id": row.id,
                "subject_id": subject_id,
                "predicate": parsed.value,
                "object_id": object_id,
                "evidence_span_id": evidence_span_id,
            },
        )
        return _result(row, created=True)
