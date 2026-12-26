"""``kairos mcp`` — serve the workspace to any MCP-speaking LLM (optional).

The ``mcp`` SDK is an optional dependency (``pip install -e ".[mcp]"``).
This module must never import it — or anything under ``kairos.mcp`` — at
module scope, since ``kairos.cli.main`` imports this module unconditionally
to wire up every command. Same guard pattern as ``cli/commands/tui.py``.

Stdio is the default transport (Claude Code/Desktop, Codex, local MCP
clients). ``--transport streamable-http`` serves ``/mcp`` for remote
clients such as ChatGPT custom connectors, normally behind a tunnel or
reverse proxy the operator controls: the server has no auth of its own
and ``kairos_relate`` writes, so the default bind is loopback only.

An explicitly named workspace (``--workspace`` or ``$KAIROS_WORKSPACE``)
is created on first run if it has no ``.kairos/`` yet, so the advertised
one-command registry install works against a fresh folder. The implicit
current-directory default never auto-creates: running bare ``kairos mcp``
outside a workspace still errors instead of littering ``.kairos/`` into
whatever directory the shell happens to be in.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

import typer

from kairos.cli.errors import cli_command, error_console

if TYPE_CHECKING:
    from kairos.services.context import RuntimeContext

_INSTALL_MESSAGE = (
    "The MCP server requires the optional 'mcp' extra.\n"
    '  Install it with:  pip install -e ".[mcp]"\n'
    "  Then run:         kairos mcp"
)


def open_context(start: Path, *, explicit: bool) -> RuntimeContext:
    """Open the workspace at ``start``, auto-creating it when explicitly named.

    ``explicit`` means the operator named the path (``--workspace`` or
    ``$KAIROS_WORKSPACE``) rather than falling back to the current
    directory. A path inside an existing workspace resolves to that
    workspace (no nested ``.kairos/`` is created); only a path with no
    workspace at or above it is initialized, at ``start`` itself.
    """
    from kairos.domain.errors import WorkspaceNotFoundError
    from kairos.services.context import RuntimeContext

    try:
        return RuntimeContext.open(start)
    except WorkspaceNotFoundError:
        if not explicit:
            raise
    ctx = RuntimeContext.create(start)
    # Stderr only: stdout is the MCP protocol channel on stdio transport.
    error_console.print(f"Created new Kairos workspace at {ctx.workspace.root}", markup=False)
    return ctx


@cli_command
def run(
    workspace: Annotated[
        Path | None,
        typer.Option(
            "--workspace",
            help="Workspace root (or any directory inside it); created "
            "automatically on first run if it has no .kairos/ yet. "
            "Defaults to $KAIROS_WORKSPACE, then the current directory.",
        ),
    ] = None,
    transport: Annotated[
        Literal["stdio", "streamable-http"],
        typer.Option("--transport", help="MCP transport to serve."),
    ] = "stdio",
    host: Annotated[
        str,
        typer.Option("--host", help="Bind host for streamable-http. Loopback by default."),
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option("--port", help="Bind port for streamable-http."),
    ] = 8000,
) -> None:
    if importlib.util.find_spec("mcp") is None:
        error_console.print(_INSTALL_MESSAGE, markup=False)
        raise typer.Exit(code=1)

    from kairos.mcp.server import run_server

    env_workspace = os.environ.get("KAIROS_WORKSPACE")
    explicit = workspace is not None or bool(env_workspace)
    start = workspace or Path(env_workspace or Path.cwd())
    ctx = open_context(start, explicit=explicit)
    run_server(ctx, transport=transport, host=host, port=port)
