# Documentation

The harness docs for Asuka, the personal OpenCode harness in this repository. They describe what the files actually do, not an intended design.

| Document | What it covers |
| --- | --- |
| [architecture.md](architecture.md) | The big picture: OpenCode as host, the config tree, the agent layer, the board as coordination layer, subagent sessions, worktrees, MCP servers and plugins. |
| [agents.md](agents.md) | Every agent (`asuka`, `planner`, `worker`, `reviewer`, `researcher`), its role and permissions, how the router delegates, and the header / `board_task_attach` protocol. |
| [board.md](board.md) | The board plugin: tools, task lifecycle and statuses, worktrees, briefs, review and status gates, liveness and digest, verdicts, merge, per-root state. |
| [swarm.md](swarm.md) | The dispatch protocol end to end: attach and charter, planning swarm, task creation, brief format, headers, admission, staging and slot limits, RESULT and verdict flow, supervision. |
| [memory.md](memory.md) | Memo: the memory layers, skills, soul, the memo tools and how agents use them. |
| [configuration.md](configuration.md) | The fields that matter in `opencode.json`, `cli.json` and `acp.jsonc`, plus Windows specifics. |
| [development.md](development.md) | Running the board suite, the worktree workflow, merging lanes, deploying, scripts and multi-OS notes. |
| [harness.md](harness.md) | The Harness v2 design record: the four-layer architecture, the Python orchestrator, the notebook service and the Lean gate. |

## Suggested reading order

1. [architecture.md](architecture.md) - the shape of the system first.
2. [agents.md](agents.md) - who does what.
3. [swarm.md](swarm.md) - how work is dispatched.
4. [board.md](board.md) - the coordination layer in detail.
5. [memory.md](memory.md) - what persists between sessions.
6. [configuration.md](configuration.md) - the knobs.
7. [development.md](development.md) - running and changing it.
8. [harness.md](harness.md) - the design record, for the reasoning behind v2.

`references/` is external reference material, not part of this docs set.
