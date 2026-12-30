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

## Life of a swarm

One prompt reaches the `asuka` router, which freezes a goal on the append-only board and fans out to two read-only planners and two worktree-isolated workers; a reviewer checks the evidence, the router posts a verdict, and the lane is merged into `main` and pushed to `origin/main`.

![Life of a swarm: from prompt to origin/main](assets/swarm-run.gif)

The actors move on the left while the board log grows on the right. Render source: [assets/swarm-run.html](assets/swarm-run.html). For the full protocol see [docs/swarm.md](docs/swarm.md) and [docs/board.md](docs/board.md).

## Install

Copy this repository into your OpenCode config directory:

```
cp -r asuka ~/.config/opencode
```

Then restart OpenCode so it picks up the agents, plugins, and skills.

## License

MIT. See [LICENSE](LICENSE).
