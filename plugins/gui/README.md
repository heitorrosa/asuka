# gui (experimental, OpenCode V2)

A read-only V2 GUI plugin that adds a **Board** panel and a cache-status slot to
the OpenCode Desktop and web host, plus the cache/board TUI (`./tui`). Status:
experimental, not published.

The GUI half is a `plugin.toml` manifest loaded by the OpenCode Desktop and web
host; the server half registers a board snapshot RPC. The legacy Electron
`@opencode/plugin/gui` bundle format is ignored by V2 with a warning, and there
is no dual-host mode.

## What it does

- `gui/plugin.toml` declares contract `"1.22"`, `entry = "init.ts"`,
  `app = "app.ts"`, `capabilities = ["server-rpc"]` and a global `gui` store.
- `src/index.ts` (server part) registers the `"gui".snapshot` RPC defined in
  `src/rpc.ts` using JSON Schema. Given `sessionID`, it sanitizes the key to
  `[A-Za-z0-9_-]{0,128}`, reads `~/.local/share/opencode/board/bind.json`,
  `<root>.tasks.json` and `<root>.json` on the local machine, and returns
  `{ root, tasks, messages }` plus an optional `goal`
  `{version, headline, constraints, updated_at, expanded, source_prompt, expansion}`
  extracted from the board goal (`source_prompt` capped at 4000 chars,
  `constraints` and each `expansion` list `{architecture, non_goals, open_gaps}`
  capped at 12 strings of 200 chars). Active tasks (`queued`, `ready`,
  `dispatching`, `running`, `review`) whose `goal_version` is older than
  `goal.version` get `goal_stale: true`.
- `gui/init.ts` calls `defineWindow(setup(ctx: WindowContext))` once per window,
  adds a `composer.toolbar` cache-status slot (its popup sits at
  `window.overlay`) and the `board` instance panel with a pinned `board` tab
  (`list() => [{ instance: "board", title: "Board", pinned: true }]`), and
  renders them with declarative `ui.*` nodes and `view.Memo`. Both renderers
  sync the routed `sessionId` on every render (outside `view.Memo`), refresh
  immediately on a session change and never call the snapshot RPC with an empty
  session id. The window half calls
  `Server.RpcAsync("gui", "snapshot", { sessionID })` for board data and uses
  `task.delay` polling (never `*Async` inside a synchronous render callback).
  Cache status reads `GET /api/session` and `GET /api/session/<id>`, unwrapping
  V2 `{ data: [...] }` / `{ data: {...} }` envelopes (bare arrays/objects are
  still accepted).
- `gui/app.ts` calls `defineApp(setup(ctx: AppContext))` once per process.
- The Board panel shows Columns and Pipeline views, status-coloured task
  cards and a detail popup with related messages and an open-session action.
  Above the views it renders the `## Goal (v<N>)` block (headline, up to 12
  constraints, the source prompt, and Architecture / Non-goals / Open gaps
  sections from the expansion) when an expanded goal is attached, or the
  exact `[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work.` advisory;
  active tasks stamped under an older goal version get a `stale` badge and popup
  `goal` row. The cache-status slot polls the session list and main/child
  session details every 15s for a token, cost and hit-rate summary with a click
  popup.
- Nothing is written back: no task-state or goal mutations, no `board_*` tool
  calls, no resume, cancel or verdict controls (a separate standalone browser
  page is described under [Web viewer](#web-viewer)).

## Exports

`package.json` maps:

| Export | Target | Role |
| --- | --- | --- |
| `.` | `./src/index.ts` | V2 server part (`Plugin.define`, `"gui".snapshot` RPC) |
| `./gui-experimental` | `./gui/plugin.toml` | V2 GUI manifest loaded by the host |
| `./tui` | `./tui.js` | cache-hit bar + board TUI (`./dist/tui.js`) |
| `./rpc` | `./src/rpc.ts` | RPC contract for `"gui".snapshot` |

`./tui` and `dist/tui.js` are unchanged: the Bun/opentui cache-hit bar and
board TUI keep working independently of the GUI plugin.

## Install (local directory)

The Desktop app loads the GUI entry from its own background server, so the
plugin must be listed in the global `opencode.json(c)`:

```jsonc
{
  "plugins": ["./plugins/gui"]
}
```

A single `gui` entry supplies the V2 server part, the GUI manifest and `./tui`;
do not add a separate TUI entry. `./gui-experimental` resolves through
`package.json` exports to the manifest `gui/plugin.toml`.

There is no bundle build step: the host loads `plugin.toml` and its TypeScript
sources directly. The committed `dist/tui.js` backing `./tui` is not rebuilt by
the GUI plugin.

## Known limits

- **Experimental.** Depends on the V2 `plugin.toml` / contract `"1.22"` host
  loading path; legacy Electron `.cjs` bundles are not loaded.
- **Read-only.** No task-state writes, no `board_*` mutations, no resume,
  cancel or verdict controls.
- **Local server state.** `"gui".snapshot` reads the board JSON files on the
  local machine through the `server-rpc` capability; it does not proxy board
  state from a remote host. The snapshot exposes the capped goal fields
  (`source_prompt` up to 4000 chars and `expansion` lists up to 12 x 200 chars).
- **Desktop and web host.** The `gui/` script folder is self-contained (all
  relative imports stay inside `gui/`), so it loads in the OpenCode Desktop and
  web host through `./gui-experimental` (`gui/plugin.toml`) with `server-rpc`
  against the local server. Both hosts render the panel when the server serves
  the plugin (older wasm32 docs say the browser web build does not load
  third-party folders). For a standalone browser view of the same board, use
  the [Web viewer](#web-viewer).

## Web viewer

`web/server.mjs` is a dependency-free Node proxy page offering an optional
standalone browser view of the same board. It is a standalone page, not
embedded in the OpenCode web chrome:
`GET /` serves `web/index.html` (plus `/app.js`, `/style.css`), and it proxies
`GET /api/sessions`, `GET /api/sessions/<id>` and `POST /api/snapshot` to the
local opencode server using HTTP basic auth.

Run it from the repo root:

```
node plugins/gui/web/server.mjs
```

- `PORT` — listen port, default `4317`, bound to `127.0.0.1`.
- `OPENCODE_URL` — upstream opencode server, default `http://127.0.0.1:49374`.
- `OPENCODE_PASSWORD` — basic-auth password; when unset, the `password` field
  of `~/.config/opencode/service.json` is used.

Open `http://127.0.0.1:4317`. The page is read-only and renders the session
picker, the kanban / pipeline / done task views, the frozen `## Goal (v<N>)`
block (headline, constraints, source prompt and expansion lists; with the
`GOAL SUGGESTED` advisory when no expanded goal is attached),
related messages and the task detail popup, plus the cache-status summary with
its popup. Board data refreshes every 12s; session and cache polls run every
15s.
