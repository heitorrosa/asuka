# Asuka

![Asuka](assets/icon.png)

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

## Install

Copy this repository into your OpenCode config directory:

```
cp -r asuka ~/.config/opencode
```

Then restart OpenCode so it picks up the agents, plugins, and skills.

## License

MIT. See [LICENSE](LICENSE).
