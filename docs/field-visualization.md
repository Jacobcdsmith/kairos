# Field Visualization — Design Proposal

Status: partially implemented, 2026-12-21. Shipped in code: semantic
relational variables (`kairos relate`, evidence required, `origin=user`),
the deterministic field computation service (`kairos.services.field`,
published formula, every number carrying evidence span ids and terms), and
`kairos field [--well <name>] [--json]` topography output. Still proposal:
HTML export, graph/3D rendering, receipt export, timeline scrubbing,
well draining/janitor maintenance, and the public demo.

## Principle
Visualization is not a dashboard bolted on. In Kairos the picture IS the
proof: every visual element resolves to spans, or says "no provenance
recorded." That is the differentiator against embedding graphs and runtime
audit trails. Local-first holds: no hosted service, no account, no telemetry.
The user's corpus never leaves their machine unless they export a receipt.

## The physics channel (not a standard graph)
Coherence wells are shipped — owner-curated working sets that scope
search/trace (`kairos well create/add/show/list`). The first physics layer
now exists: semantic relations carry published tension weights and
`kairos field` computes well depth, entity depth, contradiction ridges,
and boundary crossings from relation variables only. Ranking remains BM25;
`origin=model` is still reserved and unwritten. The physics is built the
Kairos way:
every force term traceable to spans, formula published, no embeddings,
no similarity guessing dressed as gravity.

- **Wells as potential wells, literally.** A coherence well has depth:
  evidence mass inside it (spans, entities, corroborating sources).
  Artifacts sit at depth by how much explicit relation binds them to the
  well's core; boundary-crossing relations are visible tension lines.
- **Coherence as a computed field, not a vibe.** Candidate terms, each
  span-traceable: relation density, cross-source corroboration (same claim
  in independent corpora), paste-carry (copied text counts less than
  independent restatement), temporal persistence, contradiction load.
  The field renders as topography: deep basins where evidence coheres,
  ridges where sources conflict, flat plains where nothing is recorded.
- **Boundary tension.** Relations crossing a well boundary, a corpus
  boundary, or a speaker boundary render as strained edges; unresolved
  crossings stay visibly unresolved. (This is the BPT move — boundary,
  tension across it, record of what crossed — as interface, math first.)
- **Time as the fourth axis.** Scrub the timeline and wells deepen, merge,
  or drain as evidence accrues; framework migration becomes a particle
  path through the field, not a line on a chart.
- **Honesty rule.** Anywhere the field shows a number, clicking it shows
  the spans and the formula terms that produced it. A coherence score
  that cannot show its evidence does not ship.

### The relational variable
Entities are nouns; the relation is the variable. Current registry: seven
structural predicates (heading_contains, page_precedes, json_contains,
menu_contains, depends_on, log_in_session, imports) plus mentioned_in —
all deterministic, evidence-backed, unweighted. The physics channel adds
semantic relational variables, each an instance with a value that changes
as evidence accrues: corroborates, contradicts, paste_carried_from,
supersedes, authored_by, migrated_to. Every instance carries predicate,
subject, object, evidence spans, four-state ledger state, boundary crossed
(well/corpus/speaker/none), first/last seen, and its computed tension.
Well depth and field topography are derived from relation variables only —
never from node similarity. A relation with no evidence span does not exist.

## Surfaces (one engine, four faces)
1. **CLI** (exists): ingest, search, trace, doctor. The contract surface.
2. **TUI** (exists): live workspace metrics, explorer. The working surface.
3. **`kairos export` → self-contained HTML** (new, the public face):
   one file, no server, opens in any browser. Views:
   - Corpus overview: artifacts/spans/entities/relations, kind breakdown,
     timeline density. Gauges where a target exists, counts where it doesn't.
   - Graph: entities + typed relations, aggregated with filters (corpus,
     date, relation type); click a node → provenance panel with spans.
     2D default (fast, legible), 3D walk mode as the showpiece toggle.
   - Claim trace: type a claim → supporting spans with speaker/date/source,
     or an explicit absence verdict. This is the receipts view.
   - Migration/paste-carry: how text and frameworks moved between sources.
4. **Receipt export** (new): a single claim's evidence as a shareable
   one-screen artifact, content-redacted by default, spans opt-in.

## Privacy defaults (release-blocking, not options)
- Export aggregates by default; span text only on explicit flag.
- Redaction pass for identifiers/secrets in any exported text.
- Demo corpus ships synthetic; screenshots and the public demo never touch
  a real corpus. A maintainer's real corpus is private proof, not a marketing asset.
- No network calls in export or viewer. Verifiable: one HTML file, offline.

## Scale rules
- Aggregate first, drill down on click. Never render raw span counts.
- Graph node budget with honest labeling ("showing top 500 of 12,340
  entities by relations") — truncation disclosed, never silent.
- Export generation timed and bounded on a 1M-span workspace.

## Release shape
- Version the surfaces together: CLI/TUI/export read the same services layer
  (already true for CLI+TUI per repo architecture).
- `pip install kairos` base stays lean; `[tui]` extra exists; export ships
  in base (stdlib + bundled static assets, no JS build chain for users).
- Public demo: synthetic corpus + generated HTML hosted as a static page,
  so a stranger sees the receipts view in ten seconds without installing.
- README leads with the claim-trace screenshot, then install, then the
  provenance model. LICENSE/CITATION/social preview finished before announce.
- Changelog + tagged release; adversarial test results published as evidence
  only with maintainer approval and only the numbers, not corpus content.

## Validation gates before public release
1. Full-corpus ingest + doctor clean (running 2026-12-21).
2. Adversarial queries scored vs plain-FTS baseline; verdict recorded.
3. Export generated from a large real workspace, inspected for leaks, timed.
4. Fresh-machine install test: pip install, demo ingest, export, open HTML.
5. Maintainer verdict on name, license, and what receipts (if any) go public.

## Adjacent mechanisms that belong
In, as mechanism:
- **Four-state ledger** (intention/attempted/observed/confirmed, hash-chained,
  8 tests): claim states in the receipts view. A claim is never "true," it is
  at a state with evidence. This is the state machine under the field.
- **Failure-mode registry** (92 modes + proposed): the adversarial test suite
  and the absence/fabrication checks. Ships as the eval harness, not prose.
- **GodMode shipped definition** (functionality exists, tests passed,
  limitations disclosed, artifact accessible): the release gate itself.
- **MCF/BPT formalism**: the physics channel's math ancestry — boundary,
  tension, coherence, path-dependence. Interface and formula design, cited
  as design lineage, never as empirical claim.
- **ScamSignal verdict pattern** (never say safe, action first, shareable
  verdict without submitted content): receipt export design.
- **Scrappy Office economy** (remembering costs, forgetting free, additive-only
  ledger, Janitor): well maintenance — wells drain unless tended, curation
  is priced honestly, a janitor process verifies integrity. Also proof the
  ledger pattern runs live on weak hardware.
- **Agent Office architecture** (write-ahead ledger, ambiguous-state blocking):
  how agents write into Kairos without corrupting provenance.
- **MCP surface** (already in repo: kairos_search/trace/well tools): Kairos as
  agent memory with receipts; MCP-Commander experience is the distribution.
- **K10**: physical well display — coherence field on a desk device, later.

Keep separate:
- CONSIM, wave-analyzer, mcf-rhm: research siblings, linked not merged.
- Eldritch/creative archive: corpus, not code.

## Open shape decisions
- Export in base package vs `[viz]` extra.
- 3D walk mode in v1 public, or 2D graph first and 3D as the follow-up.
- Public demo hosted where: GitHub Pages on the repo, or the maintainer's site.
