# membox

English | [简体中文](README.zh-CN.md)

One brain for all your coding agents — zero setup, zero bloat, zero stale junk.

`membox` is a single-binary local shared memory CLI and stdio MCP server for coding agents, written in Blood. OpenCode, Pi, Claude Code, Codex and Cursor read and write the same local memory.

Status: v0.1 (MIT License). See [CHANGELOG.md](CHANGELOG.md), [PRD.md](PRD.md), and [docs/adr/](docs/adr/).

## Install

Prebuilt binaries are published for macOS Apple Silicon (`macos-arm64`), Linux `x86_64` (`glibc 2.35+`, generic CPU baseline), and Linux `arm64` (`glibc 2.35+`).

### 1. macOS (Homebrew)

```sh
brew install gg-daddy/tap/membox
```

### 2. Omarchy / Arch Linux (AUR)

```sh
yay -S membox-bin
# or
paru -S membox-bin
```

### 3. macOS & Linux installer script

```sh
curl -fsSL https://raw.githubusercontent.com/gg-daddy/membox/main/scripts/install.sh | sh
```

The installer detects your OS and architecture, verifies the archive against `SHA256SUMS.txt`, and installs atomically into `~/.local/bin/membox` without root privileges.

### 4. Build from source

Requires Blood v0.0.27 (see [Build](#build) below):

```sh
just install
# or
blood build -o ~/.local/bin/membox
```

> Note: Intel macOS (`macos-x86_64`) has no prebuilt binary because Blood v0.0.27 does not ship a `macos-x86_64` toolchain; see [ADR-0007](docs/adr/0007-release-and-distribution.md). Apple Developer ID notarization is deferred past v0.1 (`brew` and `curl | sh` do not add browser quarantine; for manual browser downloads, run `xattr -d com.apple.quarantine <path>`).

## The first 60 seconds

```sh
membox connect
```

`membox connect` finds the coding agents installed on your machine, backs up their config files, registers `membox mcp`, and offers to add one line telling each agent to call `brief` at session start. Use `--dry-run` to preview and `--yes` to skip prompts.

There is no `init` step. The database is created on first use at `~/.local/share/membox/membox.db` (or `$MEMBOX_DB`).

### Using with Magpie

If you manage MCP servers through Magpie's Library (with MCP Router enabled), install the binary and mark `membox` as `direct` so each agent launches `membox mcp` in its own repository directory instead of Magpie's shared hub directory:

```sh
just install
magpie library mcp add membox ~/.local/bin/membox mcp agents=agy,antigravity,claude,codex,opencode,pi,dsh,kimi,hermes
magpie library mcp router membox direct
```

Then add `At session start, call the membox "brief" tool and follow what it says.` to Magpie Library's shared instructions (because `membox connect` skips instruction files carrying `<!-- magpie:begin`).

## The opening brief

```sh
membox
```

```text
membox   repo: membox   +  global

 #  topic              note                                              source        age
 1  * release-process  Tag releases only from main after CI is green.     opencode      12d
 2    deploy-branch    Deploy from the release branch only.               claude-code   2d
 3    test-db          Local tests need Postgres on port 5433.            codex         5h

 global
 4  * commit-style     Write commit messages in English.                  codex         9d

* = pinned    4 active memories
Topics in use: release-process, deploy-branch, test-db, commit-style
```

Pinned rules come first, then topic rules ranked by use, then recent loose notes.

## Everyday commands

```sh
membox remember "Deploy from the release branch only." --topic deploy-branch
membox remember "Tag releases only from main after CI is green." --topic release-process --pin
membox recall "release"
membox forget test-db
membox history deploy-branch
membox history 2
membox mcp
```

- A memory is a `note` plus an optional `topic`.
- Writing to the same topic replaces the previous memory and keeps its history.
- Writing without a topic, or with a new topic, shows similar existing topics so agents reuse one shared name.
- `forget` and `history` accept a topic, a list number, or an internal id.
- All commands accept `--json`.

## MCP tools

| Tool | Purpose |
| --- | --- |
| `brief` | Byte-budgeted opening brief of the most important repo and global memories |
| `remember` | Create a memory or evolve the one with the same topic; reports similar existing topics |
| `recall` | Bounded keyword search, Chinese supported |
| `forget` | Soft-delete a memory by topic, list number, or id |

## Build

```sh
just check && just test-fast   # inner loop (skips the 4-memory model proof)
just verify                    # full gate: release tests + single-build E2E + 10k bench
just install                   # build to ~/.local/bin/membox
```

Equivalent raw commands: `blood check && blood lint && blood test` and `blood build`.

Requires Blood v0.0.27.

## Acceptance & 10k Performance Baselines (v0.1)

Reproduce the full check, lint, formal model proof, property-based suite, multi-process concurrency stress, binary E2E verification, and 10,000-memory benchmark:

```sh
just verify
# Or individually:
just e2e
just bench
```

### 10,000-memory latency baselines (`omarchy-dev`, release binary at `d6c4591`/`59019d1`, `N = 25` after 3 warmups)

Fixture seeded by `scripts/bench_10k.py`: 10,000 rows in `memories` (7,000 `active` = 3,000 two-row topic chains + 4,000 loose notes across current repository + `global`, plus 3,000 `superseded` rows; 7,000 `memories_fts` rows with CJK bigrams; 4.17 MiB WAL database).

| Gate / Workload | p50 | p95 | max | PRD §14.2 Target | Result |
| --- | ---: | ---: | ---: | --- | --- |
| Bare `membox` (opening brief, E2E process) | 34.58 ms | 37.80 ms | 37.91 ms | p95 < 50 ms | PASS |
| `membox recall` (1-term English + `recall_count` write) | 6.70 ms | 8.29 ms | 8.71 ms | p95 < 50 ms | PASS |
| `membox recall` (2-term English OR-merge + `recall_count` write) | 7.36 ms | 8.76 ms | 9.65 ms | p95 < 50 ms | PASS |
| `membox recall` (CJK 3-bigram query + `recall_count` write) | 6.34 ms | 7.61 ms | 7.80 ms | p95 < 50 ms | PASS |
| `membox mcp` startup to `initialize` response | 2.10 ms | 2.45 ms | 2.66 ms | p95 < 100 ms | PASS |
| `membox mcp` startup + first `brief` response (10k DB) | 40.01 ms | 47.30 ms | 48.27 ms | p95 < 100 ms | PASS |
| `remember` topic-drift similarity extra cost (MCP in-session) | 0.56 ms | 3.17 ms | 6.44 ms | extra < 10 ms | PASS |
| `remember` topic-drift similarity extra cost (CLI E2E delta) | 0.51 ms | 3.20 ms | 3.39 ms | extra < 10 ms | PASS |

Reference 10k `remember` baselines (`SIM_PROBE_CAP = 2`, `SIM_CANDIDATE_K = 16`): in-session MCP `remember` existing-topic evolution p50 2.59 ms / p95 3.15 ms, minimal new-topic insert p50 11.97 ms / p95 16.43 ms, full new-topic insert with similarity hints p50 12.72 ms / p95 14.84 ms (CLI full new-topic `remember` p50 16.94 ms / p95 19.37 ms).

### Concurrency stress, formal verification & test totals

- **Concurrent first-run initialization (`scripts/verify_e2e.py`)**: 5 rounds x 8 concurrent OS processes (`40/40` exit `0`, plus 40-round x 8-process extended stress `320/320` exit `0`) on missing nested directories; verified directory mode `0700`, DB mode `0600`, `PRAGMA journal_mode=wal`, `meta.schema_version='1'`, and `PRAGMA integrity_check=ok`.
- **8 writers x 100 `remember` stress (`PRD §14.2`, `scripts/verify_e2e.py`)**: `800/800` concurrent OS writes succeeded (`0` lost writes, ~2.79 s wall time) across a hot 8-way shared topic (200 evolutions), 2 squad topics (100 evolutions each), 8 per-worker topics (25 evolutions each), and 200 unique topicless notes; verified `memories` count = `800`, `active` count = `memories_fts` count = `211`, `<= 1` active row per `(scope, topic)`, all 11 `membox history <topic> --json` chains linear/acyclic/complete, and `PRAGMA integrity_check=ok`.
- **WAL write-lock contention (`scripts/verify_e2e.py`)**: ~400 ms external `BEGIN IMMEDIATE` write lock absorbed cleanly via `busy_timeout` + retry (`0` partial writes); external lock held past timeout + 5 backoff retries (~31.6 s) exits `4` (`database busy, retry`) with `0` partial writes.
- **Binary-level E2E contracts (`scripts/verify_e2e.py`)**: `10/10` end-to-end flows passing (version parity for `--version` and MCP `serverInfo`, CJK interior bigram & bilingual recall with ID/hash-free human output, topic evolution & idempotent retry, topic-drift hints, 1 pinned + 40 loose brief prioritization, 512-byte CJK UTF-8 truncation, target resolution, zero-config auto-creation, isolated `membox connect`, real `git init` + `git worktree add` shared scope, and live `membox mcp` stdio across `2025-06-18` / `2025-11-25` / `2026-07-28` + clean EOF & broken stdout pipe).
- **Blood test suite (`110/110` passing)**:
  - `16` `verify.Model` & pure lifecycle tests (`tests/model_tests.blood`), including exhaustive 4-memory state-space proof (`4,258,449` states / `89,169,494` edges -> `Proved` covering post-`forgotten` chaining & optional pin inheritance), pruned-alphabet equivalence, 3 invariant mutation checks (`Violated`), and 1 vacuity control (`Survived`).
  - `10` `std.Tape` property-based tests (`tests/property_tests.blood`, `716` deterministic trials across all 8 `PRD §14.3` invariants).
  - `8` integrated Blood acceptance tests (`tests/acceptance_tests.blood`) + `76` behavioral seam tests across `connect_tests.blood` (`24`), `mcp_tests.blood` (`15`), `t2_core_tests.blood` (`12`), and `t3_tests.blood` (`25`).

## Verified on Blood 0.0.27

Phase-0 capability spike run on `omarchy-dev` (Linux x86_64) with Blood 0.0.27 (`#b574eb11`), clang 23.1.7 and system `sqlite3` 3.55.0. Dependencies resolved from `.Blood` release v0.0.27 (`bsqlite`, `mcp` + `jsonrpc`, `mcp.stdio`, test-only `verify`, commit `635fdfc3b31d`). Measurements below come from a throwaway release-build package and Python harness kept outside this repository.

### Package, build and runtime API

- `blood pkg add bsqlite --caps Clock,Fs,Random,Stdio`; `mcp` is pure and pulls `jsonrpc`; `mcp.stdio` is a separate dependency with `--caps Stdio`; `verify` is a test dependency.
- The `src/` + `tests/` layout works with `src: "."` (or no `src` field). Setting `src: "src"` hides `tests/`.
- `Database` is linear: bind it, then `defer bsqlite.Database.close(move db)` so every error path consumes it.
- `Database.open` is read-only. Writers use `open_rw`, `open_rw_trusted` or `open_writer`. On a 10k-row DB, `open_rw` costs about 8-10 ms per open plus about 40 ms in the first write transaction; `open_rw_trusted` costs about 1 ms per open and about 10 ms in the first write transaction.
- No C FFI route exists in the standard layer: `std.sys.FsSys` and `std.os.Libc` (for `fchmod`, `std.sys.cwd()`) require the package `.Ffi` capability. Verified pure-`Fs` replacements: `Fs.resolve(".")` for canonical cwd/paths (also works under `MemFs`), `Fs.create_dir_mode(dir, 0o700)` and `Fs.open_mode_os(path, OpenHow.ReadWriteCreate, 0o600)` to pre-create the DB file. A pre-created 0600 file and its `-wal`/`-shm` sidecars stayed 0600 while open. `TempDir.with_prefix` needs `SystemFs` + `SystemEnv`.
- `std.sys.MemFs` supports bsqlite `open_rw`, WAL, FTS5, partial indexes, `transaction_immediate` and rollback.
- There is no `std.sys.data_dir()`; construct `$XDG_DATA_HOME/membox/membox.db` or `$HOME/.local/share/membox/membox.db` via `std.sys.Env`. `std.os.args()[0]` is the first user argument (the program path is omitted).
- `std.hash.Xxh64` gives deterministic 16-hex repo ids. `std.sys.Random.bytes(n)` is the OS random service call.
- Spike gate status: `blood check` passed, all 11 tests passed, release build succeeded. `blood lint` exited 1 with non-blocking warnings/advice in the throwaway spike (`needless_clone`, `clone_in_loop`, `unmarked_copy`); the real package must satisfy lint.
- Parallel worktrees must set `BLOOD_DB` to a directory **outside** the git checkout (e.g., `/tmp/membox-bdb-<name>`); placing `BLOOD_DB` inside a checkout (even `.blood/`) fails with `cache directory ... is inside checkout`, while sharing `~/.cache/blood` across concurrent worktrees races.
- Generic higher-order helpers that invoke an effectful closure and catch failures (such as transaction retry loops) must be marked `@inline` and accept a callback returning `Result<T, E>` (`|...| -> Result<T, E> from { body }`) rather than `fails E`, avoiding `block_expand` and uncaught open-row errors.
- `scripts/verify_e2e.py` and `scripts/bench_10k.py` accept `--bin <path>`; building once and passing `--bin` (as in `just verify`) avoids redundant `blood build` invocations and avoids syncing worktree edits into `~/.cache/blood`.

### SQLite, FTS5 and CJK

- WAL (`PRAGMA journal_mode=WAL` returns `wal`) works. `sqlite3` 3.55.0 reads the resulting database, its FTS5 table and `bm25()` results.
- Partial unique index `CREATE UNIQUE INDEX ... WHERE topic IS NOT NULL AND status = 'active'` works: duplicate active `(scope, topic)` raises `Error.Constraint` with kind `Unique`; non-active duplicates and null topics are allowed. Schema DDL and FTS5 creation inside `transaction_immediate` work; `INSERT OR IGNORE` works; `DELETE FROM memories_fts WHERE rowid = ?` works for the default FTS5 table. A failed transaction rolls back all writes and leaves the handle usable.
- `set_busy_timeout(std.time.millis(n))` waits inside the engine: a 100 ms timeout raises `Error.Busy` after about 100 ms; a 5000 ms timeout waited about 900 ms for a writer to release. After `Error.Busy` on `BEGIN IMMEDIATE`, retrying `transaction_immediate` on the same handle works without reopening.
- `open_rw` itself can fail `database is locked` during concurrent first-run before the busy timeout is configured. Retrying open+init with exponential backoff is required; 10 rounds x 8 concurrent processes passed after that fix.
- FTS5 query syntax supported by bsqlite v0.0.27: quoted terms (with `""` escaping), implicit or explicit `AND`, and trailing `*` prefix (`"deploy"*`, `"部署"*`). `OR`, `NOT`, `NEAR`, parentheses/braces/`^`/`:`/`+`/`-` outside quotes fail with `Unsupported` or `Sql`, and column filters (`topic:deploy`) fail. System SQLite supports them, so this is a bsqlite limitation. `bm25()` works for single-term and AND queries.
- Consequence for search design: the PRD's OR-joined query fails with `unsupported SQLite feature`. Tested workarounds are per-term quoted `MATCH` queries merged in application code (keep the best bm25 rank per rowid, then sort by rank, `created_at DESC`, `id ASC`), or `AND` queries (for CJK bigrams, all bigrams of a substring co-occur, so AND works). The OR workaround needs one FTS query per term.
- CJK: `unicode61` treats contiguous Han as one token, so application bigrams in `cjk` are required. Two-character substrings hit through bigram tokens. Single-character queries only hit isolated single-character runs; prefix `"部"*` can also match raw long tokens starting with that character, but never a middle character. `LIKE '%char%'` works as a single-character fallback. Overlapping bigrams reconstruct a CJK run as the first bigram plus the suffix after the first character of each following bigram.
- Hostile inputs quoted term-by-term (quotes, `AND`/`OR`/`NOT`, `*`, brackets, punctuation) never produced SQL syntax errors; punctuation-only quoted terms yield zero rows.

### Scope and paths

- Scope detection with real git repositories, `git worktree add` (`.git` file with `gitdir:` + `commondir`), subdirectories and symlinked paths resolved to the same `repo:<16hex>` and the same `scope_label` read from `.git/config` `origin` URL. No-git fallback uses the resolved cwd and its basename.
- `Fs.create_dir_mode(..., 0o700)` creates missing components with 0700; concurrent first-run needs the retry/tolerate-exists handling used in the spike.
- Duplicate basename disambiguation and additional remote URL forms still need implementation tests.

### MCP stdio

- `2025-06-18` and `2025-11-25` `initialize` echo the requested handshake version exactly; `tools/list` returns exactly the 4 tools; pipelined `initialize` + `notifications/initialized` + `tools/list` works. EOF and broken stdout pipe exit 0. Every stdout line is valid JSON-RPC and stderr stayed empty.
- `initialize` requires `capabilities` and `clientInfo{name,version}`. On the `2026-07-28` modern era, `server/discover`, `tools/list` and `tools/call` work with `_meta` (`protocolVersion` + `clientCapabilities`), `tools/call` includes `resultType: "complete"`, and `initialize` with modern `_meta` returns `-32601 Method not found: initialize`.
- `mcp.stdio.Runner.next` flushes outbound frames before reading stdin. `Tool.Result` has public `content` and `structured` fields, so custom compact text and `structuredContent` can be returned together; the `.structured<T>()` helper sets JSON fallback text instead.
- Parameter validation with `std.json.Doc`/`DocNode` rejects wrong types (including floats for integer fields) and out-of-range values: tool-level `isError: true` with `invalid parameter: <name>`. Unknown tool and non-object `arguments` are JSON-RPC `-32602`; malformed JSON is `-32700`.
- Latency: initialize roundtrip p50 ~2.0 ms / p95 ~2.3 ms (target < 100 ms); first `brief` tool call on a 10k-row DB p50 ~36 ms / p95 ~42 ms.

### Concurrency and 10k performance

The 10k fixture has 7000 active memories (3000 two-row topic chains + 4000 loose notes) in the repository and global scopes plus 3000 superseded rows; the DB is 4.3 MB. Timings are end-to-end process wall time on `omarchy-dev` with the release build, N=25.

- 8 concurrent first-run `init` processes on a missing nested directory: 10 rounds x 8 processes all exited 0 after the open/init retry fix; `schema_version=1`, DB mode 0600, dirs 0700, WAL, `integrity_check=ok`.
- 8 writer processes x 100 `remember` calls on a shared/contended topic: 800/800 succeeded, 0 failures, 0 surfaced `Busy` (the 5000 ms busy timeout absorbed contention; wall time ~0.5 s), 800 rows, 41 active, 759 superseded, 41 FTS rows, 0 duplicate active topic groups, and all version chains were linear and acyclic.
- Throughput/recall with `recall_count` update: read-only `recall` p50 14.2 ms / p95 16.3 ms for one English term, 23.1/32.8 ms for two English terms (per-term OR emulation), 17.0/20.5 ms for a three-bigram CJK query. Adding the `recall_count` write via `open_rw` took 64.9/94.3 ms (fails the 50 ms p95 target); the same write via `open_rw_trusted` took 15.6/18.6 ms.
- `brief` on the 10k fixture: read-only open p50 25.0 ms / p95 28.7 ms; full `open_db` p50 33.9 / p95 37.4 ms. The query itself was about 20 ms; schema DDL and full `open_rw` admission cost the rest.
- Similarity check (`remember` topic drift): current full implementation p50 57.6 ms / p95 74.3 ms (internal similar query p50 50 ms / p95 58 ms), failing the < 10 ms target. FTS-only per-term floor without the scope join: 6 terms 18.3 ms, 2 terms 8.6 ms; scanning scoped active rows alone took 8.2 ms for 5081 rows.
- `remember` for a new topic via `open_rw` including the similarity query: p50 104.7 ms / p95 117.3 ms.
- Brief budget edge: when the first ordered item is a long Chinese pinned note exceeding `max_bytes: 512`, the spike emitted 0 items and only `(+N more, use recall)` (valid UTF-8, <= 512 bytes). With a short pinned item followed by long items it emitted the short item plus the footer (79 bytes). The rule for truncating or skipping an oversized item still needs to be specified.

### `membox connect` survey

- All five agents are installed on this host. Existing MCP configs: OpenCode `~/.config/opencode/opencode.json` (strict JSON today, JSONC supported by the client), Claude Code `~/.claude.json` (strict JSON, mode 0600, top-level `mcpServers`), Codex `~/.codex/config.toml` (TOML, `[mcp_servers.<name>]`). `~/.pi/agent/mcp.json` and `~/.cursor/mcp.json` do not exist yet and would be created; Pi's active `pi-mcp-adapter` also reads `~/.pi/agent/mcp.json`.
- OpenCode v2.7.0 canonical MCP shape is `mcp.servers.membox` with `type: "local"`, `command: ["membox", "mcp"]`, `environment`; direct `mcp.membox` (PRD Appendix A) is the deprecated legacy shape. Pi, Claude Code and Cursor use `mcpServers` entries with `command: "membox"`, `args: ["mcp"]`, `env`.
- The four existing global instruction files (`~/.config/opencode/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, `~/.pi/agent/AGENTS.md`) are magpie-managed (`<!-- magpie:begin -->` ... `<!-- magpie:end -->`), so an appended membox line risks being overwritten on sync. Cursor has no global `AGENTS.md`; its global rules are `~/.cursor/rules/**/*.mdc`.
- Blood `toml` package (pure Blood, add as a dependency) preserves comments and formatting, appends `[mcp_servers.membox]` + env subtable at EOF, re-parses, and is idempotent on re-edit.
- Blood `std.json` is strict JSON only: `ParseOptions` has no comments/trailing-comma mode, and no first-party JSONC editor exists. `Doc`/`Value`/`Cursor` offsets and `Writer.field_raw` support surgical span insertion for strict JSON; JSONC requires a custom scanner, CLI delegation, or the PRD's error-and-skip path.
- `Fs.write` (service method) is atomic and preserves an existing file's mode (needed for 0600 `~/.claude.json`); `Fs.write_atomic` creates a 0644 temp and replaces symlinks. `Fs.copy_file` preserves mode for backups.
- Backup timestamps need no external process: `Clock.wall()` -> `std.time.local()` -> `std.time.format_civil(..., "%Y%m%d-%H%M%S")` works and uses local time (`Asia/Tokyo` on this host); same-second collisions need `CopyOptions { overwrite: .FailIfExists, mode: .Preserve }` or skipping unchanged backups.

### `verify.Model` spike

- API shape in v0.0.27: `Spec.try_explore(options: verify.ExploreOptions)` returns `Explored` with `.verdict: Proof<A>` (no `report.verdict`); `ExploreOptions` has no default argument; `Proof.Proved` carries `stats: ProofStats`, an enum (`ProofStats.Graph { states, edges, depth, folded, sccs, fair }` or `ProofStats.Linear { ... }`); `Proof.Bounded { states, edges, depth, reason }` is flat. Symmetry is opted into via `verify.spec(model).fold()` + `impl verify.Symmetric<S>`, not an option field.
- Full model (2 scopes, 2 topics + null topic, 2 notes, pin choices, max 4 memories; actions Remember/RememberRetry/Pin/Forget/Read) is provable: 2 memories -> `Proved` in 2,257 states (26-120 ms); 3 memories -> 99,857 states (1.6-3.0 s); 4 memories -> 4,258,449 states / 89,169,494 edges at depth 9, 86-115 s with `--dev` and ~31-37 s with `--release`, peak RSS ~1.86 GB, requiring `max_states` around 20,000,000. With `max_states: 200000` the 4-memory walk returns `Bounded` (hard truncation, not a partial proof).
- Mutation checks catch all three invariants (two active same topic, bad `supersedes_id` target, terminal row visible in read results) with `.Violated`; a vacuity probe that removes an invariant audit lets the corresponding mutant pass `Proved`, so non-vacuity must be tested explicitly.
- Symmetry folding is not useful here: folded cap-2 takes the same wall time as exact exploration, and cap-3 hits the 32,768 concrete-state limit (`Unknown / BudgetExceeded`).
- `deadlock: true` is vacuous in this model because `Read` is always legal; at cap 3, 16,064 of 99,857 states have no mutating action (all rows terminal and table full).
- `verify` must be a test-only dependency; the pure core cannot import it in non-test files, so core transitions live in a normal module and `impl verify.Model` lives in `*_tests.blood`. `blood test` defaults to a 30 s per-test timeout, so the 4-memory walk needs an explicit `--timeout`.

## Documentation & Design Background

- [PRD.md](PRD.md) -- full product definition and acceptance gates.
- [GLOSSARY.md](GLOSSARY.md) -- canonical domain vocabulary.
- [docs/adr/](docs/adr/) -- architecture decision records (`0001` through `0007`, including release and distribution).
- [CHANGELOG.md](CHANGELOG.md) -- release notes.

## License

Licensed under the [MIT License](LICENSE) (`Copyright (c) 2026 Scott Chen`).

