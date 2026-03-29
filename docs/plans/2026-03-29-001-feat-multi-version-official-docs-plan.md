---
title: "feat: Multi-version official PrestaShop documentation (indexed branches + version-aware MCP)"
type: feat
status: completed
date: 2026-03-29
origin: docs/brainstorms/2026-03-29-prestashop-mcp-multi-version-docs-requirements.md
deepened: 2026-03-29
supersedes_notes: "Subsumes and corrects alignment gaps in docs/plans/prestashop-mcp-versioning-plan.md (default must be indexed-only; hooks schema)."
---

# feat: Multi-version official PrestaShop documentation

## Overview

Introduce version-aware indexing of official `PrestaShop/docs` branches into SQLite, resolve MCP tool queries against a single selected source per call, and expose operator CLI for sync and default selection. The implementation replaces the current single-tree `DOCS_PATH` index path with shallow per-branch clones under a managed directory, incremental per-file ingestion, and schema changes so hooks and satellite rows cannot clobber each other across branches.

## Problem Frame

Users and AI agents target specific PrestaShop lines (1.7.x, 8.x, 9.x). Today the index and MCP tools do not isolate content by upstream branch, and the `hooks` table uses a global unique hook name, which breaks multi-branch correctness. See origin document for full problem statement and product boundaries.

## Requirements Trace

| ID      | Requirement / success criterion                                                       | Addressed in                              |
| ------- | ------------------------------------------------------------------------------------- | ----------------------------------------- |
| R1      | Official branches only from fixed set                                                 | Units 1–3, config                         |
| R2      | Default = newest among **indexed** branches only                                      | Units 2–4, resolver, ingest orchestration |
| R3      | Operator `set-default` without reindex                                                | Units 4, 7                                |
| R4–R5   | Same `version` semantics for docs, hooks, satellite tables; no cross-branch overwrite | Units 1–2, 3, 5–6                         |
| R6      | Non-destructive migration; unambiguous legacy handling                                | Unit 1                                    |
| R7–R8   | Shallow git, skip reindex when unchanged                                              | Units 2–3                                 |
| R9–R11  | MCP `version` param, meta listing, clear errors                                       | Units 4–6                                 |
| R12–R13 | CLI and Docker alignment                                                              | Units 7–8                                 |
| Success | Isolation tests docs + hooks; idempotent migration; incremental re-run                | Units 1, 3, 5, 9                          |

## Scope Boundaries

- No unofficial doc roots; no patch-level accuracy guarantees inside a line (see origin).
- No automatic detection of merchant PS version beyond explicit param, env, or agent policy.

## Context & Research

### Relevant Code and Patterns

- **MCP tools** are registered on `FastMCP` in `prestashop_mcp/server.py` (`search_prestashop_*`, `get_prestashop_*`, `list_prestashop_*`, `get_prestashop_stats`).
- **Documentation search** uses FTS5 via `prestashop_mcp/search_v2.py` (`search_documentation`, `get_document`, `list_documents`, `get_stats`).
- **Hooks** are still queried through `prestashop_mcp/ingest.py` (`search_hooks`, `get_hook`, `list_hooks`) while v2 indexing fills `hooks` from `prestashop_mcp/ingest_v2.py` (`INSERT OR REPLACE` + `hooks.name` **UNIQUE** — must change for R5).
- **Schema creation** lives in `prestashop_mcp/ingest_v2.py` (`create_database_v2`, `migrate_database`), not a separate migrations package yet.
- **Startup** runs `index_documentation_v2` inside `prestashop_mcp/server.py:main()` before `mcp.run()` — ingestion strategy must be updated together with Docker.
- **Entry point:** `pyproject.toml` exposes `prestashop-mcp = prestashop_mcp.server:main` only — CLI for `index` / `status` / `set-default` needs an additional entry or a safe dispatch strategy (see Unit 7).
- **Query hardening** for FTS: `prestashop_mcp/query_safety.py` — keep using when extending SQL.

### Institutional Learnings

- `docs/solutions/runtime-errors/fts5-query-sanitization-prestashop-mcp-2026-03-29.md` — preserve sanitization when adding `source_id` predicates.

### External References

- Upstream doc repo: `https://github.com/PrestaShop/docs` (branches `9.x`, `8.x`, `1.7.x` per product assumption).

## Key Technical Decisions

