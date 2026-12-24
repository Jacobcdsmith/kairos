"""``kairos relate`` and ``kairos field``: semantic relational variables
require evidence, and the coherence field derives from them deterministically.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

from typer.testing import CliRunner

from tests.integration.conftest import run_in


def _rows(workspace: Path, sql: str) -> list[tuple[object, ...]]:
    conn = sqlite3.connect(workspace / ".kairos" / "kairos.db")
    try:
        return cast(list[tuple[object, ...]], conn.execute(sql).fetchall())
    finally:
        conn.close()


def _seed(runner: CliRunner, workspace: Path, tmp_path: Path) -> dict[str, str]:
    doc_a = tmp_path / "a.md"
    doc_a.write_text("# Alpha\n\nAlpha claim stands on its own evidence.\n", encoding="utf-8")
    doc_b = tmp_path / "b.md"
    doc_b.write_text("# Beta\n\nBeta restates the alpha claim independently.\n", encoding="utf-8")
    doc_c = tmp_path / "c.md"
    doc_c.write_text("# Gamma\n\nGamma copied the alpha claim verbatim.\n", encoding="utf-8")
    for doc in (doc_a, doc_b, doc_c):
        result = run_in(runner, workspace, ["ingest", str(doc)])
        assert result.exit_code == 0, result.output
    entities = {
        cast(str, name): cast(str, entity_id)
        for entity_id, name in _rows(workspace, "SELECT id, canonical_name FROM entities")
    }
    spans = [
        cast(str, row[0])
        for row in _rows(
            workspace,
            "SELECT s.id FROM source_spans s JOIN artifacts a ON a.id = s.artifact_id "
            "WHERE a.original_path LIKE '%a.md' AND s.span_kind = 'paragraph'",
        )
    ]
    artifacts = {
        Path(cast(str, path)).name: cast(str, artifact_id)
        for artifact_id, path in _rows(workspace, "SELECT id, original_path FROM artifacts")
    }
    return {**entities, "evidence": spans[0], **{f"artifact:{k}": v for k, v in artifacts.items()}}


def test_relate_requires_evidence_and_semantic_predicate(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    ids = _seed(runner, workspace, tmp_path)
    # Missing --evidence: Typer rejects before the service runs.
    result = run_in(runner, workspace, ["relate", ids["Alpha"], "corroborates", ids["Beta"]])
    assert result.exit_code != 0
    # Unknown evidence span.
    result = run_in(
        runner,
        workspace,
        ["relate", ids["Alpha"], "corroborates", ids["Beta"], "--evidence", "nope"],
    )
    assert result.exit_code == 1
    # Structural predicates are parser-derived only.
    result = run_in(
        runner,
        workspace,
        ["relate", ids["Alpha"], "imports", ids["Beta"], "--evidence", ids["evidence"]],
    )
    assert result.exit_code == 1
    # Unknown endpoint.
    result = run_in(
        runner,
        workspace,
        ["relate", "nope", "corroborates", ids["Beta"], "--evidence", ids["evidence"]],
    )
    assert result.exit_code == 1


def test_relate_is_idempotent_and_origin_user(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    ids = _seed(runner, workspace, tmp_path)
    args = ["relate", ids["Beta"], "corroborates", ids["Alpha"], "--evidence", ids["evidence"]]
    first = run_in(runner, workspace, args)
    assert first.exit_code == 0, first.output
    assert "Asserted" in first.output
    second = run_in(runner, workspace, args)
    assert second.exit_code == 0, second.output
    assert "Already recorded" in second.output
    rows = _rows(
        workspace,
        "SELECT origin, evidence_span_id FROM relations WHERE predicate = 'corroborates'",
    )
    assert rows == [("user", ids["evidence"])]


def test_field_math_corroboration_paste_discount_ridge_and_well(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    ids = _seed(runner, workspace, tmp_path)
    evidence = ids["evidence"]
    # Beta corroborates Alpha (+1.0); Gamma paste-carried from Alpha (+0.25);
    # Gamma contradicts Beta (-1.0 ridge).
    for subject, predicate, obj in [
        (ids["Beta"], "corroborates", ids["Alpha"]),
        (ids["Gamma"], "paste_carried_from", ids["Alpha"]),
        (ids["Gamma"], "contradicts", ids["Beta"]),
    ]:
        result = run_in(
            runner, workspace, ["relate", subject, predicate, obj, "--evidence", evidence]
        )
        assert result.exit_code == 0, result.output

    run_in(runner, workspace, ["well", "create", "alpha-well", "--purpose", "alpha evidence"])
    run_in(runner, workspace, ["well", "add", "alpha-well", ids["artifact:a.md"]])

    result = run_in(runner, workspace, ["field", "--json"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["semantic_relation_count"] == 3
    assert report["formula"]["corroborates"] == 1.0
    assert report["formula"]["paste_carried_from"] == 0.25

    depths = {e["canonical_name"]: e for e in report["deepest_entities"]}
    # Alpha: +1.0 corroboration +0.25 paste-carry + structural/mention terms.
    # Beta: +1.0 corroboration -1.0 contradiction + structural/mention terms.
    # Gamma: +0.25 paste-carry -1.0 contradiction + structural/mention terms.
    assert depths["Alpha"]["depth"] > depths["Beta"]["depth"] > depths["Gamma"]["depth"]
    alpha_terms = {t["term"]: t for t in depths["Alpha"]["terms"]}
    assert alpha_terms["corroborates"]["contribution"] == 1.0
    assert alpha_terms["paste_carried_from"]["contribution"] == 0.25
    assert evidence in depths["Alpha"]["evidence_span_ids"]

    assert len(report["contradiction_ridges"]) == 1
    ridge = report["contradiction_ridges"][0]
    assert ridge["tension"] == -1.0
    assert ridge["evidence_span_ids"] == [evidence]
    # Endpoints live in different artifacts: an artifact boundary crossing.
    assert "artifact" in ridge["boundary_crossings"]
    assert any("speaker" in note for note in report["unavailable"])

    wells = {w["name"]: w for w in report["deepest_wells"]}
    assert wells["alpha-well"]["member_count"] == 1
    # All three semantic relations are evidenced inside the well:
    # +1.0 +0.25 -1.0 = +0.25 plus structural/mention mass.
    well_terms = {t["term"]: t for t in wells["alpha-well"]["terms"]}
    assert well_terms["corroborates"]["contribution"] == 1.0
    assert well_terms["contradicts"]["contribution"] == -1.0
    assert wells["alpha-well"]["depth"] > 0.25
    assert evidence in wells["alpha-well"]["evidence_span_ids"]


def test_field_human_output_and_well_scope(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    ids = _seed(runner, workspace, tmp_path)
    run_in(
        runner,
        workspace,
        ["relate", ids["Beta"], "corroborates", ids["Alpha"], "--evidence", ids["evidence"]],
    )
    result = run_in(runner, workspace, ["field"])
    assert result.exit_code == 0, result.output
    assert "Coherence field" in result.output
    assert "Alpha" in result.output

    result = run_in(runner, workspace, ["field", "--well", "no-such-well"])
    assert result.exit_code == 1


def test_field_json_is_bounded_with_complete_counts(
    runner: CliRunner, workspace: Path, tmp_path: Path
) -> None:
    # Enough headings to create more structural relations than the limit:
    # the report must cap every list, keep complete counts, and disclose
    # truncation instead of serializing the whole field.
    doc = tmp_path / "many.md"
    doc.write_text(
        "# Root\n\n" + "\n\n".join(f"## Section {i}\n\nBody {i}." for i in range(30)),
        encoding="utf-8",
    )
    result = run_in(runner, workspace, ["ingest", str(doc)])
    assert result.exit_code == 0, result.output

    result = run_in(runner, workspace, ["field", "--json", "--limit", "2", "--evidence-limit", "1"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["tension_count"] == report["relation_count"] > 2
    assert len(report["tensions"]) == 2
    assert len(report["deepest_entities"]) <= 2
    assert len(report["contradiction_ridges"]) <= 2
    assert report["contradiction_ridge_count"] == 0
    assert len(report["boundary_crossings"]) <= 2
    assert report["boundary_crossing_count"] >= len(report["boundary_crossings"])
    assert len(report["flat_entity_ids"]) <= 2
    assert report["limit"] == 2
    assert report["evidence_limit"] == 1
    assert "tensions" in report["truncated"]
    for entity in report["deepest_entities"]:
        assert len(entity["evidence_span_ids"]) <= 1
        assert entity["evidence_span_count"] >= len(entity["evidence_span_ids"])

    # A zero limit is rejected, not silently treated as unbounded.
    result = run_in(runner, workspace, ["field", "--json", "--limit", "0"])
    assert result.exit_code != 0
