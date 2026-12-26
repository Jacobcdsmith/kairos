# KAIROS MCP server — plug in any LLM

`kairos mcp` serves one KAIROS workspace over the
[Model Context Protocol](https://modelcontextprotocol.io), so any
MCP-speaking client — Claude, ChatGPT, Codex, Gemini, a local model
behind an MCP host — can search the corpus, read the coherence field,
inspect wells, assert evidence-backed relations, and run doctor checks.
No embeddings, no cloud copy of the corpus: the server runs where the
workspace lives and answers from the same services as the CLI.

## Install

The MCP SDK ships by default in the `kairos-provenance` distribution
(official MCP Registry name: `io.github.JacobCDSmith/kairos`):

```bash
uvx kairos-provenance mcp --workspace /path/to/workspace   # one command
# or
pip install kairos-provenance
kairos mcp --workspace /path/to/workspace
```

An explicitly named workspace (`--workspace` or `$KAIROS_WORKSPACE`) is
created automatically on first run if it has no `.kairos/` yet, so
pointing a client at a new folder just works. `--workspace` accepts the
workspace root or any directory inside it; a path inside an existing
workspace serves that workspace rather than nesting a new one.
Without it, `$KAIROS_WORKSPACE` is used, then the current directory
(walking up to find `.kairos/`).

## Tools

| Tool | What it does | Writes? |
|------|--------------|---------|
| `kairos_search` | FTS5 search over source spans; ranked hits with `span_id`, snippet, span text, provenance path + locator. Optional `kind` / `well` scope, `limit` ≤ 100 | no |
| `kairos_field` | Bounded coherence-field report: counts, deepest wells/entities, contradiction ridges, boundary crossings, flat entities. `limit` ≤ 50, `evidence_limit` ≤ 200, complete counts + `truncated` disclosure | no |
| `kairos_wells_list` | Coherence wells with member counts | no |
| `kairos_well_show` | One well + members, capped (`limit` ≤ 500) with `member_count` / `returned` / `truncated` | no |
| `kairos_relate` | Assert a semantic relation (`corroborates`, `contradicts`, `paste_carried_from`, `supersedes`, `authored_by`, `migrated_to`). **`evidence_span_id` is required** — no evidence, no relation. Idempotent | yes |
| `kairos_doctor` | Workspace integrity checks + `healthy` | no |
| `kairos_claim_check` | Corpus-bound claim verdict, evidence spans, term coverage, tied contradictions/corroborations; `limit` ≤ 50 | no |
| `kairos_audit` | Batch audit up to 20 claims with verdicts, coverage, evidence ids, relation counts | no |
| `kairos_receipt` | Deterministic SHA-256 receipt over canonical claim/verdict/evidence and relation ids | no |
| `kairos_contradictions` | Semantic `contradicts` relations with labels/evidence; optional label query; bounded | no |
| `kairos_timeline` | Artifact ingest timeline; optional topic query and ISO `since`/`until`; bounded | no |
| `kairos_entities` | Entity name search/list with mention counts; bounded | no |
| `kairos_neighbors` | Direct incoming/outgoing relations for exact entity name or entity/artifact/span/well id | no |
| `kairos_what_changed` | Artifacts/events/notes/wells/members since ISO timestamp; complete counts + bounded items | no |

Limits are clamped server-side. A client asking for a million rows gets
the cap and a truncation disclosure, never a multi-gigabyte payload.

The intended loop for an LLM: `kairos_search` for evidence spans →
cite `span_id` + locator → `kairos_relate` only with a real evidence
span → `kairos_field` to see what the assertions did to the topography.

Claim/audit verdicts are corpus-bound retrieval statements, not truth
claims about the world: `supported_in_corpus`, `weak_in_corpus`, or
`no_evidence_in_corpus`, with exact term coverage and evidence ids.
`kairos_receipt` hashes the canonical payload so the same claim over the
same evidence produces the same receipt id.

## Transports

### stdio (local clients)

Default. The client spawns the server as a subprocess:

```bash
kairos mcp --workspace /path/to/workspace
```

**Claude Code**

```bash
claude mcp add kairos -- kairos mcp --workspace /path/to/workspace
```

**Claude Desktop** (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "kairos": {
      "command": "kairos",
      "args": ["mcp", "--workspace", "/path/to/workspace"]
    }
  }
}
```

**Codex** (`~/.codex/config.toml`)

```toml
[mcp_servers.kairos]
command = "kairos"
args = ["mcp", "--workspace", "/path/to/workspace"]
```

If `kairos` is not on the client's PATH (common with venvs), use the
venv's executable as `command`, e.g.
`"/path/to/kairos/.venv/bin/kairos"` (Windows:
`"C:\\path\\to\\kairos\\.venv\\Scripts\\kairos.exe"`).

### Streamable HTTP (remote clients)

```bash
kairos mcp --workspace /path/to/workspace \
  --transport streamable-http --host 127.0.0.1 --port 8000
# serves http://127.0.0.1:8000/mcp  (stateless, JSON responses)
```

**ChatGPT** custom connectors and other remote clients need a public
HTTPS URL. Put the loopback server behind a tunnel or reverse proxy
**you** control, then register `https://<your-host>/mcp` as the
connector URL.

> **Security:** this server has no authentication of its own, and
> `kairos_relate` writes to the workspace. The default bind is loopback
> for that reason. Never expose the port raw to a network you don't
> trust; if you tunnel it, put auth (proxy, tunnel access control) in
> front, and treat anyone who can reach `/mcp` as able to assert
> relations in the corpus.

## Notes

- One server process serves one workspace. Run one per workspace, on
  different ports for HTTP.
- Search/field/wells/doctor and all audit/graph tools are read-only and annotated as such;
  `kairos_relate` is annotated idempotent-write so clients can gate it
  behind approval if they support that.
- The server instructions tell the model to search before asserting and
  to honor truncation disclosures; provenance ids are always full,
  never shortened.