- **Default branch selection (R2):** After each successful `run_ingestion` (or dedicated recompute step), set `is_default=1` on exactly one row in `doc_sources` whose `version` is in `KNOWN_BRANCHES` **and** that branch has been indexed in this database. Compute “newest” by the existing branch key ordering (see prior draft plan). **Never** set default from `git ls-remote` alone if that branch has no rows in `doc_sources`. If only one branch is indexed, that branch becomes default. Aligns with corrected requirements vs older draft plan.
- **Legacy data (R6):** On first migration, insert a synthetic `doc_sources` row (e.g. version key `legacy` or `unversioned`) not in `KNOWN_BRANCHES`, attach all existing `prestashop_docs` rows (and thus dependent rows via `doc_id`) with `UPDATE prestashop_docs SET source_id = ?` where `source_id IS NULL`. Mark `is_default=0`. Default resolution **excludes** this source. After user runs multi-branch index, real branches hold data; legacy can be left or cleaned in a later optional migration.
- **Satellite tables and `source_id` (deferred question from origin):** Prefer **join through `prestashop_docs`** (`child.doc_id` → `prestashop_docs.id` → `prestashop_docs.source_id`) for filtering. Add denormalized `source_id` on satellite tables only if profiling shows hot-query need.
- **`prestashop_docs.version` column:** Keep semantic separation from tool parameter `version` (branch label). During implementation, consider renaming column to e.g. `doc_version_note` in a follow-up migration if confusion arises — not blocking for first ship.
- **Hooks uniqueness:** Add `hooks.source_id` (FK to `doc_sources`, `NOT NULL` after backfill), replace global `UNIQUE(name)` with **`UNIQUE(source_id, name)`**; migration rebuilds `hooks` accordingly. Update insert strategy from `INSERT OR REPLACE` to per-source upsert keyed on `(source_id, name)`.
- **Cold start / only-legacy DB:** If no row in `doc_sources` exists for any `KNOWN_BRANCHES` branch (only the synthetic legacy source, or empty index), versioned tools must **fail with an actionable message** (run `prestashop-mcp-manage index …`) — do **not** silently treat legacy as default (aligns with R2 and avoids misleading answers).
- **CLI vs MCP entrypoint:** Add a **second console script** (e.g. `prestashop-mcp-manage`) invoking a small `prestashop_mcp/cli.py` so `prestashop-mcp` remains “start server” for MCP hosts that always invoke the same binary with no subcommands. Document both in README when shipping.

## Open Questions

### Resolved During Planning

- **Indexed-only default:** Yes — see Key Technical Decisions.
- **Partial vs full file hash:** Start with mtime + partial hash as in draft plan; if false negatives appear in tests, fall back to full-file SHA-256 for `.md` only.
- **Docker `PS_DEFAULT_VERSION`:** If set, entrypoint should call the same internal helper as CLI `set-default` after incremental index and before starting MCP, so behavior matches non-container installs.

### Deferred to Implementation

- Exact label strings for `doc_sources.label` and whether to localize.
- Whether to vacuum/analyze SQLite after large reindex.
- Optional cleanup migration to drop `legacy` source after full reindex.

## High-Level Technical Design

> _This illustrates the intended approach and is directional guidance for review, not implementation specification. The implementing agent should treat it as context, not code to reproduce._

```mermaid
flowchart LR
  subgraph sources [doc_sources]
    S1[9.x]
    S2[8.x]
    S3[legacy]
  end
  PD[prestashop_docs]
  FTS[prestashop_docs_fts]
  H[hooks]
  subgraph sat [Satellite tables]
    DR[domain_references]
    C[components]
    AR[api_resources]
  end
  S1 --> PD
  S2 --> PD
  S3 --> PD
  PD --> FTS
  PD --> H
  PD --> DR
  PD --> C
  PD --> AR
```

Request path: `version` param → resolve `source_id` (or default) → all SQL adds `d.source_id = ?` (docs) or join/filter via `doc_id` / `source_id` for hooks and satellites.

**FTS5:** `prestashop_docs_fts` is backed by `prestashop_docs` without automatic triggers in current code (manual inserts in ingest). Any schema change to `prestashop_docs` must keep **FTS rowids** and **content** in lockstep per `source_id` scope when upserting or deleting docs (regression risk if one path updates content table but not FTS).

## Implementation Units

- [x] **Unit 1: Schema migration package and legacy backfill**

**Goal:** Introduce `doc_sources`, `prestashop_docs.source_id` (+ optional `file_mtime`, `file_hash`), `schema_meta` versioning, rebuild `hooks` with `(source_id, name)` uniqueness; backfill legacy source; idempotent migration.

