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
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Annotated, Literal

import typer

from kairos.cli.errors import cli_command, error_console

_INSTALL_MESSAGE = (
    "The MCP server requires the optional 'mcp' extra.\n"
    '  Install it with:  pip install -e ".[mcp]"\n'
    "  Then run:         kairos mcp"
)


@cli_command
def run(
    workspace: Annotated[
        Path | None,
        typer.Option(
            "--workspace",
            help="Workspace root (or any directory inside it). "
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
    from kairos.services.context import RuntimeContext

    start = workspace or Path(os.environ.get("KAIROS_WORKSPACE") or Path.cwd())
    ctx = RuntimeContext.open(start)
    run_server(ctx, transport=transport, host=host, port=port)
