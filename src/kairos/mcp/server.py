"""``kairos mcp`` — plug any MCP-speaking LLM into a KAIROS workspace.

Tools (all return JSON-serializable dicts with full provenance ids):

- ``kairos_search``      FTS5 search over source spans, optional kind/well scope
- ``kairos_field``       bounded coherence-field report (counts + truncation)
- ``kairos_wells_list``  coherence wells with member counts
- ``kairos_well_show``   one well and its members (bounded, disclosed)
- ``kairos_relate``      assert a semantic relation; evidence span required
- ``kairos_doctor``      workspace integrity checks
- ``kairos_claim_check`` corpus-bound claim verdict + evidence
- ``kairos_audit``       batch claim audit (max 20 claims)
- ``kairos_receipt``     hash-chained-style receipt over claim evidence ids
- ``kairos_contradictions`` semantic contradiction relations
- ``kairos_timeline``    artifact ingest timeline, optional query/date scope
- ``kairos_entities``    entity lookup with mention counts
- ``kairos_neighbors``   direct relation neighbors of an entity/artifact/span/well
- ``kairos_what_changed`` artifacts/events/notes/wells changed since a timestamp

Transports: stdio (Claude Code/Desktop, Codex, any local MCP client) and
streamable HTTP (ChatGPT custom connectors and other remote clients, via
a tunnel/reverse proxy the operator controls — this server has no auth
of its own and ``kairos_relate`` writes, so never expose it raw).

Every limit is clamped server-side: an LLM asking for a million rows gets
the cap, and the response discloses truncation instead of posing as the
whole corpus.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from kairos import __version__
from kairos.services.audit import audit as audit_service
from kairos.services.audit import claim_check as claim_check_service
from kairos.services.audit import contradictions as contradictions_service
from kairos.services.audit import entities as entities_service
from kairos.services.audit import neighbors as neighbors_service
from kairos.services.audit import receipt as receipt_service
from kairos.services.audit import timeline as timeline_service
from kairos.services.audit import what_changed as what_changed_service
from kairos.services.context import RuntimeContext
from kairos.services.doctor import run_doctor
from kairos.services.field import compute_field
from kairos.services.relations import relate
from kairos.services.search import search as search_service
from kairos.services.wells import list_all_wells, show_well

Transport = Literal["stdio", "streamable-http"]

_SEARCH_LIMIT_MAX = 100
_FIELD_LIMIT_MAX = 50
_EVIDENCE_LIMIT_MAX = 200
_WELL_MEMBER_LIMIT_MAX = 500
_AUDIT_LIMIT_MAX = 50

_READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
_WRITE_IDEMPOTENT = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
)

_INSTRUCTIONS = (
    "KAIROS is a local-first provenance corpus. Search before asserting: "
    "every hit carries a span_id and provenance locator. Semantic "
    "relations (kairos_relate) require an evidence span id from search "
    "results — no evidence, no relation. Field and well responses are "
    "bounded summaries; honor their truncation disclosures and counts."
)


def _clamp(value: int, maximum: int) -> int:
    return max(1, min(value, maximum))


class KairosTools:
    """Tool implementations over one opened workspace.

    Kept separate from the FastMCP wiring so the behavior is testable
    without a protocol session, and so the same methods back both
    transports identically.
    """

    def __init__(self, ctx: RuntimeContext) -> None:
        self._ctx = ctx

    def search(
        self,
        query: str,
        kind: str | None = None,
        well: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        result = search_service(
            self._ctx, query, kind=kind, well=well, limit=_clamp(limit, _SEARCH_LIMIT_MAX)
        )
        return result.model_dump(mode="json")

    def field(
        self,
        well: str | None = None,
        limit: int = 10,
        evidence_limit: int = 100,
    ) -> dict[str, Any]:
        report = compute_field(
            self._ctx,
            well_name=well,
            limit=_clamp(limit, _FIELD_LIMIT_MAX),
            evidence_limit=_clamp(evidence_limit, _EVIDENCE_LIMIT_MAX),
        )
        return report.model_dump(mode="json")

    def wells_list(self) -> dict[str, Any]:
        wells = list_all_wells(self._ctx)
        return {"wells": [well.model_dump(mode="json") for well in wells], "count": len(wells)}

    def well_show(self, name: str, limit: int = 100) -> dict[str, Any]:
        detail = show_well(self._ctx, name)
        cap = _clamp(limit, _WELL_MEMBER_LIMIT_MAX)
        members = detail.members[:cap]
        return {
            "well": detail.well.model_dump(mode="json"),
            "members": [member.model_dump(mode="json") for member in members],
            "member_count": len(detail.members),
            "returned": len(members),
            "truncated": len(members) < len(detail.members),
        }

    def relate(
        self,
        subject_id: str,
        predicate: str,
        object_id: str,
        evidence_span_id: str,
        note: str | None = None,
    ) -> dict[str, Any]:
        result = relate(
            self._ctx,
            subject_id,
            predicate,
            object_id,
            evidence_span_id=evidence_span_id,
            note=note,
        )
        return result.model_dump(mode="json")

    def doctor(self) -> dict[str, Any]:
        report = run_doctor(self._ctx)
        return {**report.model_dump(mode="json"), "healthy": report.healthy}

    def claim_check(self, claim: str, limit: int = 10) -> dict[str, Any]:
        return claim_check_service(
            self._ctx, claim, limit=_clamp(limit, _AUDIT_LIMIT_MAX)
        ).model_dump(mode="json")

    def audit(self, claims: list[str], limit_per_claim: int = 5) -> dict[str, Any]:
        return audit_service(
            self._ctx, claims, limit_per_claim=_clamp(limit_per_claim, _AUDIT_LIMIT_MAX)
        ).model_dump(mode="json")

    def receipt(self, claim: str, limit: int = 10) -> dict[str, Any]:
        return receipt_service(self._ctx, claim, limit=_clamp(limit, _AUDIT_LIMIT_MAX)).model_dump(
            mode="json"
        )

    def contradictions(self, query: str | None = None, limit: int = 20) -> dict[str, Any]:
        return contradictions_service(
            self._ctx, query=query, limit=_clamp(limit, _AUDIT_LIMIT_MAX)
        ).model_dump(mode="json")

    def timeline(
        self,
        query: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        return timeline_service(
            self._ctx,
            query=query,
            since=since,
            until=until,
            limit=_clamp(limit, _AUDIT_LIMIT_MAX),
        ).model_dump(mode="json")

    def entities(self, query: str | None = None, limit: int = 20) -> dict[str, Any]:
        return entities_service(
            self._ctx, query=query, limit=_clamp(limit, _AUDIT_LIMIT_MAX)
        ).model_dump(mode="json")

    def neighbors(self, target: str, limit: int = 20) -> dict[str, Any]:
        return neighbors_service(
            self._ctx, target, limit=_clamp(limit, _AUDIT_LIMIT_MAX)
        ).model_dump(mode="json")

    def what_changed(self, since: str, limit: int = 20) -> dict[str, Any]:
        return what_changed_service(
            self._ctx, since=since, limit=_clamp(limit, _AUDIT_LIMIT_MAX)
        ).model_dump(mode="json")


def create_server(
    ctx: RuntimeContext,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> FastMCP:
    """Build the FastMCP server bound to one workspace context."""
    tools = KairosTools(ctx)
    server = FastMCP(
        "kairos",
        instructions=_INSTRUCTIONS,
        host=host,
        port=port,
        # Stateless + JSON responses: the friendliest shape for remote
        # clients (ChatGPT connectors, tunnels) that don't hold sessions.
        stateless_http=True,
        json_response=True,
    )
    # FastMCP has no version constructor arg; the low-level server carries it.
    server._mcp_server.version = __version__  # pyright: ignore[reportPrivateUsage]

    @server.tool(
        name="kairos_search",
        title="Search the KAIROS corpus",
        description=(
            "FTS5 full-text search over source spans. Returns ranked hits with "
            "span_id, snippet, full span text, and provenance (source path + "
            "locator). Optional kind filter and well scope. Limit max 100."
        ),
        annotations=_READ_ONLY,
    )
    def kairos_search(
        query: Annotated[str, Field(description="FTS5 query, e.g. a word or phrase.")],
        kind: Annotated[str | None, Field(description="Filter by span kind.")] = None,
        well: Annotated[str | None, Field(description="Scope to a coherence well by name.")] = None,
        limit: Annotated[int, Field(description="Maximum hits (1-100).")] = 20,
    ) -> dict[str, Any]:
        return tools.search(query, kind=kind, well=well, limit=limit)

    @server.tool(
        name="kairos_field",
        title="Coherence field report",
        description=(
            "Bounded coherence-field topography: relation/semantic counts, "
            "deepest wells and entities, contradiction ridges, boundary "
            "crossings, flat entities. Lists are capped (limit max 50, "
            "evidence ids per entity/well max 200); complete counts and a "
            "truncated list always ride alongside."
        ),
        annotations=_READ_ONLY,
    )
    def kairos_field(
        well: Annotated[
            str | None, Field(description="Scope well depth/boundary checks to a well.")
        ] = None,
        limit: Annotated[int, Field(description="Rows per section (1-50).")] = 10,
        evidence_limit: Annotated[
            int, Field(description="Evidence span ids per entity/well (1-200).")
        ] = 100,
    ) -> dict[str, Any]:
        return tools.field(well=well, limit=limit, evidence_limit=evidence_limit)

    @server.tool(
        name="kairos_wells_list",
        title="List coherence wells",
        description="List coherence wells (owner-curated working sets) with member counts.",
        annotations=_READ_ONLY,
    )
    def kairos_wells_list() -> dict[str, Any]:
        return tools.wells_list()

    @server.tool(
        name="kairos_well_show",
        title="Show a coherence well",
        description=(
            "Show one well by name and its members. Members are capped "
            "(limit max 500) with member_count/returned/truncated disclosed."
        ),
        annotations=_READ_ONLY,
    )
    def kairos_well_show(
        name: Annotated[str, Field(description="Well name.")],
        limit: Annotated[int, Field(description="Maximum members returned (1-500).")] = 100,
    ) -> dict[str, Any]:
        return tools.well_show(name, limit=limit)

    @server.tool(
        name="kairos_relate",
        title="Assert a semantic relation (evidence required)",
        description=(
            "Assert a semantic relational variable between two entities, "
            "artifacts, or spans. Predicate must be one of: corroborates, "
            "contradicts, paste_carried_from, supersedes, authored_by, "
            "migrated_to. evidence_span_id is REQUIRED and must be a real "
            "source span (from kairos_search) — no evidence, no relation. "
            "Idempotent: re-asserting the same relation returns created=false."
        ),
        annotations=_WRITE_IDEMPOTENT,
    )
    def kairos_relate(
        subject_id: Annotated[str, Field(description="Subject entity, artifact, or span id.")],
        predicate: Annotated[
            Literal[
                "corroborates",
                "contradicts",
                "paste_carried_from",
                "supersedes",
                "authored_by",
                "migrated_to",
            ],
            Field(description="Semantic predicate."),
        ],
        object_id: Annotated[str, Field(description="Object entity, artifact, or span id.")],
        evidence_span_id: Annotated[
            str, Field(description="Evidence span id. Required: no evidence, no relation.")
        ],
        note: Annotated[str | None, Field(description="Optional assertion note.")] = None,
    ) -> dict[str, Any]:
        return tools.relate(subject_id, predicate, object_id, evidence_span_id, note=note)

    @server.tool(
        name="kairos_doctor",
        title="Workspace integrity checks",
        description="Run kairos doctor: schema, content integrity, and FTS consistency checks.",
        annotations=_READ_ONLY,
    )
    def kairos_doctor() -> dict[str, Any]:
        return tools.doctor()

    @server.tool(
        name="kairos_claim_check",
        title="Check a claim against the corpus",
        description="Corpus-bound claim check with evidence and coverage. Limit max 50.",
        annotations=_READ_ONLY,
    )
    def kairos_claim_check(
        claim: Annotated[str, Field(description="Claim to check.")],
        limit: Annotated[int, Field(description="Maximum evidence rows (1-50).")] = 10,
    ) -> dict[str, Any]:
        return tools.claim_check(claim, limit=limit)

    @server.tool(
        name="kairos_audit",
        title="Audit claims against evidence",
        description="Batch audit up to 20 claims with evidence ids and counts.",
        annotations=_READ_ONLY,
    )
    def kairos_audit(
        claims: Annotated[list[str], Field(description="Claims to audit (max 20).")],
        limit_per_claim: Annotated[int, Field(description="Evidence rows per claim (1-50).")] = 5,
    ) -> dict[str, Any]:
        return tools.audit(claims, limit_per_claim=limit_per_claim)

    @server.tool(
        name="kairos_receipt",
        title="Export a claim receipt",
        description="Deterministic SHA-256 receipt over claim evidence ids.",
        annotations=_READ_ONLY,
    )
    def kairos_receipt(
        claim: Annotated[str, Field(description="Claim to receipt.")],
        limit: Annotated[int, Field(description="Maximum evidence rows (1-50).")] = 10,
    ) -> dict[str, Any]:
        return tools.receipt(claim, limit=limit)

    @server.tool(
        name="kairos_contradictions",
        title="List contradiction relations",
        description="Semantic contradicts relations with evidence; bounded.",
        annotations=_READ_ONLY,
    )
    def kairos_contradictions(
        query: Annotated[
            str | None, Field(description="Optional subject/object label filter.")
        ] = None,
        limit: Annotated[int, Field(description="Maximum rows (1-50).")] = 20,
    ) -> dict[str, Any]:
        return tools.contradictions(query=query, limit=limit)

    @server.tool(
        name="kairos_timeline",
        title="Corpus timeline",
        description="Artifact ingest timeline; optional query and date bounds.",
        annotations=_READ_ONLY,
    )
    def kairos_timeline(
        query: Annotated[str | None, Field(description="Optional topic query.")] = None,
        since: Annotated[str | None, Field(description="ISO timestamp lower bound.")] = None,
        until: Annotated[str | None, Field(description="ISO timestamp upper bound.")] = None,
        limit: Annotated[int, Field(description="Maximum rows (1-50).")] = 20,
    ) -> dict[str, Any]:
        return tools.timeline(query=query, since=since, until=until, limit=limit)

    @server.tool(
        name="kairos_entities",
        title="List/search entities",
        description="Entities by name substring with mention counts; bounded.",
        annotations=_READ_ONLY,
    )
    def kairos_entities(
        query: Annotated[str | None, Field(description="Optional name substring.")] = None,
        limit: Annotated[int, Field(description="Maximum rows (1-50).")] = 20,
    ) -> dict[str, Any]:
        return tools.entities(query=query, limit=limit)

    @server.tool(
        name="kairos_neighbors",
        title="Relation neighbors",
        description="Direct relation neighbors for a name or id, with evidence.",
        annotations=_READ_ONLY,
    )
    def kairos_neighbors(
        target: Annotated[str, Field(description="Exact entity name or target id.")],
        limit: Annotated[int, Field(description="Maximum edges (1-50).")] = 20,
    ) -> dict[str, Any]:
        return tools.neighbors(target, limit=limit)

    @server.tool(
        name="kairos_what_changed",
        title="What changed since",
        description="Changes since an ISO timestamp, with counts; bounded.",
        annotations=_READ_ONLY,
    )
    def kairos_what_changed(
        since: Annotated[str, Field(description="ISO timestamp, e.g. 2026-12-21T00:00:00Z.")],
        limit: Annotated[int, Field(description="Maximum items (1-50).")] = 20,
    ) -> dict[str, Any]:
        return tools.what_changed(since, limit=limit)

    return server


def run_server(
    ctx: RuntimeContext,
    *,
    transport: Transport = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
) -> None:
    """Serve until the client disconnects (stdio) or the process is stopped."""
    create_server(ctx, host=host, port=port).run(transport=transport)