**Requirements:** R1, R5, R6, success (migration idempotent)

**Dependencies:** None

**Files:**

- Create: `prestashop_mcp/migrations/__init__.py`, `prestashop_mcp/migrations/001_schema_meta.py` (or equivalent bootstrap), `prestashop_mcp/migrations/002_multi_version.py`
- Modify: `prestashop_mcp/db.py` (if introduced) or centralize connection helpers; `prestashop_mcp/ingest_v2.py` (either delegate creation to migrations or keep sync — prefer single path)
- Test: `tests/test_migrations_multi_version.py`

**Approach:**

- Single code path applies migrations on startup and before ingest (same as draft plan intent).
- Rebuild `hooks` table via create-new/copy/drop/rename pattern in SQLite to change uniqueness safely.
- After `prestashop_docs.source_id` is backfilled, set **`hooks.source_id`** from `hooks.doc_id` → `prestashop_docs.id` → `prestashop_docs.source_id` before enforcing `NOT NULL` and `UNIQUE(source_id, name)`.
- Verify foreign keys: `hooks.doc_id` still references `prestashop_docs(id)`; deleting docs must cascade or be ordered consistently in ingest.

**Patterns to follow:** Existing `migrate_database` style in `ingest_v2.py` for pragmas and transactions.

**Test scenarios:**

- Happy path: fresh DB migrates to multi-version schema with `doc_sources` + `prestashop_docs.source_id` + rebuilt `hooks` constraints.
- Happy path: DB with only legacy rows gets `source_id` populated and no default on legacy.
- Edge case: migration run twice — no error, same final schema.
- Error path: invalid DB file — handled gracefully (defer to existing error handling patterns).

**Verification:** Migrations apply cleanly on empty and sample fixtures; `pytest` passes.

---

- [x] **Unit 2: Config and source manager (git)**

**Goal:** Shallow clone/fetch per branch; resolve remote branch list; `needs_reindex` by stored SHA; configurable paths.

**Requirements:** R1, R7

**Dependencies:** Unit 1 (for writing `doc_sources`)

**Files:**

- Create: `prestashop_mcp/source_manager.py`
- Modify: `prestashop_mcp/config.py` (`OFFICIAL_REPO`, `KNOWN_BRANCHES`, `REPOS_BASE_DIR`, keep `PRESTASHOP_DB_PATH`)
- Test: `tests/test_source_manager.py` (mock `subprocess` for git)

**Approach:**

- Implement branch ordering helper consistent with draft plan (`9.x` > `8.x` > `1.7.x` by tuple comparison).
- Optional: cache `git ls-remote` results with TTL in DB or file — origin draft mentioned 24h; acceptable to skip in v1 if complexity high.

**Test scenarios:**

- Happy path: `resolve_latest_version` on representative branch lists.
- Edge case: empty available list — explicit error before indexing.
- Error path: git timeout / network failure surfaces clear message.

**Verification:** Unit tests with mocked git; no real network in CI by default.

---

- [x] **Unit 3: Ingestor v3 (multi-branch, incremental)**

**Goal:** Replace single-tree indexing with per-branch runs; incremental file skip; stale path deletion; populate all specialized tables per `source_id`; call `set_default` only over indexed branches.

**Requirements:** R2, R5, R7, R8, R12 (partial — invoked by manage CLI)

**Dependencies:** Units 1–2

**Files:**

- Create: `prestashop_mcp/ingest_v3.py`
- Modify: `prestashop_mcp/ingest_v2.py` (reuse parsers, `should_skip_file`, clear hooks insertion helpers — avoid duplication explosion)
- Test: `tests/test_ingest_v3.py`

**Approach:**

- Orchestrate: for each target branch, `sync_branch` → if `needs_reindex` or `force`, run directory walk; reuse parser registry from v2.
- Upsert docs with `source_id`; maintain FTS rows in sync with content table (same pattern as v2 manual FTS inserts).
- For hooks: use scoped upsert (no cross-branch replace).
- **Critical:** `set_default_source` uses **only** versions present in `doc_sources` with matching `KNOWN_BRANCHES` and non-zero doc counts (define precisely in code comments).

**Execution note:** Consider characterization test: ingest two fixture folders representing two branches with same hook name — DB must contain two hook rows distinguished by `source_id`.

**Test scenarios:**

