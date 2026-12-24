"""Evidence-first audit queries for MCP clients.

No model inference lives here. Claim checks retrieve source spans and
semantic relations, disclose coverage, and label the result as a statement
about this corpus only. Every list is bounded by the caller/MCP layer and
reports truncation when a cap may have hidden rows.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from kairos.infrastructure.database.engine import session_scope
from kairos.infrastructure.database.orm import (
    ArtifactRow,
    CoherenceWellRow,
    EntityRow,
    EventRow,
    MentionRow,
    NoteRow,
    RelationRow,
    SourceSpanRow,
    WellMemberRow,
)
from kairos.schemas.audit import (
    AuditClaimSummary,
    AuditResult,
    ClaimCheckResult,
    ContradictionsResult,
    EntitiesResult,
    EntitySummary,
    EvidenceItem,
    NeighborEdge,
    NeighborsResult,
    ReceiptResult,
    RelationEvidence,
    TimelineItem,
    TimelineResult,
    WhatChangedResult,
)
from kairos.services.context import RuntimeContext
from kairos.services.search import search as search_service

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "has",
    "have",
    "in",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "will",
    "with",
}
_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def _terms(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for raw in _TOKEN_RE.findall(text.lower()):
        term = raw.strip("-_")
        if len(term) >= 3 and term not in _STOPWORDS:
            seen.setdefault(term, None)
    return list(seen)[:24]


def _label(session: Session, target_id: str, target_kind: str) -> str:
    if target_kind == "entity":
        row = session.get(EntityRow, target_id)
        return row.canonical_name if row else target_id
    if target_kind == "artifact":
        row = session.get(ArtifactRow, target_id)
        return Path(row.original_path).name if row else target_id
    if target_kind == "source_span":
        row = session.get(SourceSpanRow, target_id)
        return (row.text_content[:80] or target_id) if row else target_id
    if target_kind == "coherence_well":
        row = session.get(CoherenceWellRow, target_id)
        return row.name if row else target_id
    return target_id


def _evidence_item(
    ctx: RuntimeContext, session: Session, span_id: str, terms: list[str] | None = None
) -> EvidenceItem | None:
    span = session.get(SourceSpanRow, span_id)
    if span is None:
        return None
    artifact = session.get(ArtifactRow, span.artifact_id)
    if artifact is None:
        return None
    wanted = terms or []
    lower = span.text_content.lower()
    matched = [term for term in wanted if term in lower]
    return EvidenceItem(
        span_id=span.id,
        artifact_id=artifact.id,
        source_path=ctx.workspace.relative_path(Path(artifact.original_path)),
        locator=span.locator_json,
        text=span.text_content[:1000],
        matched_terms=matched,
        coverage=(len(matched) / len(wanted)) if wanted else 0.0,
    )


def _relation_evidence(ctx: RuntimeContext, session: Session, row: RelationRow) -> RelationEvidence:
    return RelationEvidence(
        relation_id=row.id,
        subject_id=row.subject_id,
        subject_label=_label(session, row.subject_id, row.subject_kind),
        subject_kind=row.subject_kind,
        predicate=row.predicate,
        object_id=row.object_id,
        object_label=_label(session, row.object_id, row.object_kind),
        object_kind=row.object_kind,
        origin=row.origin,
        confidence=row.confidence,
        evidence_span_id=row.evidence_span_id,
        evidence=(
            _evidence_item(ctx, session, row.evidence_span_id) if row.evidence_span_id else None
        ),
    )


def _semantic_relations(
    ctx: RuntimeContext,
    *,
    predicates: tuple[str, ...],
    query: str | None,
    evidence_span_ids: set[str] | None,
    limit: int,
) -> tuple[list[RelationEvidence], bool]:
    with session_scope(ctx.session_factory) as session:
        stmt = select(RelationRow).where(RelationRow.predicate.in_(predicates))
        if evidence_span_ids:
            stmt = stmt.where(RelationRow.evidence_span_id.in_(evidence_span_ids))
        rows = list(session.execute(stmt.limit(limit + 1)).scalars().all())
        if query:
            needle = query.lower()
            rows = [
                row
                for row in rows
                if needle
                in (
                    _label(session, row.subject_id, row.subject_kind)
                    + " "
                    + _label(session, row.object_id, row.object_kind)
                ).lower()
            ]
        truncated = len(rows) > limit
        return (
            [_relation_evidence(ctx, session, row) for row in rows[:limit]],
            truncated,
        )


def claim_check(ctx: RuntimeContext, claim: str, *, limit: int = 10) -> ClaimCheckResult:
    terms = _terms(claim)
    evidence: list[EvidenceItem] = []
    if terms:
        # OR retrieval, then rank locally by exact term coverage. This avoids
        # FTS syntax surprises from natural-language claims.
        query = " OR ".join(f'"{term}"' for term in terms)
        hits = search_service(ctx, query, limit=min(max(limit * 3, limit), 100)).hits
        with session_scope(ctx.session_factory) as session:
            for hit in hits:
                item = _evidence_item(ctx, session, hit.span_id, terms)
                if item is not None and item.matched_terms:
                    evidence.append(item)
        evidence.sort(key=lambda item: (-item.coverage, item.source_path, item.span_id))
    truncated = len(evidence) > limit
    evidence = evidence[:limit]
    best = evidence[0].coverage if evidence else 0.0
    span_ids = {item.span_id for item in evidence}
    contradictions, _ = _semantic_relations(
        ctx, predicates=("contradicts",), query=None, evidence_span_ids=span_ids, limit=limit
    )
    corroborations, _ = _semantic_relations(
        ctx, predicates=("corroborates",), query=None, evidence_span_ids=span_ids, limit=limit
    )
    if best >= 0.6:
        verdict = "supported_in_corpus"
    elif evidence:
        verdict = "weak_in_corpus"
    else:
        verdict = "no_evidence_in_corpus"
    return ClaimCheckResult(
        claim=claim,
        verdict=verdict,  # type: ignore[arg-type]
        basis=(
            "Corpus retrieval only: verdict reflects exact term coverage in "
            "retrieved source spans, not truth in the world."
        ),
        terms=terms,
        best_coverage=best,
        evidence=evidence,
        contradictions=contradictions,
        corroborations=corroborations,
        returned=len(evidence),
        truncated=truncated,
    )


def audit(ctx: RuntimeContext, claims: list[str], *, limit_per_claim: int = 5) -> AuditResult:
    if not claims:
        raise ValueError("audit requires at least one claim")
    if len(claims) > 20:
        raise ValueError("audit accepts at most 20 claims")
    summaries: list[AuditClaimSummary] = []
    for claim in claims:
        checked = claim_check(ctx, claim, limit=limit_per_claim)
        summaries.append(
            AuditClaimSummary(
                claim=claim,
                verdict=checked.verdict,
                best_coverage=checked.best_coverage,
                evidence_span_ids=[item.span_id for item in checked.evidence],
                contradiction_count=len(checked.contradictions),
                corroboration_count=len(checked.corroborations),
            )
        )
    return AuditResult(
        claims=summaries,
        supported=sum(s.verdict == "supported_in_corpus" for s in summaries),
        weak=sum(s.verdict == "weak_in_corpus" for s in summaries),
        no_evidence=sum(s.verdict == "no_evidence_in_corpus" for s in summaries),
        contradiction_count=sum(s.contradiction_count for s in summaries),
    )


def receipt(ctx: RuntimeContext, claim: str, *, limit: int = 10) -> ReceiptResult:
    checked = claim_check(ctx, claim, limit=limit)
    payload: dict[str, object] = {
        "claim": claim,
        "verdict": checked.verdict,
        "best_coverage": checked.best_coverage,
        "evidence_span_ids": [item.span_id for item in checked.evidence],
        "contradiction_relation_ids": [r.relation_id for r in checked.contradictions],
        "corroboration_relation_ids": [r.relation_id for r in checked.corroborations],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(canonical).hexdigest()
    return ReceiptResult(
        receipt_id=f"kairos-receipt:{digest[:24]}",
        sha256=digest,
        generated_at=datetime.now(UTC),
        claim=claim,
        verdict=checked.verdict,
        evidence_span_ids=payload["evidence_span_ids"],  # type: ignore[arg-type]
        contradiction_relation_ids=payload["contradiction_relation_ids"],  # type: ignore[arg-type]
        corroboration_relation_ids=payload["corroboration_relation_ids"],  # type: ignore[arg-type]
        canonical_payload=payload,
    )


def contradictions(
    ctx: RuntimeContext, *, query: str | None = None, limit: int = 20
) -> ContradictionsResult:
    # With a query, scan a bounded candidate window then label-filter. The
    # truncation flag discloses that this is not a whole-corpus proof.
    candidate_limit = limit if not query else min(limit * 10, 500)
    rows, truncated = _semantic_relations(
        ctx,
        predicates=("contradicts",),
        query=query,
        evidence_span_ids=None,
        limit=candidate_limit,
    )
    return ContradictionsResult(
        query=query,
        contradictions=rows[:limit],
        returned=min(len(rows), limit),
        truncated=truncated or len(rows) > limit,
    )


def entities(ctx: RuntimeContext, *, query: str | None = None, limit: int = 20) -> EntitiesResult:
    with session_scope(ctx.session_factory) as session:
        stmt = select(EntityRow).order_by(EntityRow.canonical_name)
        if query:
            stmt = stmt.where(EntityRow.canonical_name.ilike(f"%{query}%"))
        rows = list(session.execute(stmt.limit(limit + 1)).scalars().all())
        truncated = len(rows) > limit
        summaries: list[EntitySummary] = []
        for row in rows[:limit]:
            count = session.execute(
                select(func.count()).select_from(MentionRow).where(MentionRow.entity_id == row.id)
            ).scalar_one()
            summaries.append(
                EntitySummary(
                    entity_id=row.id,
                    canonical_name=row.canonical_name,
                    entity_type=row.entity_type,
                    origin=row.origin,
                    mention_count=int(count),
                )
            )
        return EntitiesResult(
            query=query, entities=summaries, returned=len(summaries), truncated=truncated
        )


def neighbors(ctx: RuntimeContext, target: str, *, limit: int = 20) -> NeighborsResult:
    with session_scope(ctx.session_factory) as session:
        target_id = target
        target_kind = "unknown"
        # Resolve exact entity name, then ids across known tables.
        entity = (
            session.execute(
                select(EntityRow).where(func.lower(EntityRow.canonical_name) == target.lower())
            )
            .scalars()
            .first()
        )
        if entity is not None:
            target_id, target_kind = entity.id, "entity"
        else:
            for kind, model in (
                ("entity", EntityRow),
                ("artifact", ArtifactRow),
                ("source_span", SourceSpanRow),
                ("coherence_well", CoherenceWellRow),
            ):
                if session.get(model, target) is not None:
                    target_kind = kind
                    break
        if target_kind == "unknown":
            raise ValueError(f"No entity, artifact, span, or well matches: {target}")
        rows = list(
            session.execute(
                select(RelationRow)
                .where(or_(RelationRow.subject_id == target_id, RelationRow.object_id == target_id))
                .limit(limit + 1)
            )
            .scalars()
            .all()
        )
        truncated = len(rows) > limit
        edges = [
            NeighborEdge(
                direction="outgoing" if row.subject_id == target_id else "incoming",
                relation=_relation_evidence(ctx, session, row),
            )
            for row in rows[:limit]
        ]
        return NeighborsResult(
            target_id=target_id,
            target_label=_label(session, target_id, target_kind),
            target_kind=target_kind,
            neighbors=edges,
            returned=len(edges),
            truncated=truncated,
        )


def _parse_since(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def timeline(
    ctx: RuntimeContext,
    *,
    query: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 20,
) -> TimelineResult:
    since_dt = _parse_since(since) if since else None
    until_dt = _parse_since(until) if until else None
    items: list[TimelineItem] = []
    truncated = False
    with session_scope(ctx.session_factory) as session:
        artifact_ids: set[str] | None = None
        if query:
            terms = _terms(query)
            if terms:
                hits = search_service(
                    ctx, " OR ".join(f'"{term}"' for term in terms), limit=100
                ).hits
                artifact_ids = {hit.provenance.artifact_id for hit in hits}
                truncated = len(hits) >= 100
            else:
                artifact_ids = set()
        stmt = select(ArtifactRow).order_by(ArtifactRow.ingested_at.desc())
        if artifact_ids is not None:
            stmt = stmt.where(ArtifactRow.id.in_(artifact_ids))
        if since_dt:
            stmt = stmt.where(ArtifactRow.ingested_at >= since_dt)
        if until_dt:
            stmt = stmt.where(ArtifactRow.ingested_at <= until_dt)
        rows = list(session.execute(stmt.limit(limit + 1)).scalars().all())
        truncated = truncated or len(rows) > limit
        items = [
            TimelineItem(
                occurred_at=row.ingested_at,
                kind="artifact_ingested",
                id=row.id,
                label=Path(row.original_path).name,
                detail=row.kind,
            )
            for row in rows[:limit]
        ]
    return TimelineResult(query=query, items=items, returned=len(items), truncated=truncated)


def what_changed(ctx: RuntimeContext, *, since: str, limit: int = 20) -> WhatChangedResult:
    since_dt = _parse_since(since)
    items: list[TimelineItem] = []
    counts: dict[str, int] = {}
    with session_scope(ctx.session_factory) as session:
        counts["artifact_ingested"] = int(
            session.execute(
                select(func.count())
                .select_from(ArtifactRow)
                .where(ArtifactRow.ingested_at >= since_dt)
            ).scalar_one()
        )
        for row in session.execute(
            select(ArtifactRow)
            .where(ArtifactRow.ingested_at >= since_dt)
            .order_by(ArtifactRow.ingested_at.desc())
            .limit(limit)
        ).scalars():
            items.append(
                TimelineItem(
                    occurred_at=row.ingested_at,
                    kind="artifact_ingested",
                    id=row.id,
                    label=Path(row.original_path).name,
                )
            )
        counts["event"] = int(
            session.execute(
                select(func.count()).select_from(EventRow).where(EventRow.occurred_at >= since_dt)
            ).scalar_one()
        )
        for row in session.execute(
            select(EventRow)
            .where(EventRow.occurred_at >= since_dt)
            .order_by(EventRow.occurred_at.desc())
            .limit(limit)
        ).scalars():
            items.append(
                TimelineItem(
                    occurred_at=row.occurred_at, kind="event", id=row.id, label=row.event_type
                )
            )
        counts["note_created"] = int(
            session.execute(
                select(func.count()).select_from(NoteRow).where(NoteRow.created_at >= since_dt)
            ).scalar_one()
        )
        for row in session.execute(
            select(NoteRow)
            .where(NoteRow.created_at >= since_dt)
            .order_by(NoteRow.created_at.desc())
            .limit(limit)
        ).scalars():
            items.append(
                TimelineItem(
                    occurred_at=row.created_at,
                    kind="note_created",
                    id=row.id,
                    label=row.target_id,
                )
            )
        counts["well_created"] = int(
            session.execute(
                select(func.count())
                .select_from(CoherenceWellRow)
                .where(CoherenceWellRow.created_at >= since_dt)
            ).scalar_one()
        )
        for row in session.execute(
            select(CoherenceWellRow)
            .where(CoherenceWellRow.created_at >= since_dt)
            .order_by(CoherenceWellRow.created_at.desc())
            .limit(limit)
        ).scalars():
            items.append(
                TimelineItem(
                    occurred_at=row.created_at, kind="well_created", id=row.id, label=row.name
                )
            )
        counts["well_member_added"] = int(
            session.execute(
                select(func.count())
                .select_from(WellMemberRow)
                .where(WellMemberRow.added_at >= since_dt)
            ).scalar_one()
        )
        for row in session.execute(
            select(WellMemberRow)
            .where(WellMemberRow.added_at >= since_dt)
            .order_by(WellMemberRow.added_at.desc())
            .limit(limit)
        ).scalars():
            items.append(
                TimelineItem(
                    occurred_at=row.added_at,
                    kind="well_member_added",
                    id=row.id,
                    label=row.target_id,
                )
            )
    items.sort(key=lambda item: item.occurred_at, reverse=True)
    total = sum(counts.values())
    return WhatChangedResult(
        since=since_dt,
        items=items[:limit],
        counts=counts,
        returned=min(len(items), limit),
        truncated=total > limit,
    )
