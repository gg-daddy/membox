# ADR-0009: Per-call MCP project resolution

- Status: Accepted
- Date: 2027-01-02
- Related: [v0.2 spec](../specs/v0.2.md); ADR-0005 amendment (Magpie router `direct`); PRD §10

## Context

`membox mcp` in v0.1 detects Scope once at startup from the process cwd. A shared MCP router therefore attributes calls to the router's working directory. Blood v0.0.27 `mcp` explicitly omits `roots`, and server-side `jsonrpc` classifies an incoming client response (a JSON-RPC message with no `method`) as `Invalid`; there is no public server-to-client request API. Supporting `roots/list` now would require bypassing `mcp.Session` framing.

## Decision

- Add optional string `path` to all four MCP tools (`brief`, `remember`, `recall`, `forget`). `tools/list` must still contain exactly those four tools; unknown parameter keys remain rejected.
- Per-call resolution order in v0.2 is only:
  1. explicit `path`, which must be a non-empty absolute path naming an existing directory (canonicalized with `Fs.resolve`);
  2. the server process startup cwd (the cwd captured when the MCP session/server is initialized), canonicalized the same way.
  Compute Scope from that directory per ADR-0008. Cache by canonical directory within the session; keep DB path resolution once per session and Scope/`Workspace` selection per call.
- Do not issue `roots/list` and do not add custom stdio framing in v0.2. `roots/list` is deferred until Blood `mcp` supports server-to-client requests and reading client responses. When that capability exists, a future ADR may place client-declared `roots` between explicit `path` and `cwd`.
- Invalid or non-existent `path` (including relative paths and regular files) returns MCP `isError: true` with `invalid parameter: path`; CLI invalid `--path` exits 2. Explicit `path` validation applies even when `scope = "global"`.
- Structured results report `resolved_by` (`"path"` or `"cwd"` in v0.2; `"roots"` is reserved for a future implementation) and the resolved Scope information. `scope` keeps its v0.1 meaning; `path` selects which repository `repo` means.
- CLI accepts `--path <dir>` on bare `membox` (brief), `remember`, `recall`, `forget`, and `history`, with the same validation and resolution meaning. List numbers for `forget` and `history` resolve only against the brief of the resolved project and channel.
- Keep `magpie library mcp router membox direct` for `membox` in v0.2. Optional `path` is an explicit per-call override/fallback, not a reason to switch to a shared router: prompting 8+ heterogeneous Magpie agents to pass `path` on every call is less reliable than `direct`.

## Consequences

- Agents and wrappers that pass `path` can target a project even when their server process started elsewhere; callers that omit `path` get v0.1 cwd behavior.
- `resolved_by` makes routing mistakes inspectable, and list-number targets cannot accidentally cross repositories or channels.
- Switching from `router direct` to a shared router requires a future decision backed by working roots support or demonstrated agent `path` discipline; ADR-0005's `direct` guidance remains in force for v0.2.