- Happy path: second run with no file changes skips parse (mtime/hash).
- Happy path: file touched → reindexed only that file.
- Edge case: file removed from tree → row deleted for that `source_id`.
- Integration: two branches, same hook name — two rows, different `source_id`.

**Verification:** Tests use `tmp_path` for DB and fake doc trees; no dependency on real PrestaShop clone in unit tests.

---

- [x] **Unit 4: Version resolution helper**

**Goal:** Map `version: str | None` → `source_id`; list available indexed versions for errors and meta tool.

**Requirements:** R2, R11

**Dependencies:** Unit 1

**Files:**

- Create: `prestashop_mcp/version_resolver.py` (flat package layout — no `prestashop_mcp/tools/` package today)
- Test: `tests/test_version_resolver.py`

**Approach:**

- Single function used by `search_v2`, `ingest.py` hook queries, and MCP layer.
- Error messages must list indexed versions and suggest manage CLI command (see Unit 7 naming).

**Test scenarios:**

- Happy path: `None` → default `source_id`.
- Error path: unknown version string — `ValueError` with list.
- Edge case: no `KNOWN_BRANCHES` source indexed (legacy-only or empty) — resolver and MCP return a clear error, not legacy as implicit default (see Key Technical Decisions).

**Verification:** Pure unit tests against in-memory or temp SQLite.

---

- [x] **Unit 5: Version-aware search and hook data access**

**Goal:** Thread `source_id` into all queries that read versioned content.

**Requirements:** R4, R5, R9

**Dependencies:** Units 1, 4

**Files:**

- Modify: `prestashop_mcp/search_v2.py`, `prestashop_mcp/ingest.py`
- Test: extend `tests/test_search_v2.py`, `tests/test_ingest_hooks_search.py`

**Approach:**

- Add optional `version` parameter to Python functions mirroring MCP tools.
- SQL: add `JOIN` / `WHERE` on `prestashop_docs.source_id = ?` for FTS-backed search.
- Hooks: filter via `hooks` joined to `prestashop_docs` on `doc_id` and `prestashop_docs.source_id`, or add `hooks.source_id` if join cost is unacceptable (prefer join first).

**Test scenarios:**

- Happy path: search returns only rows for requested source.
- Regression: existing tests updated to pass default resolution or explicit version fixture.
- Error path: invalid version bubbles consistently.

**Verification:** All tests green; no query returns mixed sources for one `version`.

---

- [x] **Unit 6: MCP surface (`server.py`) — parameters, meta tool, stats**

**Goal:** Expose `version` on all tools that read versioned stores; add `list_available_versions`; ensure `get_prestashop_stats` either scopes by version or documents global breakdown (prefer per-source counts to avoid misleading totals).

**Requirements:** R9, R10, R4

**Dependencies:** Units 4–5

**Files:**

- Modify: `prestashop_mcp/server.py`
- Test: `tests/test_server_search_tools.py`

**Approach:**

- Extend tool docstrings so agents understand branch labels vs doc frontmatter `version` column.
- New tool returns rows from `doc_sources` joined with counts.

**Test scenarios:**

- Happy path: MCP wrapper passes `version` into Python layer.
- Edge case: stats output lists per-version counts when applicable.

**Verification:** Server tests cover new parameters and meta listing.

---

- [x] **Unit 7: Operator CLI (separate entry point)**

**Goal:** `index`, `status`, `set-default`, flags per origin R12; does not break MCP invocation.

**Requirements:** R3, R12

**Dependencies:** Units 3–4

**Files:**

- Create: `prestashop_mcp/cli.py`
- Modify: `pyproject.toml` (add second script e.g. `prestashop-mcp-manage = prestashop_mcp.cli:main`)

**Approach:**

- Use `argparse` with subcommands.
- Implement `--latest-only` as “index single newest **among KNOWN that exist on remote**” then still apply indexed-only default rule after ingest.

**Test scenarios:**

- Happy path: invoke CLI with `--help` and one dry-run path (where applicable).
- Error path: invalid branch name.

**Verification:** CLI module importable; subprocess tests optional.

---

- [x] **Unit 8: Docker and startup path**

**Goal:** Multi-branch clone at build; entrypoint incremental index; env for branches and optional default; align with R13.

**Requirements:** R13

**Dependencies:** Units 3, 7 (internal helpers reused)

**Files:**

- Modify: `Dockerfile.mcp` (or `Dockerfile` if single), `docker-compose.yml`, `docker-entrypoint.sh` (if present)

**Approach:**

