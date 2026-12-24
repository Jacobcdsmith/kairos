"""``kairos field`` — coherence-field topography summary."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from kairos.cli.errors import cli_command, console
from kairos.services.context import RuntimeContext
from kairos.services.field import compute_field


@cli_command
def run(
    well: Annotated[
        str | None, typer.Option("--well", help="Scope well depth and boundary checks to a well.")
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Emit the bounded report as JSON with evidence ids and full counts.",
        ),
    ] = False,
    limit: Annotated[int, typer.Option("--limit", min=1, help="Rows per topography section.")] = 10,
    evidence_limit: Annotated[
        int,
        typer.Option("--evidence-limit", min=1, help="Evidence span ids carried per entity/well."),
    ] = 100,
) -> None:
    ctx = RuntimeContext.open(Path.cwd())
    report = compute_field(ctx, well_name=well, limit=limit, evidence_limit=evidence_limit)
    if as_json:
        console.print(json.dumps(report.model_dump(), indent=2))
        return

    scope = f" (well: {escape(well)})" if well else ""
    console.print(
        f"[bold]Coherence field[/bold]{scope} — {report.relation_count} relations "
        f"({report.semantic_relation_count} semantic), "
        f"{report.flat_entity_count} flat entities (no evidence recorded)"
    )

    if report.deepest_wells:
        table = Table(title="Deepest wells (evidence mass)")
        table.add_column("well")
        table.add_column("members", justify="right")
        table.add_column("depth", justify="right")
        table.add_column("evidence spans", justify="right")
        for item in report.deepest_wells:
            table.add_row(
                escape(item.name),
                str(item.member_count),
                f"{item.depth:.2f}",
                str(item.evidence_span_count),
            )
        console.print(table)

    if report.deepest_entities:
        table = Table(title="Deepest entities (coherence depth)")
        table.add_column("entity")
        table.add_column("type")
        table.add_column("depth", justify="right")
        table.add_column("evidence spans", justify="right")
        for item in report.deepest_entities:
            table.add_row(
                escape(item.canonical_name),
                escape(item.entity_type),
                f"{item.depth:.2f}",
                str(item.evidence_span_count),
            )
        console.print(table)

    if report.contradiction_ridges:
        table = Table(title="Contradiction ridges")
        table.add_column("subject")
        table.add_column("object")
        table.add_column("tension", justify="right")
        table.add_column("evidence span")
        for item in report.contradiction_ridges:
            table.add_row(
                item.subject_id[:12],
                item.object_id[:12],
                f"{item.tension:.2f}",
                (item.evidence_span_ids[0][:12] if item.evidence_span_ids else "none"),
            )
        console.print(table)

    if report.boundary_crossings:
        table = Table(title="Boundary crossings")
        table.add_column("predicate")
        table.add_column("subject")
        table.add_column("object")
        table.add_column("crosses")
        for item in report.boundary_crossings:
            table.add_row(
                escape(item.predicate),
                item.subject_id[:12],
                item.object_id[:12],
                escape(", ".join(item.boundary_crossings)),
            )
        console.print(table)

    if report.truncated:
        console.print(
            "[yellow]Truncated:[/yellow] "
            + escape(", ".join(report.truncated))
            + f" (limit {report.limit}, evidence limit {report.evidence_limit}; "
            "counts in --json are complete)"
        )
    for note in report.unavailable:
        console.print(f"[yellow]Unavailable:[/yellow] {escape(note)}")
