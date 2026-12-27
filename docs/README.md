# Documentation

The harness docs for Asuka, the personal OpenCode harness in this repository. They describe what the files actually do, not an intended design.

| Document | What it covers |
| --- | --- |
| [architecture.md](architecture.md) | The big picture: OpenCode as host, the config tree, the agent layer, the board as coordination layer, subagent sessions, worktrees, MCP servers and plugins. |
| [agents.md](agents.md) | Every agent (`asuka`, `planner`, `worker`, `reviewer`, `researcher`), its role and permissions, how the router delegates, and the header / `board_task_attach` protocol. |
| [board.md](board.md) | The board plugin: tools, task lifecycle and statuses, worktrees, briefs, review and status gates, liveness and digest, verdicts, merge, per-root state. |
| [swarm.md](swarm.md) | The dispatch protocol end to end: attach and charter, planning swarm, task creation, brief format, headers, admission, staging and slot limits, RESULT and verdict flow, supervision. |
| [memory.md](memory.md) | Memo: the memory layers, skills, soul, the memo tools and how agents use them. |
| [configuration.md](configuration.md) | The fields that matter in `opencode.json`, `cli.json` and `acp.jsonc`, plus cross-platform specifics. |
| [development.md](development.md) | Running the board suite, the worktree workflow, merging lanes, deploying, scripts and multi-OS notes. |
| [optimization-harness.md](optimization-harness.md) | The experimental self-optimization subsystem: layout, CLI, isolation model, telemetry, benchmarks and gates. |
| [TESTING.md](TESTING.md) | Acceptance commands, measured board test counts, the doc-changes check and the stale-claim check. |
| [superpowers/plans/2026-12-27-goal-layer-implementation.md](superpowers/plans/2026-12-27-goal-layer-implementation.md) | Implementation plan for the Goal layer, `max_workers` 8 staged dispatch and priority heap. |

## Suggested reading order

1. [architecture.md](architecture.md) - the shape of the system first.
2. [agents.md](agents.md) - who does what.
3. [swarm.md](swarm.md) - how work is dispatched.
4. [board.md](board.md) - the coordination layer in detail.
5. [memory.md](memory.md) - what persists between sessions.
6. [configuration.md](configuration.md) - the knobs.
7. [development.md](development.md) - running and changing it.
8. [optimization-harness.md](optimization-harness.md) - the experimental optimization loop.

`references/` is external reference material, not part of this docs set.

## External references

Digests of external research and architecture sources, kept immutable as inputs to the harness design.

| Reference | What it covers |
| --- | --- |
| [../references/anthropic/01-always-on-agents.md](../references/anthropic/01-always-on-agents.md) | Always-on agents: event loops, quiet outboxes and prompt-cached context. |
| [../references/anthropic/02-patterns-and-problems-in-emerging-multiagent-systems.md](../references/anthropic/02-patterns-and-problems-in-emerging-multiagent-systems.md) | Coordination gains, conformity, epistemic failures and incompatible goals in agent swarms. |
| [../references/anthropic/03-multi-agent-political-economy.md](../references/anthropic/03-multi-agent-political-economy.md) | Reproducible harness for five simulated multi-agent collective-failure experiments. |
| [../references/anthropic/04-political-economy-of-multi-agent-governance.md](../references/anthropic/04-political-economy-of-multi-agent-governance.md) | Five classic collective failures in internal agent teams and which institutional fixes work. |
| [../references/dsh-superagent/01-architecture.md](../references/dsh-superagent/01-architecture.md) | DeepSeek superagent prototype: transactional domain core, passes, outbox and no-wait discipline. |
| [../references/metr/01-anthropic-control-assessment.md](../references/metr/01-anthropic-control-assessment.md) | METR red-team assessment of blocking classifiers, async monitoring and rogue internal deployments. |
| [../references/openbot/01-architecture.md](../references/openbot/01-architecture.md) | OpenBot local-first multi-agent workspace, sync protocol and host/client split. |
| [../references/orca-arch/01-bots.md](../references/orca-arch/01-bots.md) | Orca bots: named AI teammates, data model and isolated worker dispatch. |
| [../references/orca-arch/02-multi-server.md](../references/orca-arch/02-multi-server.md) | Orca long-lived runtime server, thin clients, pairing and RPC transports. |
| [../references/orca-arch/03-board-improvements.md](../references/orca-arch/03-board-improvements.md) | Orca board subsystem audit and ranked improvements for orchestration and self-healing. |
| [../references/orca-arch/04-memory-improvements.md](../references/orca-arch/04-memory-improvements.md) | Orca memo and context-injection audit with ranked improvements. |
| [../references/orca-arch/05-agent-runtime.md](../references/orca-arch/05-agent-runtime.md) | Orca agent runtime assembly: launch settings, instructions, MCP, hooks and compaction. |
| [../references/orca-arch/06-orchestration.md](../references/orca-arch/06-orchestration.md) | Orca orchestration database schema and coordination lifecycle. |
| [../references/orca-arch/07-bot-turn.md](../references/orca-arch/07-bot-turn.md) | Orca per-turn bot execution path and federation transport. |
| [../references/orca-arch/08-tools-mcp-rpc.md](../references/orca-arch/08-tools-mcp-rpc.md) | Orca tools, MCP injection, permissions, RPC registry and device pairing. |
