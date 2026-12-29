# Architecture

Asuka is a personal OpenCode harness. OpenCode is the host and the only agent runtime; everything in this repo is configuration, prompt text, plugins and tooling layered on top of it. Nothing here replaces OpenCode's loop, and no component calls an LLM of its own.

## The big picture

```
OpenCode host
├── opencode.json / cli.json / acp.jsonc   configuration
├── agents/                                asuka (router) + subagents
├── plugins/
│   ├── board/                             coordination layer (board, tasks, worktrees, gates)
│   ├── gui/                               V2 plugin.toml GUI board panel (read-only, frozen goal block)
│   ├── opencode-memo/                     memo glue (memory and skills)
│   ├── read-shell/                        read_shell, the router's only command path
│   ├── reload/                            reload tool, 30 s restart cooldown lock
│   ├── sessions/                          session_list/read/metrics/prompt/promote
│   └── vision/                            image description for text-only models
├── skills/                                on-demand SKILL.md workflows
├── commands/                              slash commands
└── scripts/                               Python: doc checks, sync, model routing
```

Installed, the tree is copied into `~/.config/opencode` and OpenCode autoloads it: plugins from `plugins/<name>/`, agents from `agents/`, skills from `skills/*/SKILL.md`.

## The host and the configuration tree

OpenCode owns sessions, the tool loop, the model provider and the MCP transport. The harness only shapes them:

- `opencode.json` sets `shell: bash`, the plugin registry, `default_agent: asuka`, `experimental.subagent_depth: 2`, disables the built-in `build`, `plan` and `explore` agents, allows `webfetch`/`websearch` globally (`opencode.json:35-46`), turns automatic compaction off, and declares three remote MCP servers.
- `cli.json` is UI preference only (sidebar, thinking display, verbosity, tabs, terminal title, devtools, image preview).
- `acp.jsonc` configures the compression plugin (thresholds, nudge growth, preserved recent messages).

See `docs/configuration.md` for the fields that matter.

## The agent layer

`agents/` holds five definitions. `asuka` is the router and the only primary agent; `planner`, `worker`, `reviewer` and `researcher` are subagents (`docs/agents.md` covers each role and permission set).

The router delegates through OpenCode's `subagent` tool. Every call is `subagent(agent, description, prompt)`, and every prompt starts with a board header. `experimental.subagent_depth: 2` allows a subagent to spawn one level further, which is what lets the board run a reviewer under a task without unbounded nesting.

`explore` and `general` are OpenCode built-ins. `explore` is disabled in `opencode.json`; `general` stays available with `external_directory` allowed as the fallback specialist.

## The board plugin as the coordination layer

`plugins/board` is the heart of the harness. It is a file-backed multi-agent board: messages, a task queue with worktree isolation, liveness detection, and review/status gates. It has no server and no database; state is plain JSON on disk, written under a lock with atomic renames, and one in-process scheduler tick (1 s) drives promotion and liveness.

It is both a set of tools (`board_attach`, `board_post`, `board_goal_set`, `board_goal_amend`, `board_task_create`, `board_task_attach`, `board_verdict`, `board_digest`, ...) and a set of OpenCode hooks (`execute.before`, `execute.after`, `context`, `event`, `tool.transform`, scheduler). The hooks are where admission, auto-attach, the review gate, the status gate and the frozen Goal Headline block live. The board goal (`{version, headline, constraints, updated_at, source_prompt, expanded, expansion}`) is main-only: `constraints` caps at 12 items of 200 characters, `source_prompt` stores the raw user prompt verbatim up to 4000 characters, and `expansion` is `{architecture, non_goals, open_gaps}` with each array capped at 12 items of 200 characters. Active tasks stamped under an older goal version are reported as `goal_stale`. `max_workers` is 8 with parallel fan-out up to max_workers and depth-2 orchestration. `docs/board.md` covers the lifecycle; `plugins/board/docs/` is the plugin's own design record.

## Orchestration in one picture

The router is the only dispatcher. It creates tasks, spawns children whose prompt starts with a board header, polls the board, verdicts and integrates. Workers and reviewers never dispatch each other; the board hooks sit between every call.

