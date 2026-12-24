"""``kairos relate`` — assert a semantic relational variable with evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from kairos.cli.errors import cli_command, console
from kairos.services.context import RuntimeContext
from kairos.services.relations import relate


@cli_command
def run(
    subject_id: Annotated[str, typer.Argument(help="Subject entity, artifact, or span id.")],
    predicate: Annotated[
        str,
        typer.Argument(
            help="corroborates | contradicts | paste_carried_from | supersedes | "
            "authored_by | migrated_to"
        ),
    ],
    object_id: Annotated[str, typer.Argument(help="Object entity, artifact, or span id.")],
    evidence: Annotated[
        str,
        typer.Option("--evidence", help="Evidence span id. Required: no evidence, no relation."),
    ],
    note: Annotated[str | None, typer.Option("--note", help="Optional assertion note.")] = None,
) -> None:
    ctx = RuntimeContext.open(Path.cwd())
    result = relate(ctx, subject_id, predicate, object_id, evidence_span_id=evidence, note=note)
    verb = "Asserted" if result.created else "Already recorded"
    console.print(
        f"[green]{verb}[/green] {result.subject_kind} {result.subject_id} "
        f"{result.predicate} {result.object_kind} {result.object_id} "
        f"(relation {result.id}, evidence span {result.evidence_span_id})"
    )
