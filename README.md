# Asuka

<img src="assets/icon.png" alt="Asuka" width="128">

Asuka: a personal OpenCode harness for board-driven agent swarms.

Asuka is a personal OpenCode harness: the agents, the board-driven swarm plugin,
the skills, and the configuration that tie them together. It collects the
customizations layered on top of OpenCode so they can be versioned, shared, and
restored on any machine.

## Structure

| Path | What it holds |
| --- | --- |
| `agents/` | Agent definitions (Asuka, planner, researcher, reviewer, worker) |
| `plugins/` | Board-driven swarm plugin, GUI, sessions, vision, memo, read-shell |
| `skills/` | Reusable skills loaded on demand |
| `docs/` | Harness documentation for this project |
| `references/` | External reference material (orca-arch, openbot, anthropic) |
| `scripts/` | Maintenance, backup, and sync scripts |
| `orchestrator/` | Board/daemon/round orchestration code |
| `commands/` | Slash commands |

## Documentation

The full harness documentation lives in [docs/README.md](docs/README.md): architecture, agents, the board, swarm dispatch, memory, configuration and development. The v2 design record is [docs/harness.md](docs/harness.md).

- [architecture.md](docs/architecture.md) - how the harness fits together
- [agents.md](docs/agents.md) - the agent definitions and their roles
- [board.md](docs/board.md) - the shared agent board
- [swarm.md](docs/swarm.md) - board-driven swarm dispatch
- [memory.md](docs/memory.md) - memo and context management
- [configuration.md](docs/configuration.md) - OpenCode configuration
- [development.md](docs/development.md) - developing and extending the harness
- [harness.md](docs/harness.md) - the v2 design record

## Install

Copy this repository into your OpenCode config directory:

```
cp -r asuka ~/.config/opencode
```

Then restart OpenCode so it picks up the agents, plugins, and skills.

## License

MIT. See [LICENSE](LICENSE).