```mermaid
flowchart LR
    U[user] --> R[asuka router]
    R -->|board_task_create, subagent| W[worker session]
    R -->|reviewer dispatch| V[reviewer session]
    W -->|STATUS, ASK, RESULT| B[(board root state)]
    V -->|board_verdict| B
    R -->|board_read, board_digest| B
    R -->|board_verdict, board_merge| B
    B -->|admission, review gate, status gate| W
    B -->|scheduler tick, promoteReady| B
```

The loop is: digest, dispatch while a slot is free, poll with a cursor, handle ASK or RESULT, verdict, merge, remove the worktree, digest again. `docs/swarm.md` walks that loop; `docs/board.md` defines each state and tool.

## Subagent sessions

A subagent is a child OpenCode session with its own context window, spawned by the router. The board binds it to a task by header, moves it into a worktree and seeds its cursor. The `sessions` plugin extends this with `session_prompt` (create or continue a sidekick child), `session_promote` (turn a subagent into a full session in place, user-triggered), and read-only `session_list` / `session_read` / `session_metrics` for oversight.

Promptable children differ from one-shot subagents: they get `parentID` set to the caller, appear in the GUI Sessions list, and can be continued by id.

## Worktrees

Each board task owns a worktree, so parallel lanes never write the same files. The board supports four worktree types:

- **git**: a real `git worktree` checkout on a per-lane branch.
- **shadow**: a bare repo under the board state dir, used when the project has no usable working tree.
- **read**: read-only, for planners and reviewers.
- **direct**: no isolation, for recovery or config edits outside a git project.

Worktree identity is the key `wt-<task-id>` (or a slug), and the header `[<task-id>;<worktree-id>]` carries it. The board creates, removes and (with `board_merge`) integrates them; a worker never merges its own branch.

## MCP servers

Declared in `opencode.json` under `mcp.servers` (`opencode.json:50-65`), exactly three remote servers:

| Server | URL | Purpose |
| --- | --- | --- |
| `context7` | `https://mcp.context7.com/mcp` | up-to-date library documentation |
| `grep_app` | `https://mcp.grep.app` | GitHub code search |
| `composio` | `https://connect.composio.dev/mcp` | Composio tool integrations |

Memo is a separate local plugin MCP (`plugins/opencode-memo/plugin.js:32-35`, default `MEMO_ENDPOINT` `http://localhost:8000/mcp` with Bearer `MEMO_TOKEN`); it is not in `opencode.json`. With the local server attached, the router reaches its 8 MCP tools through Code Mode: `execute` → `search({query:"memo"})` → `tools.memo_<tool>` (`agents/asuka.md:74-87`, `optimization/harness/memo_stub.py:24-33`); `skill_create` is registered plugin-side (`plugins/opencode-memo/hooks.js:296-348`). When the local server is not running or the token is rejected, `onSessionStart` warns and returns `{stale:true,warning}` while the frozen orientation block still renders; the session fails open, but persistent reads/writes and `skill_sync` are unavailable until the server starts and memo remains the valid durable store (`plugins/opencode-memo/hooks.js:273-289`, `plugins/opencode-memo/plugin.js:49-55`, `:76-83`).

## Plugins

| Plugin | What it does |
| --- | --- |
| `board` | coordination: messages, tasks, worktrees, gates, liveness, digest |
| `gui` | V2 `plugin.toml` GUI board panel and cache status (contract 1.22, read-only; frozen Goal Headline block, `GOAL SUGGESTED` advisory, `goal_stale` badge) |
| `opencode-memo` | local plugin MCP for memo (`http://localhost:8000/mcp` default): `skill_create` tool, orientation block, reminders |
| `read-shell` | `read_shell`, an allowlisted read-only POSIX-style command tool for the router (in-process `node:fs` verbs plus `spawn(shell:false)` native `rg`/`git`/`node --check`, 10s default / 30s max timeout, 32 KiB cap, no pipes or redirects) |
| `reload` | `reload` tool: schedules a detached `opencode service restart` with a 30 s cooldown lock (`plugins/reload/README.md:1-68`) |
| `sessions` | session listing, reading, metrics, prompting and promoting |
| `vision` | describes image attachments for text-only models via a hidden vision session |

Registry plugins from `opencode.json` add the rest: `superpowers`, `billion-context` (compression) and `@dietrichgebert/ponytail` (response style).
