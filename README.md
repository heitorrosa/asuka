<p align="center"><img src="assets/icon.png" alt="Asuka" width="256"></p>

<h1 align="center">Asuka</h1>

My personal harness config and environment for OpenCode, not a fucking "Software Factory", actual harness engineering. Focusing on swarms and goal following with tight rules and observability and multi subagent communication with clean context management.

Built to be used alongside my memory system [memo](https://github.com/heitorrosa/memo)

## Life of a swarm

One prompt reaches the `asuka` router, which freezes a goal on the append-only board and fans out to two read-only planners and two worktree-isolated workers; a reviewer checks the evidence, the router posts a verdict, and the lane is merged into `main` and pushed to `origin/main`.

![Life of a swarm: from prompt to origin/main](assets/swarm-run.gif)

## Install

Copy this repository into your OpenCode config directory:

```
cp -r asuka ~/.config/opencode
```

Then restart OpenCode so it picks up the agents, plugins, and skills.

## License

MIT. See [LICENSE](LICENSE).
