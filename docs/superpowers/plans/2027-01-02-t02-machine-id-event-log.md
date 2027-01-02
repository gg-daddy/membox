# T02 Machine ID and Event Log Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a stable per-machine ID and append one complete JSONL event for every non-unchanged `remember`, pin update, and `forget`, without changing public CLI/MCP results.

**Architecture:** Add a focused `src/event_log.blood` module for machine identity, event serialization, head pointers, the SQLite outbox, and locked JSONL flushing. Keep lifecycle planning in `src/store.blood`: each existing immediate transaction will stage its projection mutation and outbox row atomically, then flush the outbox before reporting success. Defer local channels, v0.1 migration, replay, conflict reduction, metadata inputs, and `usage` behavior to their owning slices.

**Tech Stack:** Blood 0.0.27, bsqlite, `std.sys.Fs`, `std.sys.Clock`, `std.sys.Random`, `std.json`, Blood tests, Python 3 stdlib E2E tests.

**Spec:** `docs/specs/v0.2.md` D1, D7, D9 and Testing Decisions; `docs/adr/0011-event-logs-replay-and-conflict-preservation.md`; GitHub issue #22.

## Global Constraints

- Blood 0.0.27 only; no `.Ffi`, `bsqlite.cabi`, `FsSys`, `Libc`, TLS/crypto, or network access.
- Data directories are `0700`; `machine-id` and JSONL files are `0600`.
- `machine-id` is exactly 16 lowercase hex characters generated from 8 random bytes and created with fail-if-exists semantics.
- Events use fixed-order compact JSON plus one trailing newline, with `id = ev_<machine>-<seq>`, `seq >= 1`, UTC monthly filenames, sorted `parents`, `channel = "shared"`, and T02 metadata defaults `kind = null`, `why = null`, `sources = []`.
- Projection, `event_index`, `heads:` state, `last_seq`, `pending_event`, and `pending_count` change in the same immediate SQLite transaction. A rollback appends no event.
- Unchanged retries and no-op pins append nothing. Existing CLI/MCP output schemas and text stay unchanged.
- Do not touch `tests/holdout/`. Use `BLOOD_DB=/tmp/membox-bdb-t02` outside the checkout.
- Inner loop: `just check && just test-fast`. Final gate: `just verify` plus secret scanning.

## Review Focus

- Concurrent first runs: every process must converge on one valid `machine-id`, never overwrite the winner, and never publish a partial ID (Task 1 system test).
- Cross-month and crash retry: an event must remain in the month derived from its own `at`, and a pending payload must append exactly once after a simulated crash (Task 3 tests).
- Same-topic concurrent writers: SQLite transaction order, `parents`, `last_seq`, and JSONL sequence order must agree without interleaved lines (Task 3 E2E assertions).
- Post-commit append failure: return `event log append failed; recoverable on next open`, retain the outbox, then flush it before an idempotent retry returns `unchanged` (Task 3 tests).
- Existing v0.1 behavior: invalid targets and SQL failures add zero JSONL bytes, while read/recall operations add no events (Tasks 2 and 4 regression suites).

---

### Task 1: Machine identity and schema v2 foundation

**Files:**
- Create: `src/event_log.blood`
- Modify: `src/store.blood`, `tests/acceptance_tests.blood`, `scripts/verify_e2e.py`
- Test: `tests/event_log_tests.blood`

**Interfaces:**
- Produces: `store_event_machine_id(db_path: str) -> str needs { std.sys.Fs, std.sys.Random } fails { EventError }`, returning a validated existing ID or atomically creating `<data>/machine-id`.
- Produces: `store_event_machine_id_existing(db_path: str) -> str needs { std.sys.Fs } fails { EventError }`, for recovery paths that must not generate a missing ID.
- Produces: schema-v2 `event_index`, `pending_event`, `usage`, and `scope_aliases` tables plus the D9 indexes and nullable metadata columns; fresh databases report `meta.schema_version = '2'`.

- [ ] **Step 1: Write failing machine-id tests** covering 16-lowercase-hex format, stability across writes, one optional trailing newline, rejection of invalid content, relocated DB layouts, and `0600`/`0700` modes on `SystemFs`.
- [ ] **Step 2: Run `blood test tests/event_log_tests.blood`** and confirm the new symbols are missing.
- [ ] **Step 3: Implement machine-id creation and schema v2** using pure `Fs`, fail-if-exists creation, a private initialization lock where supported, and validation after losing a creation race. Update the two existing schema-version assertions from `1` to `2`.
- [ ] **Step 4: Run the focused tests plus `scripts/verify_e2e.py --bin <release-bin>`** and verify valid concurrent first runs converge on one ID.
- [ ] **Step 5: Commit** `src/event_log.blood`, `src/store.blood`, both test files, and this plan with `feat: add machine identity and v2 event storage foundation`.

