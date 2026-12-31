# membox

`membox` is a single-binary local shared memory CLI and stdio MCP server for coding agents, written in Blood v0.0.27.

## Read first

- `PRD.md` — product specification and acceptance gates.
- `README.md` — user-facing summary and `Verified on Blood 0.0.27` capability record.
- `GLOSSARY.md` — canonical domain vocabulary.
- `docs/adr/` — architecture decisions (FTS search, DB writes, model checking, connect).
- `CODING_STANDARDS.md` — review judgement calls (mechanical checks live in `scripts/check.sh`).

## Working rules

- Read `~/.config/opencode/skills/blood/SKILL.md` and run `blood guide` before writing Blood code.
- Inner loop: `just check && just test-fast` (or `blood test <file>`); full gate before pushing: `just verify` (runs `blood test --release --timeout 300`, single `blood build`, `verify_e2e.py --bin`, `bench_10k.py --bin`).
- In parallel git worktrees, set `BLOOD_DB=/tmp/<unique-dir>` outside the checkout (see `README.md` "Verified on Blood 0.0.27"); enable local hooks once with `just install-hooks`.
- Do not use C FFI (no `.Ffi`, `bsqlite.cabi`, `mcp.http`, TLS/crypto).
- Keep commands, code, JSON and SQL ASCII (English); user-facing docs may be Chinese.
- Keep `tests/holdout/` untouched; holdout scenarios belong to Scott.
- Small commits per stage; push to `origin main` once checks pass.

## Agent skills

### Issue tracker

Issues and specs live in GitHub Issues on `gg-daddy/membox`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout: `GLOSSARY.md` at repo root and ADRs in `docs/adr/`. See `docs/agents/domain.md`.
