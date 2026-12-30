# ADR-0002: Database access, initialization and permissions

- Status: Accepted
- Date: 2026-12-30
- Related: PRD §5, §6.2, §6.4, §9.2; README "Verified on Blood 0.0.27"

## Context

`Database.open` is read-only; `open_rw` runs full writer admission (about 8–10 ms per open and about 40 ms in the first write transaction on a 10k-row DB); `open_rw_trusted` skips that admission (about 1 ms open, 10 ms write transaction). `open_rw` can also fail with `database is locked` during concurrent first-run before `set_busy_timeout` can run. All `Database` values are linear. `std.sys.FsSys`/`std.os.Libc` require `.Ffi` capability, so permission changes use pure `Fs` only.

## Decision

- Schema: use exactly the PRD §6.2 tables/indexes/FTS table and store `schema_version = '1'` in `meta`. Create schema with `IF NOT EXISTS` inside `transaction_immediate`, after `PRAGMA journal_mode=WAL`. All writes use `transaction_immediate`; timestamps come from `std.sys.Clock` as bound parameters.
- Initialization: on first run (missing/empty DB or absent/unknown schema version), serialize via `open_rw` + schema transaction wrapped in an open+init retry loop (up to 5 retries, exponential 10 ms * 2^n) on `Error.Busy`. Concurrent first-run must pass multi-process stress tests.
- Steady state fast path: once `schema_version == '1'` exists, do not rerun `PRAGMA journal_mode` or DDL on every invocation. Read-only commands (`membox`, `brief`) open with `Database.open`; commands that may write (`remember`, `forget`, `history` only if needed, and `recall` because it increments `recall_count`) open with `Database.open_rw_trusted` because the file is membox-owned and local. MCP keeps one initialized write-capable handle for the session when practical. If correctness checks are desired, run `PRAGMA integrity_check` separately rather than paying full admission on every call.
- Busy handling: every connection calls `Database.set_busy_timeout(std.time.millis(5000))`. On `Error.Busy` after that timeout, retry the whole transaction up to 5 times with exponential backoff (50, 100, 200, 400, 800 ms) and never leave a partial write; CLI exits 4 and MCP returns `database busy, retry` if still busy. `transaction_immediate` on the same handle is safe to retry after a `Busy` failure.
- Permissions without FFI: ensure the database directory exists via `Fs.create_dir_mode(dir, 0o700)` (tolerating concurrent creation), pre-create the DB file if absent via `Fs.open_mode_os(path, .ReadWriteCreate, 0o600)` + `Fs.close`; bsqlite preserves 0600 for the DB and WAL/shared-memory sidecars. Best effort only if the file already exists with other modes.
- No C FFI: never enable `.Ffi`, never use `bsqlite.cabi`, `std.os.Libc`, `std.sys.FsSys`, `mcp.http`, TLS or crypto packages.
- Scope detection stays pure file reads using `std.sys.Fs`: walk up to `.git` (directory or worktree file), resolve `gitdir:` and `commondir`, canonicalize with `Fs.resolve`, hash canonical root with `std.hash.Xxh64` -> 16 lowercase hex; derive `scope_label` from `.git/config` `origin` URL (strip trailing `/` and `.git`) else directory basename; no external `git` process.

## Consequences

- Steady-state write commands avoid the `open_rw` admission cost that would otherwise push `recall` with `recall_count` updates over the 50 ms p95 target (measured 15–19 ms with trusted writes vs 62–94 ms with `open_rw`).
- The first write after a fresh process still pays trusted open (~1 ms) plus a normal write transaction (~10 ms at 10k rows); MCP amortizes this across a session.
- Opening a missing DB for read commands must fall back to initialization and then reopen; tests must cover deleting the data directory and running bare `membox`.
