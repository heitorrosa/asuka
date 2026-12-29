<p align="center"><img src="assets/icon.png" alt="Asuka" width="256"></p>

<h1 align="center">Asuka</h1>

My personal harness config and environment for OpenCode, not a fucking "Software Factory", actual harness engineering. Focusing on swarms and goal following with tight rules and observability and multi subagent communication with clean context management.

Built to be used alongside my memory system [memo](https://github.com/heitorrosa/memo)

## Documentation

The full harness documentation lives in [docs/README.md](docs/README.md): architecture, agents, the board, swarm dispatch, memory, configuration and development.

- [architecture.md](docs/architecture.md) - how the harness fits together
- [agents.md](docs/agents.md) - the agent definitions and their roles
- [board.md](docs/board.md) - the shared agent board
- [swarm.md](docs/swarm.md) - board-driven swarm dispatch
- [memory.md](docs/memory.md) - memo and context management
- [configuration.md](docs/configuration.md) - OpenCode configuration
- [development.md](docs/development.md) - developing and extending the harness
- [optimization-harness.md](docs/optimization-harness.md) - the permanent self-optimization harness
- [TESTING.md](docs/TESTING.md) - acceptance commands and measured test counts
- [Goal-layer implementation plan](docs/superpowers/plans/2026-12-27-goal-layer-implementation.md) - files, interfaces and lane boundaries

## How the swarm works

One `asuka` router session turns a prompt into a charter and a goal on a shared board, then dispatches specialist sessions into isolated worktrees. All coordination happens through board calls, never side channels.

```mermaid
flowchart LR
    you["You<br/>one prompt"] --> router["asuka router<br/>attach · charter · goal"]
    router --> board[("board root<br/>charter · goal · task queue<br/>8 worker slots · gates")]
    board --> sessions
    subgraph sessions["sessions · one worktree each"]
        planner["planner"]
        worker["worker"]
        reviewer["reviewer"]
    end
    sessions -->|"STATUS / ASK / RESULT"| board
    board -->|"board_verdict + board_merge"| main["origin/main"]
```

For the full protocol see [docs/swarm.md](docs/swarm.md) and [docs/board.md](docs/board.md).

## Simulated run

One concrete prompt, "Fix the failing board test", from attach to merge:

![Animated swarm run: "Fix the failing board test"](assets/swarm-run.gif)

Generated from [assets/swarm-run.mmd](assets/swarm-run.mmd) with the `mermaid-to-gif` skill. The same calls as a copyable transcript:

```text
You: "Fix the failing board test"
board_attach(root)
board_post(INFO, to: ALL, body: "[charter] ...")
board_goal_set(headline, constraints, source_prompt, expanded: true)
board_task_create(agent: "worker", files_touched, brief)  ->  [t-abc;wt-t-abc]
subagent(prompt: "[t-abc;wt-t-abc]\nFix the failing board test")
board_task_attach("[t-abc;wt-t-abc]")   # child's first call
board_post(STATUS: running board tests)
board_post(RESULT: test fixed, checks pass)
board_verdict(task_id: "t-abc", verdict: "done", evidence: ...)
board_merge(task_id: "t-abc", target: main)
```

## Install

Copy this repository into your OpenCode config directory:

```
cp -r asuka ~/.config/opencode
```

Then restart OpenCode so it picks up the agents, plugins, and skills.

## License

MIT. See [LICENSE](LICENSE).
