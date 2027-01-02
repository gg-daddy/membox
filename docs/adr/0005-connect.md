# ADR-0005: `membox connect` client formats and safe edits

- Status: Accepted
- Date: 2026-12-30
- Related: PRD §9.2, Appendix A; README "`membox connect` survey"

## Context

Host survey (2026-12-30, commit 9ac1762) found all five agents installed with divergent config formats: OpenCode v2.7.0 canonical `mcp.servers.<name>`, deprecated direct `mcp.<name>`; Pi/Claude Code/Cursor use `mcpServers` entries but both Claude (`~/.claude.json`, mode 0600, account fields) and Cursor differ; Codex uses TOML. Pi and Cursor config files do not exist yet on this host. All four existing global instruction files are magpie-managed; Cursor has no global AGENTS.md. Blood `toml` preserves comments/formatting and is idempotent; `std.json` is strict JSON only with no JSONC/comment-preserving editor; `Fs.write` preserves existing modes while `Fs.write_atomic` resets to 0644 and replaces symlinks.

## Decision

- Dependencies: add pure-Blood `toml` (`blood pkg add toml`) to `package.blood` for Codex config editing.
- Canonical agent targets and `MEMBOX_AGENT` slugs:
  - OpenCode: `~/.config/opencode/opencode.json` (or existing `.jsonc`; honor `OPENCODE_CONFIG` if set), `mcp.servers.membox` with `{type:"local", command:["membox","mcp"], environment:{MEMBOX_AGENT:"opencode"}}`; update PRD Appendix A to V2 shape and preserve legacy `mcp.<other>` entries untouched.
  - Pi: `~/.pi/agent/mcp.json` (or `PI_CODING_AGENT_DIR`), top-level `mcpServers.membox` with `{type:"stdio", command:"membox", args:["mcp"], env:{MEMBOX_AGENT:"pi"}}`; do not edit `mcp-adapter.json`.
  - Claude Code: `~/.claude.json` (or `CLAUDE_CONFIG_DIR/.claude.json`), top-level `mcpServers.membox` with `{type:"stdio", command:"membox", args:["mcp"], env:{MEMBOX_AGENT:"claude-code"}}`; preserve mode 0600.
  - Codex: `~/.codex/config.toml` (or `CODEX_HOME`), `[mcp_servers.membox]` (`command`, `args`) plus `[mcp_servers.membox.env]` `MEMBOX_AGENT="codex"` via `toml.edit` batch Set ops.
  - Cursor: `~/.cursor/mcp.json` (homedir-hardcoded in Cursor CLI), top-level `mcpServers.membox` with `{type:"stdio", command:"membox", args:["mcp"], env:{MEMBOX_AGENT:"cursor"}}`.
- Detection: consider an agent present when its binary is on PATH or its config directory/file exists; honor path override env vars above; report not installed otherwise. `--dry-run` prints files, redacted snippets and backup paths without modifying anything; `--yes` skips prompts.
- JSON edits: strict JSON via `std.json` validation plus surgical byte-span insertion (`Doc`/`Cursor` offsets or raw object spans) preserving all unrelated bytes/order; JSONC (comments/trailing commas) is not parsed in v0.1 — leave the file untouched and report the parse error (PRD §9.2.4), recommending manual edit or JSON conversion.
- TOML edits: catch `toml.EditError` and leave the file untouched on failure; batch edit is idempotent.
- Writing and backups: resolve the real target first; write with `Fs.write` (mode-preserving atomic service) rather than `Fs.write_atomic`; skip if the `membox` registration and env already match (no backup on no-op). Back up existing files to `<file>.membox-bak.<YYYYMMDD-HHMMSS>` using local `std.time.local(Clock.wall())` + `format_civil("%Y%m%d-%H%M%S")`, copying with `CopyOptions { overwrite: .FailIfExists, mode: .Preserve }`; fail/skip cleanly on same-second collision. Missing config files are created without a backup.
- Instruction line: when the user accepts, append `At session start, call the membox "brief" tool and follow what it says.` with a newline guard. For OpenCode/Pi/Claude/Codex, back up the file and append; if the file contains a `<!-- magpie:begin` marker, skip modifying it and print a clear warning that the line must be added in magpie's Library source (to avoid silent overwrite). For Cursor, create/update `~/.cursor/rules/membox.mdc` with frontmatter `description: membox opening brief` and `alwaysApply: true` containing the line; do not invent `~/.cursor/AGENTS.md`. Never follow the line append across symlinks without resolving first.
- After writing Cursor config, print a hint about Cursor CLI MCP approval (`cursor-agent mcp enable membox`) because user-scope approval behavior is not conclusively verified.
- Amended (2026-12-31): when registering `membox` through Magpie's Library on hosts with Magpie's MCP Router enabled, switch it to `direct` (`magpie library mcp router membox direct`) rather than the default `shared` hub so each agent launches `membox mcp` in its own project working directory and repository **Scope** detection stays accurate.
- **Amended (2027-01-02, v0.2):** Per [ADR-0009](0009-per-call-mcp-project-resolution.md), [ADR-0013](0013-cli-operations-and-magpie-connect.md), and [v0.2 spec](../specs/v0.2.md) (Q1/Q2):
  - The `direct` advice above **remains required for `membox` in v0.2**. Optional per-call `path` does not make shared router reliable because `roots/list` is unsupported by Blood v0.0.27 `mcp` and 8+ heterogeneous agents cannot be relied on to pass `path` every call. `path` is an explicit override/fallback only.
  - `connect` gains `--magpie auto|on|off`. Magpie is detected when `magpie` is on PATH or `~/.config/magpie/library` exists. In Magpie mode, `connect` never edits Magpie-owned agent configs, Magpie-managed instruction files, or `~/.config/magpie/library/instructions.md`, and never runs `magpie` itself (including on `--dry-run`). Instead it prints exact guidance: `magpie library mcp add membox <cmd args...> agents=agy,antigravity,claude,codex,dsh,hermes,kimi,opencode,pi`, `magpie library mcp router membox direct`, `magpie library mcp here membox <local-cmd args...>` (per-machine binary override for macOS vs Linux), optional `magpie library mcp pin membox brief,remember,recall,forget` only for someone keeping a shared router, and instruction guidance `magpie library instructions set <file|->`, `magpie library sync`, `magpie library instructions memory [on|off]`.
  - The standalone ADR-0005 edit/backup rules still apply to non-Magpie-owned files, and `--magpie off` never bypasses the `<!-- magpie:begin` instruction guard. Switching instruction summary to `membox export --summary` or toggling Magpie built-in memory off is deferred to v0.3.

## Consequences

- `connect` can be implemented without C FFI or external processes; JSONC users get an explicit, safe skip in v0.1.
- Tests must use isolated fake `HOME`/env directories and cover `--dry-run`, backup naming/mode preservation, idempotent reruns, unrelated config preservation, malformed config skip, missing config creation, symlink resolution and magpie-managed instruction-file skip.
