# KAIROS CLI Reference

All commands return a non-zero exit code on failure, with a message on
stderr prefixed `Error:`. Table/panel output uses [Rich](https://github.com/Textualize/rich);
IDs are always shown in full (never truncated), since every result must
expose its exact provenance.

## Exit codes

| Code | Meaning | Examples |
|---|---|---|
| `0` | Success | |
| `1` | Expected user/input/domain failure | Unknown artifact/well/note-target id, a bad locator string, an unrecognized file kind, a malformed FTS5 query, a duplicate well name, an unknown Kconfig symbol |
| `2` | Workspace/configuration/integrity failure | No `.kairos/` found, `init` on a directory that already has one, any failing `kairos doctor` check (broken schema, tampered content, a drifted search index) |
| `3` | Unexpected internal error (a real bug, not user input) | Prints a short message and suppresses the traceback by default |

Set `KAIROS_DEBUG=1` in the environment to get the full Python traceback for
a code-3 failure instead of the short message — useful when filing a bug
report, not needed for normal use.

---

## `kairos init <workspace>`

Create a new workspace: `.kairos/` control directory, SQLite database
migrated to the current schema, empty `events.jsonl`.

```
$ kairos init ./my-workspace
Initialized KAIROS workspace at /path/to/my-workspace
  database: /path/to/my-workspace/.kairos/kairos.db
  events:   /path/to/my-workspace/.kairos/events.jsonl
```

Options: `--name TEXT` (human-readable workspace name; defaults to the
directory name). Fails if `.kairos/` already exists there.

---

## `kairos ingest <path> [--recursive]`

Ingest one file, or (with `--recursive`) every file in a directory tree.
The parser is chosen by extension, falling back to content sniffing. Bytes
are hashed and stored once; re-ingesting identical content is a no-op that
reports `already ingested`.

```
$ kairos ingest sample.md
                                   Ingested
┌──────────────────┬──────────────────────┬──────────┬────────┬───────┬──────┐
│ id               │ path                 │ kind     │ status │ spans │ note │
├──────────────────┼──────────────────────┼──────────┼────────┼───────┼──────┤
│ 22437b14d8df46dc…│ /abs/path/sample.md  │ markdown │ ok     │     6 │      │
└──────────────────┴──────────────────────┴──────────┴────────┴───────┴──────┘
```

If the parser recorded diagnostics (malformed-but-recoverable content),
they're listed below the table and `status` shows `partial` or `failed` —
never silently dropped.

---

## `kairos artifacts [--kind <kind>] [--limit N]`

List ingested artifacts, most recent first. `--kind` filters by
`text | markdown | pdf | json | kconfig | log | repository_file`.

```
$ kairos artifacts --kind markdown
```

---

## `kairos show <artifact-id> [--locator <locator>]`

Full parsed detail for one artifact: every span, each in its own panel
titled with its kind, locator, and provenance layer.

```
$ kairos show 22437b14d8df46dcb0a71e110cf40c2b
┌───────────────────────────────── Artifact ──────────────────────────────────┐
│ id: 22437b14d8df46dcb0a71e110cf40c2b                                        │
│ path: sample.md                                                            │
│ kind: markdown                                                              │
│ parser: kairos.markdown v1.0.0                                             │
│ parse_status: ok                                                           │
└──────────────────────────────────────────────────────────────────────────────┘
┌────────────────────────  lines:1-1  layer=extracted ────────────────────────┐
│ Widgets                                                                    │
└─────────────────── span_id=1106b6a9d8f94dd6b83bf593e36c7e8d ────────────────┘
```

`--locator lines:1-1` (or `page:3`, `json:$.a.b`, `kconfig:Main/CONFIG_X`,
`repo:src/foo.py:10-14`, `log:42:2024-01-01T00:00:00Z`) restricts output to
spans matching that exact locator.

---

## `kairos search <query> [--kind <kind>] [--well <name>] [--limit N]`

FTS5 full-text search over span text, ranked by BM25. `--kind` filters by
`span_kind` (`heading`, `paragraph`, `pdf_page`, `log_line`, ...). `--well`
scopes to a coherence well's member artifacts.

```
$ kairos search widget
                                          Search: "widget"
┌────────────┬─────────────────┬───────────────┬───────────┬────────────────────────┬───────────┬────────────────┐
│ path       │ artifact_id     │ artifact_kind │ locator   │ parser                 │ layer     │ snippet        │
├────────────┼─────────────────┼───────────────┼───────────┼────────────────────────┼───────────┼────────────────┤
│ sample.md  │ 22437b14...     │ markdown      │ lines:3-3 │ kairos.markdown v1.0.0 │ extracted │ The [widget]   │
│            │                 │               │           │                        │           │ system handles │
└────────────┴─────────────────┴───────────────┴───────────┴────────────────────────┴───────────┴────────────────┘
```

Every hit carries the full provenance envelope — `path`, `artifact_id`,
`artifact_kind`, `locator`, `parser` (name + version), and `layer` — via the
shared citation component every source-derived command uses
(`kairos.cli.citation`), never just a subset.

FTS5 query syntax applies: `()`, `-`, `"`, bare `AND`/`OR`/`NEAR` are
operators. A malformed query (e.g. unbalanced parens) exits non-zero with
an actionable message rather than a traceback.

---

## `kairos trace <term-or-id> [--depth N] [--well <name>]`

Evidence-first traversal. Seeds from (in priority order) an exact artifact
id, an exact span id, an entity name match, or FTS5 hits. Walks
`relations` and `mentions` in both directions up to `--depth` hops (default
2), printing every node reached and every edge crossed (with its
`derivation_rule` and provenance).

```
$ kairos trace Widgets --depth 2
                                             Trace nodes: "Widgets"
┌────────┬───────────────┬──────────────┬─────────────┬──────────────┬───────────────┬───────────┬────────────────────────┬───────────┐
│ kind   │ id            │ label        │ source_path │ artifact_id  │ artifact_kind │ locator   │ parser                 │ layer     │
├────────┼───────────────┼──────────────┼─────────────┼──────────────┼───────────────┼───────────┼────────────────────────┼───────────┤
│ entity │ bbdddf486...  │ Widgets      │             │              │               │           │                        │           │
│ span   │ 6d29e4451...  │ The widget…  │ sample.md   │ 22437b14...  │ markdown      │ lines:3-3 │ kairos.markdown v1.0.0 │ extracted │
└────────┴───────────────┴──────────────┴─────────────┴──────────────┴───────────────┴───────────┴────────────────────────┴───────────┘
                                  Trace edges
┌────────────────┬───────────────┬────────────────┬───────────┬───────────────┐
│ subject        │ predicate     │ object         │ layer     │ rule          │
├────────────────┼───────────────┼────────────────┼───────────┼───────────────┤
│ entity:bbdd... │ heading_cont… │ span:6d29e4... │ derived   │ markdown.hea… │
└────────────────┴───────────────┴────────────────┴───────────┴───────────────┘
```

Entity nodes have no single owning artifact (an entity can be mentioned
across many documents), so their provenance columns are blank — that's
expected, not a missing-data bug. Every span node carries the full envelope.
An edge's `layer` reflects the actual `origin` column of the relation it
came from (`derived` for every `relations`-table edge in v0.1, `extracted`
for `mentioned_in` edges from the `mentions` table) — see
[docs/relation-registry.md](relation-registry.md).

A term with no entity of its own — a bare word inside a paragraph — can
still cross into a *different* artifact within a couple of hops, by
climbing up to a heading (or module, or Kconfig menu, or log session)
entity two documents share, then back down.

---

## `kairos note add <target-id> <text>` / `kairos note list <target-id>`

Owner-authored notes on an artifact or a span — stored separately from
source and extraction (`origin = user`).

```
$ kairos note add 22437b14... "revisit after v0.2"
Added note 17c8a7e7140e49628ab2abfc6684d128 on artifact 22437b14...

$ kairos note list 22437b14...
```

---

## `kairos well create <name> --purpose <text>`

Create a coherence well: a deliberate, owner-curated working set.

```
$ kairos well create widget-work --purpose "Everything about the widget system"
Created well widget-work (80d90b80223348a889cb0f2b9003145d)
```

## `kairos well add <well-name> <artifact-or-span-id> [--note <text>]`

Add an artifact or span to a well. Idempotent: adding the same target
twice returns the existing membership rather than duplicating it.

## `kairos well remove <well-name> <member-id>`

Remove a membership by its own id (from `well show`, **not** the target's
own artifact/span id).

## `kairos well show <well-name>`

```
$ kairos well show widget-work
widget-work — Everything about the widget system (1 members)
┌────────────────────────┬─────────────┬────────────────────────┬─────────────┐
│ member_id              │ target_kind │ target_id              │ note        │
├────────────────────────┼─────────────┼────────────────────────┼─────────────┤
│ 25993c7e964342b5b345…  │ artifact    │ 1d4210ac6ec34f80a9f3…  │ primary doc │
└────────────────────────┴─────────────┴────────────────────────┴─────────────┘
```

## `kairos well list`

List every coherence well with its member count.

---

## `kairos relate <subject-id> <predicate> <object-id> --evidence <span-id> [--note text]`

Assert a semantic relational variable (`origin = user`). Predicates:
`corroborates`, `contradicts`, `paste_carried_from`, `supersedes`,
`authored_by`, `migrated_to`. Endpoints may be entity, artifact, or span
ids. The evidence span is required — no evidence, no relation — and
re-asserting the same subject/predicate/object/evidence is idempotent.

```
$ kairos relate <beta-id> corroborates <alpha-id> --evidence <span-id>
Asserted entity <beta-id> corroborates entity <alpha-id> (relation ..., evidence span ...)
```

---

## `kairos field [--well <name>] [--json] [--limit N] [--evidence-limit N]`

Coherence-field topography derived from relation variables, mentions, and
well membership — deterministic, no embeddings, no similarity. Shows
deepest wells (evidence mass), deepest entities (coherence depth),
contradiction ridges, boundary crossings, and the flat-entity count
(no evidence recorded). The report is a bounded summary: `--limit`
(default 10) caps every section and `--evidence-limit` (default 100) caps
the evidence span ids carried per entity/well, while complete counts
(`tension_count`, `contradiction_ridge_count`, `boundary_crossing_count`,
`evidence_span_count`) always ride alongside and `truncated` names every
section that was cut. `--json` emits that bounded report: every number
with its formula terms and evidence span ids. The published formula lives in
`kairos.services.field` (corroborates +1.0, paste_carried_from +0.25,
contradicts -1.0, supersedes +/-0.5 directional, authored_by/migrated_to
0.0 boundary-only, structural +0.1, mention +0.05). Speaker boundaries are
reported unavailable: the schema records no speaker.

---

## `kairos config <symbol>`

Look up one Kconfig symbol by name (from an ingested Kconfig-menu JSON
document): prompt, type, default, `depends_on`, choices, child symbols,
and exact provenance.

```
$ kairos config CONFIG_WIFI_POWER_SAVE
┌────────────────────────── CONFIG_WIFI_POWER_SAVE ───────────────────────────┐
│ prompt: WiFi power save                                                    │
│ type: bool                                                                 │
│ default: n                                                                 │
│ depends_on: CONFIG_WIFI                                                    │
│ choices: (none)                                                           │
│ children: (none)                                                         │
│ artifact_id: 1d4210ac6ec34f80a9f3...                                      │
│ artifact_kind: kconfig                                                    │
│ source: sample_menu.json                                                  │
│ locator: kconfig:Main/Networking/CONFIG_WIFI_POWER_SAVE                  │
│ parser: kairos.kconfig v1.0.0                                             │
│ layer: extracted                                                          │
└─────────────────────────────────────────────────────────────────────────────┘
```

Any field in the source JSON this parser doesn't explicitly model (e.g. a
project-specific `help` string) is still preserved — see it via
`kairos show <artifact-id> --locator kconfig:<path>` rather than `config`,
which only surfaces the six fields above plus provenance.

