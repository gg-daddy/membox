# Coding Standards (Review Judgement Calls)

Mechanical checks live in `scripts/check.sh` and `.githooks/pre-commit` (ASCII-only files, zero C FFI/banned packages, `tests/holdout/` protection, legacy Blood syntax bans, strict `blood lint` with 0 findings, `--dead`, and staged `gitleaks`). This document lists only the judgement rules reviewers check on diffs.

1. **ADR synchronization**: Whenever responsibilities move across files or seams described by an accepted ADR, amend the affected file in `docs/adr/` (with an `Amended` note) in the same commit.
2. **10k hot-path SQLite discipline**: Avoid unindexed full-table scans on `brief`, `recall`, and `remember`. Prefer leading-column seeks on `ix_scope_status` or bounded `LIMIT` queries, escape `\`, `%`, and `_` with `ESCAPE '\'` for literal `LIKE` patterns, and run `just verify` whenever SQL in `src/store.blood` or `src/search.blood` changes.
3. **Seam-anchored tests**: Keep tests on the four top-level seams (`cli_run_in`/`mcp_run_in`, `connect_main`, `store_*`, pure `model`). Never add test-only bypass fields or fault-injection flags to production types when injectable effects (`std.sys.Random`, `std.sys.Clock`, `std.sys.MemFs`) already exist.
4. **Explicit CLI stdout error exits**: Treat `BrokenPipe` as exit `0` for shell pipelines, and report real non-`BrokenPipe` stdout `IoError` failures to stderr with exit code `1`.
5. **Idiomatic Blood 0.0.27 consistency**: Match `~/.config/opencode/skills/blood/SKILL.md` in touched hunks (char literals over hex ASCII bytes, `to_*` for owned conversions, bare `return`, `+= 1`).
