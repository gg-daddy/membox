# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - Unreleased

### Added

- Single-binary local shared memory CLI written in Blood v0.0.27 with zero C FFI:
  bare `membox` opening brief, `remember`, `recall`, `forget`, `history`,
  `connect`, `mcp`, `--version`, and `--help`, with `--json` output across
  commands.
- Stdio MCP server (`membox mcp`) exposing `brief`, `remember`, `recall`, and
  `forget`, supporting legacy (`2025-06-18`, `2025-11-25`) and modern
  (`2026-07-28`) protocol handshakes, pipelined requests, clean EOF, and broken
  stdout pipe exits.
- `membox connect` setup command detecting OpenCode, Pi, Claude Code, Codex,
  and Cursor, preserving unrelated config keys/comments and file modes (0600 on
  `~/.claude.json`), creating timestamped backups, skipping magpie-managed
  instruction files, and supporting `--dry-run`, `--yes`, and `--json`.
- Zero-config SQLite WAL store created on first use (`0700` directory, `0600`
  database), repository scope detection shared across `git worktree` checkouts,
  `busy_timeout` plus backoff retry, and FTS5 recall with CJK bigram search,
  single-character CJK fallback, and topic-drift similarity hints.
- Formal lifecycle verification via `verify.Model` (exhaustive 4-memory proof
  with invariant mutation checks and vacuity control), `std.Tape` property
  tests, multi-process concurrency stress tests, binary E2E verification, and
  a 10,000-memory latency benchmark.
- Single runtime version constant (`MEMBOX_VERSION`) shared by CLI and MCP
  `serverInfo.version`, enforced by static checks and live E2E assertions.
- MIT `LICENSE`, bilingual documentation (`README.md` and `README.zh-CN.md`),
  `docs/adr/0007-release-and-distribution.md`, and release/distribution tooling
  targeting `macos-arm64`, `linux-x86_64`, and `linux-arm64`.
