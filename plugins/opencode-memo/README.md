# opencode-memo (memo v3 plugin — Bun, zero deps)

Thin glue: the memo container is the sole writer (M-032). This plugin NEVER
opens `memo.db` — every call goes over the MCP endpoint.

## Config (environment)

Memo is not declared in `opencode.json` under `mcp.servers`; `opencode.json:50-65`
lists only `context7`, `grep_app` and `composio`. Env: `MEMO_ENDPOINT`
(default `http://localhost:8000/mcp`), `MEMO_TOKEN` (Bearer, required for `--http`)
(`plugins/opencode-memo/plugin.js:32-35`, `plugins/opencode-memo/hooks.js:12-13`,
`plugins/opencode-memo/hooks.js:52-64`).

Remote/web harnesses: same endpoint with the tunnel URL. With the local server
attached, Code Mode `execute` → `search({query:"memo"})` exposes 8 MCP tools as
`tools.memo_<tool>` (`optimization/harness/memo_stub.py:24-33`,
`plugins/opencode-memo/hooks.js:355-359`): `memory_search`, `memory_save`,
`memory_delete`, `skill_sync`, `skill_get`, `skill_put`, `skill_update`,
`skill_install`. `tools.skill_create({name,description,body})` is harness-side
(`plugins/opencode-memo/hooks.js:296-348`).

## Hooks

- `transform`: appends `templates/hermes-block.md` (§26.1 verbatim) or the
  `FALLBACK_BLOCK`. Pure string op, no MCP call
  (`plugins/opencode-memo/hooks.js:23-28`, `plugins/opencode-memo/hooks.js:260-269`).
- `onSessionStart`: reads `memo://summary` + `skill_sync(harness:"opencode",
  known)`; applies deltas **deletes-then-writes** (a rename arriving as
  delete+write must not leave both copies). Failure (down / bad token / tunnel
  expired) → warn + `{stale:true,warning}`, and the frozen orientation block
  still renders with queued reminders; **the session never fails because memory
  is down** (M-026). Persistent reads/writes and `skill_sync` are unavailable
  until the server starts; memo remains the valid durable store
  (`plugins/opencode-memo/hooks.js:273-289`, `plugins/opencode-memo/hooks.js:446-454`,
  `plugins/opencode-memo/plugin.js:49-55`, `plugins/opencode-memo/plugin.js:76-83`).
- `onAfterWrite`: only `skills/**/SKILL.md` → parses frontmatter
  (`name`, `description`) + body → `skill_put` with `source='local-hook'`,
  debounced 2s per path; failures logged, never thrown. Equal bodies are a
  server-side no-op, so the common case converges silently.

## Single truth direction

File/row disagree → the hook overwrites the FILE, never the row.
Single write path: memories → `memory_save`; skills → local file then
`skill_put` (row first, file second; the next sync repairs the file, M-022).
`skill_create` writes `SKILL.md` locally and defers the server push when offline
(`plugins/opencode-memo/hooks.js:327-346`).

## Notes

- Tool names are `skill_*`-prefixed; they never collide with opencode's
  native bare `skill` / `skill_create` / `skill_list` (M-018).
- Tunnels: experiments → `cloudflared tunnel --url http://localhost:8000`;
  settled use → named tunnel to `http://memo:8000`. The URL is PUBLIC —
  unauthenticated `--http` is a review-blocking bug (M-030a).