- Replace single clone with loop over branches into `repos/<branch>` matching `REPOS_BASE_DIR` layout.
- On start: run incremental ingest (not `--force` by default).
- Call shared “apply default from env” if `PS_DEFAULT_VERSION` set.

**Test scenarios:**

- Manual or smoke: image builds; container starts (document in verification, not automated if absent).

**Verification:** Build succeeds in CI or locally; documented env vars.

---

- [x] **Unit 9: Integration and regression tests**

**Goal:** End-to-end confidence for isolation and CLI; protect FTS safety regression.

**Requirements:** Success criteria in origin

**Dependencies:** Units 1–8

**Files:**

- Create or extend: `tests/test_multi_version_e2e.py` (if worthwhile), update `conftest.py` fixtures

**Approach:**

- One e2e-style test: temp DB + two minimal doc trees + assert hook search isolation.
- Run full `pytest` in CI.

**Verification:** CI green.

## System-Wide Impact

- **Interaction graph:** `server.main` currently indexes v2 from `DOCS_PATH` — must switch to v3 orchestration (git-backed). MCP clients that relied on env `PRESTASHOP_DOCS_PATH` for a single tree need migration notes: use manage CLI + branch clones instead.
- **Error propagation:** Version resolution failures should return user-visible strings from MCP tools (not stack traces).
- **State lifecycle:** Partial ingest failure mid-branch should leave DB consistent (transaction per branch or per file batch — choose and document).
- **API surface parity:** Every read path (`search_v2`, `ingest` hooks, future specialized tools) must use the same resolver.
- **Unchanged invariants:** FTS query normalization in `query_safety.py` remains applied to user queries; only SQL gains `source_id` binding.
- **FTS/content parity:** Ingest paths that update `prestashop_docs` must update or delete matching `prestashop_docs_fts` rows in the same logical operation for that `id`, matching current v2 behavior extended to multi-source.

## Risks & Dependencies

| Risk                                                   | Mitigation                                                                               |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------- |
| SQLite migration breaks existing users                 | Legacy source backfill + idempotent migrations + tests on copy of old DB fixture         |
| Hooks table rebuild downtime                           | Document backup; migration runs offline in process                                       |
| Docker image size grows with multi clone               | Shallow clones; optional single-branch build arg for dev                                 |
| MCP hosts invoke only `prestashop-mcp`                 | Second binary for manage commands; README update                                         |
| Confusion between column `version` and param `version` | Docstrings + optional rename follow-up                                                   |
| FTS5 / content table drift after multi-source ingest   | Tests that delete/replace docs update FTS; code review of all insert/update/delete paths |

## Documentation / Operational Notes

- Update root `README.md` (when implementing): manage CLI usage, branch labels, default behavior, env vars.
- Deprecation note for `PRESTASHOP_DOCS_PATH` as primary indexing mechanism if superseded by git-managed repos dir.
- If the repo has Cursor/agent rules that reference MCP tools (e.g. `.cursor/rules` or project skills), update them to mention `version`, `list_available_versions`, and `prestashop-mcp-manage`.

## Sources & References

- **Origin document:** [docs/brainstorms/2026-03-29-prestashop-mcp-multi-version-docs-requirements.md](../brainstorms/2026-03-29-prestashop-mcp-multi-version-docs-requirements.md)
- **Prior draft (partial):** [docs/plans/prestashop-mcp-versioning-plan.md](./prestashop-mcp-versioning-plan.md)
- Code: `prestashop_mcp/server.py`, `prestashop_mcp/search_v2.py`, `prestashop_mcp/ingest.py`, `prestashop_mcp/ingest_v2.py`
- Learnings: `docs/solutions/runtime-errors/fts5-query-sanitization-prestashop-mcp-2026-03-29.md`

## Confidence Check (Phase 5.3)

**Strengthened sections:** Key Technical Decisions (indexed-only default, legacy source, hooks uniqueness, CLI entry strategy), Implementation Units (explicit hooks/satellite handling, test scenarios), System-Wide Impact (`DOCS_PATH` migration note).

**document-review (headless pass, round 1):** Coherence with origin R2–R5 verified; no P0/P1 contradictions found; `supersedes_notes` links old draft for traceability.

**document-review (headless pass, round 2 — auto-applied):** Clarified hooks migration (`hooks.source_id` explicit), cold-start behavior (no silent legacy default), FTS parity risk, fixed Unit 1 test wording (“multi-version schema”), pinned resolver path to `prestashop_mcp/version_resolver.py`, extended Documentation notes for agent rules.
