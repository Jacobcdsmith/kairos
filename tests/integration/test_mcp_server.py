"""``kairos mcp`` — any MCP-speaking LLM plugs into the workspace.

Skipped whole when the optional ``mcp`` extra is absent, mirroring the
TUI tests: the base install must work without the SDK.
"""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from typing import cast

import pytest
from typer.testing import CliRunner

pytest.importorskip("mcp")

from kairos.mcp.server import KairosTools, create_server  # noqa: E402
from kairos.services.context import RuntimeContext  # noqa: E402
from tests.integration.conftest import run_in  # noqa: E402


def _seed(runner: CliRunner, workspace: Path, tmp_path: Path) -> dict[str, str]:
    doc_a = tmp_path / "a.md"
    doc_a.write_text("# Alpha\n\nAlpha claim stands on its own evidence.\n", encoding="utf-8")
    doc_b = tmp_path / "b.md"
    doc_b.write_text("# Beta\n\nBeta restates the alpha claim independently.\n", encoding="utf-8")
    for doc in (doc_a, doc_b):
        result = run_in(runner, workspace, ["ingest", str(doc)])
        assert result.exit_code == 0, result.output
    conn = sqlite3.connect(workspace / ".kairos" / "kairos.db")
    try:
        entities = {
            cast(str, name): cast(str, entity_id)
            for entity_id, name in conn.execute("SELECT id, canonical_name FROM entities")
        }
        evidence = cast(
            str,
            conn.execute(
                "SELECT s.id FROM source_spans s JOIN artifacts a ON a.id = s.artifact_id "
                "WHERE a.original_path LIKE '%a.md' AND s.span_kind = 'paragraph'"
            ).fetchone()[0],
        )
        artifact_a = cast(
            str,
            conn.execute("SELECT id FROM artifacts WHERE original_path LIKE '%a.md'").fetchone()[0],
        )
    finally:
        conn.close()
    run_in(runner, workspace, ["well", "create", "alpha-well", "--purpose", "alpha evidence"])
    run_in(runner, workspace, ["well", "add", "alpha-well", artifact_a])
    return {**entities, "evidence": evidence}