### Task 2: Stage complete mutation events atomically

**Files:**
- Modify: `src/event_log.blood`, `src/store.blood`, `src/cli.blood`, `src/mcp_server.blood`
- Test: `tests/event_log_tests.blood`

**Interfaces:**
- Produces: internal `StoreEventMutation { op, scope, scope_label, memory, topic, note, pinned, recall_count, supersedes, agent }` snapshots returned by the existing transaction planners.
- Produces: `store_event_stage_tx(mut tx, db_path, machine, mutation, at_ms)`, which allocates `last_seq + 1`, reads and replaces the exact `heads:<hex(scope)>:T|N...` set, inserts `event_index` and `pending_event`, and maintains `pending_count` inside the caller's transaction.
- Produces: compact fixed-order event JSON containing every D7 field in the specified order.

- [ ] **Step 1: Write failing event-schema tests** for initial remember, pin, topical evolution, topic reuse after forget, topicless notes, and forget snapshots; assert all fields, `seq`, `id`, sorted `parents`, monthly filename, and SQL outbox/index state.
- [ ] **Step 2: Run the focused tests** and confirm no JSONL is produced yet.
- [ ] **Step 3: Thread `StoreEventMutation` through remember/pin/forget transactions** and stage it only when the lifecycle result is not `unchanged`; pass the existing source-agent and recall-count baselines without exposing new public result fields.
- [ ] **Step 4: Run focused and existing store/CLI/MCP tests**, proving unchanged retries, no-op pins, recall-count updates, and scope-label-only updates append nothing.
- [ ] **Step 5: Commit** with `feat: stage remember pin and forget events atomically`.

### Task 3: Flush and recover the JSONL outbox under the writer lock

**Files:**
- Modify: `src/event_log.blood`, `src/store.blood`, `scripts/verify_e2e.py`
- Test: `tests/event_log_tests.blood`

**Interfaces:**
- Produces: `store_event_flush_pending(mut db, db_path, machine)`, which uses `BEGIN IMMEDIATE` as the cross-process writer mutex, repairs only this machine's torn final line, appends pending payloads in `seq` order, flushes and verifies exact payload lines, clears verified outbox rows, and advances `applied:<machine>`.
- Produces: write-open and read-open recovery that uses the cheap `pending_count` check, never scans JSONL on the steady-state read hot path, and flushes an existing pending event before an idempotent retry.
- Produces: `StoreError.EventLog(message)` with the exact post-commit append-failure detail `event log append failed; recoverable on next open`.

- [ ] **Step 1: Write failing recovery tests** for an injected pending row, a duplicate already-logged payload, a torn final line, a post-commit append failure followed by unchanged retry, and a month boundary between staging and recovery.
- [ ] **Step 2: Run focused tests** and confirm recovery and failure semantics are absent.
- [ ] **Step 3: Implement locked append, verification, outbox cleanup, and open-time recovery** while retaining pending rows on every failure and never modifying foreign-machine directories.
- [ ] **Step 4: Extend the existing 8x100 E2E stress** to assert exactly 800 parseable single-line events, unique IDs, contiguous `last_seq`, empty outbox, `pending_count = '0'`, and zero malformed/interleaved JSONL lines.
- [ ] **Step 5: Run focused tests and E2E**, then commit with `feat: flush and recover per-machine event logs`.

### Task 4: Regression, performance, review, and delivery

**Files:**
- Modify only files required by findings from the earlier tasks.

**Interfaces:**
- Consumes all Task 1-3 interfaces; no new product surface.

- [ ] **Step 1: Run `BLOOD_DB=/tmp/membox-bdb-t02 just check && BLOOD_DB=/tmp/membox-bdb-t02 just test-fast`** and fix every regression without changing public CLI/MCP output.
- [ ] **Step 2: Run `BLOOD_DB=/tmp/membox-bdb-t02 just verify`**, including release tests, one release build, E2E, and the 10k benchmark; record brief/recall p95.
- [ ] **Step 3: Run `gitleaks git --redact` and `gitleaks protect --staged --redact`**, inspect the final diff, and request an independent code review focused on transaction ordering, rollback, concurrent first runs, and event schema fidelity.
- [ ] **Step 4: Address supported review findings, rerun affected checks, stage only task-scoped files, commit any remaining fixes, and push `feat/t02-machine-id-event-log` to origin.**
