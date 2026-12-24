"""Model Context Protocol surface for KAIROS (optional ``mcp`` extra).

Only this package may import the ``mcp`` SDK, mirroring how only
``kairos.tui`` imports Textual, so the base install works without it.
"""

from kairos.mcp.server import KairosTools, create_server, run_server

__all__ = ["KairosTools", "create_server", "run_server"]