---

## `kairos logs <query> [--before N] [--after N] [--level <level>]`

FTS5 search over ingested log lines, with `N` lines of context before/after
each match and an optional exact `--level` filter (applied to the match
itself; context lines are shown regardless of their own level).

```
$ kairos logs connection --level ERROR
$ kairos logs widget --before 1 --after 1
```

Like `search`, every row carries the full provenance envelope (`artifact_id`,
`artifact_kind`, `locator`, `parser`, `layer`) alongside `line`/`timestamp`/
`level`/`component`/`message`.

---

## `kairos doctor`

Environment and workspace health checks: FTS5 actually compiled into this
Python's `sqlite3` (the one failure that would otherwise break every
ingest/search silently), workspace root present, schema migration applied,
content store and event log reachable, every stored blob's hash still
matches its artifact record (`content_integrity`), and the search index
still agrees with `source_spans` row-for-row (`fts_consistency`). Exits
with code `2` (see [Exit codes](#exit-codes)) if any check fails.

```
$ kairos doctor
                                     kairos doctor
┌────────────────────┬────────┬─────────────────────────────────────────────────┐
│ check              │ status │ detail                                          │
├────────────────────┼────────┼─────────────────────────────────────────────────┤
│ fts5_available     │ ok     │ FTS5 is compiled into this Python's sqlite3.    │
│ workspace_root     │ ok     │ /path/to/workspace                              │
│ schema_migration   │ ok     │ alembic_version='0001'                          │
│ content_store      │ ok     │ /path/to/workspace/.kairos/content              │
│ events_log         │ ok     │ /path/to/workspace/.kairos/events.jsonl         │
│ content_integrity  │ ok     │ 8 stored blob(s) verified against their        │
│                    │        │ recorded sha256.                               │
│ fts_consistency    │ ok     │ source_spans=37, source_spans_fts=37,          │
│                    │        │ orphaned_fts_rows=0                            │
└────────────────────┴────────┴─────────────────────────────────────────────────┘
```

---

## `kairos tui`

Launches the Terminal Lineage Interface (v0.2-alpha) — a full-screen,
keyboard-first presentation layer over the commands above. Optional:
requires `pip install -e ".[tui]"`; without it, prints an install message
and exits `1` rather than raising an import error. See
[docs/tli.md](tli.md) for the full command grammar and keybindings inside
the interface itself (a separate, fixed `:command` grammar — not related
to this page's shell-level command surface).

```
$ kairos tui
The Terminal Lineage Interface requires the optional 'tui' extra.
  Install it with:  pip install -e ".[tui]"
  Then run:         kairos tui
```

---

## `kairos mcp [--workspace <path>] [--transport stdio|streamable-http] [--host <host>] [--port <port>]`

Serves the workspace over the Model Context Protocol so any MCP-speaking
LLM (Claude, ChatGPT, Codex, …) can plug in: `kairos_search`,
`kairos_field` (bounded), `kairos_wells_list`, `kairos_well_show`,
`kairos_relate` (evidence span required), `kairos_doctor`. Optional:
requires `pip install -e ".[mcp]"`; without it, prints an install
message and exits `1`. Stdio is the default transport;
`streamable-http` serves `/mcp` on loopback by default — the server has
no auth of its own and `kairos_relate` writes, so tunnel/proxy it with
access control in front. Full guide with client configs: [docs/mcp.md](mcp.md).