def test_tools_search_field_wells_doctor(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    _seed(runner, workspace, tmp_path)
    tools = KairosTools(RuntimeContext.open(workspace))

    hits = tools.search("Alpha claim", limit=1000)  # clamped, not an error
    assert hits["hits"]
    assert hits["hits"][0]["span_id"]
    assert any(h["provenance"]["source_path"].endswith("a.md") for h in hits["hits"])

    field = tools.field(limit=1000, evidence_limit=1000)
    assert field["limit"] == 50
    assert field["evidence_limit"] == 200
    assert "truncated" in field

    wells = tools.wells_list()
    assert wells["count"] == 1
    assert wells["wells"][0]["name"] == "alpha-well"

    shown = tools.well_show("alpha-well", limit=0)  # clamped up to 1
    assert shown["member_count"] == 1
    assert shown["returned"] == 1
    assert shown["truncated"] is False

    assert tools.doctor()["healthy"] is True


def test_tools_relate_requires_evidence_and_is_idempotent(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    ids = _seed(runner, workspace, tmp_path)
    tools = KairosTools(RuntimeContext.open(workspace))

    with pytest.raises(Exception, match="evidence"):
        tools.relate(ids["Beta"], "corroborates", ids["Alpha"], "")
    with pytest.raises(Exception, match="evidence|span"):
        tools.relate(ids["Beta"], "corroborates", ids["Alpha"], "nope")
    with pytest.raises(Exception, match="not owner-assertable"):
        tools.relate(ids["Beta"], "imports", ids["Alpha"], ids["evidence"])

    first = tools.relate(ids["Beta"], "corroborates", ids["Alpha"], ids["evidence"])
    assert first["created"] is True
    second = tools.relate(ids["Beta"], "corroborates", ids["Alpha"], ids["evidence"])
    assert second["created"] is False
    assert second["id"] == first["id"]


def test_mcp_protocol_tools_list_and_call(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    ids = _seed(runner, workspace, tmp_path)
    server = create_server(RuntimeContext.open(workspace))

    async def exercise() -> None:
        from mcp.shared.memory import create_connected_server_and_client_session

        async with create_connected_server_and_client_session(
            server._mcp_server  # pyright: ignore[reportPrivateUsage]
        ) as session:
            names = [tool.name for tool in (await session.list_tools()).tools]
            assert names == [
                "kairos_search",
                "kairos_field",
                "kairos_wells_list",
                "kairos_well_show",
                "kairos_relate",
                "kairos_doctor",
                "kairos_claim_check",
                "kairos_audit",
                "kairos_receipt",
                "kairos_contradictions",
                "kairos_timeline",
                "kairos_entities",
                "kairos_neighbors",
                "kairos_what_changed",
            ]
            result = await session.call_tool("kairos_search", {"query": "Alpha claim"})
            assert not result.isError
            assert result.structuredContent is not None
            assert result.structuredContent["hits"]

            # Evidence is required by the tool schema itself.
            missing = await session.call_tool(
                "kairos_relate",
                {
                    "subject_id": ids["Beta"],
                    "predicate": "corroborates",
                    "object_id": ids["Alpha"],
                },
            )
            assert missing.isError

            asserted = await session.call_tool(
                "kairos_relate",
                {
                    "subject_id": ids["Beta"],
                    "predicate": "corroborates",
                    "object_id": ids["Alpha"],
                    "evidence_span_id": ids["evidence"],
                },
            )
            assert not asserted.isError
            assert asserted.structuredContent is not None
            assert asserted.structuredContent["created"] is True

    asyncio.run(exercise())


def test_money_tools_claim_audit_receipt_and_graph(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    ids = _seed(runner, workspace, tmp_path)
    tools = KairosTools(RuntimeContext.open(workspace))
    tools.relate(ids["Beta"], "contradicts", ids["Alpha"], ids["evidence"])
    tools.relate(ids["Beta"], "corroborates", ids["Alpha"], ids["evidence"])

    checked = tools.claim_check("Alpha claim stands on evidence", limit=1000)
    assert checked["verdict"] == "supported_in_corpus"
    assert checked["best_coverage"] >= 0.6
    assert checked["evidence"][0]["span_id"]
    assert checked["contradictions"]
    assert checked["corroborations"]

    missing = tools.claim_check("zebra quantum banana")
    assert missing["verdict"] == "no_evidence_in_corpus"

    audited = tools.audit(["Alpha claim stands on evidence", "zebra quantum banana"])
    assert audited["supported"] == 1
    assert audited["no_evidence"] == 1
    assert audited["contradiction_count"] >= 1
    with pytest.raises(ValueError, match="at most 20"):
        tools.audit(["x"] * 21)

    first = tools.receipt("Alpha claim stands on evidence")
    second = tools.receipt("Alpha claim stands on evidence")
    assert first["sha256"] == second["sha256"]
    assert first["receipt_id"].startswith("kairos-receipt:")
    assert first["evidence_span_ids"]

    contradictions = tools.contradictions(query="Alpha", limit=1000)
    assert contradictions["returned"] >= 1
    assert contradictions["contradictions"][0]["predicate"] == "contradicts"
    assert contradictions["contradictions"][0]["evidence"]["span_id"] == ids["evidence"]

    entities = tools.entities(query="Alp", limit=1000)
    assert any(entity["canonical_name"] == "Alpha" for entity in entities["entities"])

    neighbors = tools.neighbors("Alpha", limit=1000)
    assert neighbors["target_kind"] == "entity"
    assert {edge["relation"]["predicate"] for edge in neighbors["neighbors"]} >= {
        "contradicts",
        "corroborates",
    }
    with pytest.raises(ValueError, match="No entity"):
        tools.neighbors("missing-target")

    timeline = tools.timeline(query="Alpha claim", limit=1000)
    assert timeline["items"]
    assert timeline["items"][0]["kind"] == "artifact_ingested"

    changed = tools.what_changed("2000-01-01T00:00:00Z", limit=1000)
    assert changed["counts"]["artifact_ingested"] >= 2
    assert changed["counts"]["event"] >= 1
    assert changed["items"]


def test_mcp_explicit_workspace_auto_creates_on_first_run(tmp_path: Path) -> None:
    """The advertised one-command install must work against a fresh folder."""
    from kairos.cli.commands.mcp import open_context

    fresh = tmp_path / "brand-new"  # does not exist yet
    ctx = open_context(fresh, explicit=True)
    assert ctx.workspace.root == fresh.resolve()
    assert (fresh / ".kairos" / "kairos.db").is_file()
    # Second open reuses it instead of failing on the existing .kairos/.
    assert open_context(fresh, explicit=True).workspace.root == fresh.resolve()


def test_mcp_implicit_workspace_never_auto_creates(tmp_path: Path) -> None:
    """Bare `kairos mcp` outside a workspace errors; no .kairos/ litter."""
    from kairos.cli.commands.mcp import open_context
    from kairos.domain.errors import WorkspaceNotFoundError

    with pytest.raises(WorkspaceNotFoundError):
        open_context(tmp_path, explicit=False)
    assert not (tmp_path / ".kairos").exists()


def test_mcp_explicit_path_inside_workspace_serves_parent(workspace: Path) -> None:
    """A named subdirectory resolves upward; no nested .kairos/ is created."""
    from kairos.cli.commands.mcp import open_context

    nested = workspace / "sub" / "dir"
    nested.mkdir(parents=True)
    ctx = open_context(nested, explicit=True)
    assert ctx.workspace.root == workspace.resolve()
    assert not (nested / ".kairos").exists()
