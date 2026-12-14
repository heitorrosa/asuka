# Architecture

Asuka is a personal OpenCode harness. OpenCode is the host and the only agent runtime; everything in this repo is configuration, prompt text, plugins and tooling layered on top of it. Nothing here replaces OpenCode's loop, and no component calls an LLM of its own.

## The big picture

```
OpenCode host
├── opencode.json / cli.json / acp.jsonc   configuration
├── agents/                                asuka (router) + subagents
├── plugins/
│   ├── board/                             coordination layer (board, tasks, worktrees, gates)
│   ├── gui/                               read-only Board panel for OpenCode Desktop
│   ├── opencode-memo/                     memo glue (memory and skills)
│   ├── read-shell/                        read_shell, the router's only command path
│   ├── sessions/                          session_list/read/metrics/prompt/promote
│   └── vision/                            image description for text-only models
├── skills/                                on-demand SKILL.md workflows
├── commands/                              slash commands
└── scripts/                               Python: doc checks, sync, model routing
```

Installed, the tree is copied into `~/.config/opencode` and OpenCode autoloads it: plugins from `plugins/<name>/`, agents from `agents/`, skills from `skills/*/SKILL.md`.

## The host and the configuration tree

OpenCode owns sessions, the tool loop, the model provider and the MCP transport. The harness only shapes them:

- `opencode.json` sets `shell: pwsh`, the plugin registry, `default_agent: asuka`, `experimental.subagent_depth: 2`, disables the built-in `build`, `plan` and `explore` agents, denies `webfetch`/`websearch` globally, turns automatic compaction off, and declares the MCP servers.
- `cli.json` is UI preference only (sidebar, thinking display, verbosity, tabs, terminal title, devtools, image preview).
- `acp.jsonc` configures the compression plugin (thresholds, nudge growth, preserved recent messages).

See `docs/configuration.md` for the fields that matter.

## The agent layer

`agents/` holds five definitions. `asuka` is the router and the only primary agent; `planner`, `worker`, `reviewer` and `researcher` are subagents (`docs/agents.md` covers each role and permission set).

The router delegates through OpenCode's `subagent` tool. Every call is `subagent(agent, description, prompt)`, and every prompt starts with a board header. `experimental.subagent_depth: 2` allows a subagent to spawn one level further, which is what lets the board run a reviewer under a task without unbounded nesting.

`explore` and `general` are OpenCode built-ins. `explore` is disabled in `opencode.json`; `general` stays available with `external_directory` allowed as the fallback specialist.

## The board plugin as the coordination layer

`plugins/board` is the heart of the harness. It is a file-backed multi-agent board: messages, a task queue with worktree isolation, liveness detection, and review/status gates. It has no server and no database; state is plain JSON on disk, written under a lock with atomic renames, and one in-process scheduler tick (1 s) drives promotion and liveness.

It is both a set of tools (`board_attach`, `board_post`, `board_task_create`, `board_task_attach`, `board_verdict`, `board_digest`, ...) and a set of OpenCode hooks (`execute.before`, `execute.after`, `context`, `event`, `tool.transform`, scheduler). The hooks are where admission, auto-attach, the review gate and the status gate live. `docs/board.md` covers the lifecycle; `plugins/board/docs/` is the plugin's own design record.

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

Declared in `opencode.json` under `mcp.servers`:

| Server | Type | Purpose |
| --- | --- | --- |
| `donsetch` | local (`npx -y donsetch mcp`) | web fetch, search, crawl, screenshots |
| `context7` | remote | up-to-date library documentation |
| `grep_app` | remote | GitHub code search |
| `composio` | remote | Composio tool integrations |
| `mansa` | remote (localhost) | local MCP service |
| `memo` | remote (localhost, bearer auth) | the memory and skills database |
| `moonlight-desktop` | local node | headless Moonlight remote-desktop channel |

The router reaches MCP tools through Code Mode: the `execute` tool exposes them as namespaces, and `search` inside execute finds a tool by name.

## Plugins

| Plugin | What it does |
| --- | --- |
| `board` | coordination: messages, tasks, worktrees, gates, liveness, digest |
| `gui` | experimental read-only Board panel in the OpenCode Desktop side region |
| `opencode-memo` | glue to the memo MCP server: skill_create tool, orientation block, reminders |
| `read-shell` | `read_shell`, an allowlisted read-only PowerShell tool for the router |
| `sessions` | session listing, reading, metrics, prompting and promoting |
| `vision` | describes image attachments for text-only models via a hidden vision session |

Registry plugins from `opencode.json` add the rest: `superpowers`, `billion-context` (compression) and `@dietrichgebert/ponytail` (response style).
