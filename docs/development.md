# Development

How to work on the harness itself, and how lanes of work move through it.

## Running the board suite

The board plugin is tested with Node's built-in runner, no dependencies:

```
cd plugins/board
node --test test/*.test.js
```

The suite is 239 tests, all passing on Node v26.13.1 in the reference environment (`plugins/board/README.md:103-114`, `plugins/board/docs/TESTING.md`). Tests never import the plugin entry point; they exercise the modules directly and isolate state in a temporary `OPENCODE_BOARD_DIR`. They do not cover real git worktree creation, host hook delivery or cross-process lock contention.

The orchestrator tests use `unittest`:

```
python -m unittest discover -s orchestrator/tests
```

## Worktree workflow

Work is isolated per board task, not per file. A task owns a worktree (`git`, `shadow`, `read` or `direct`) and a header `[<task-id>;<worktree-id>]`; two lanes never share a writable path.

- Create the task, write the brief, dispatch with the header.
- The child calls `board_task_attach(header)` first; the board moves it into the worktree and seeds it.
- Commit inside the worktree. Do not commit to a shared branch and do not merge from a worker.
- Keep the lane branch until its result is integrated and its PR merges.

On a machine where `~/.config/opencode` itself is the working repo and it is often dirty, lanes use `workspace: "direct"` with disjoint `files_touched` instead of worktrees (`skills/swarm-board-operation/SKILL.md:15`).

## Merging lanes

Integration is the router's job, and it is done through the board, not by hand:

1. Verify the envelope (`read_shell` diff, status, log; re-run the acceptance command).
2. `board_verdict(task_id, "done", evidence)`; rework goes back with `board_task_resume`.
3. `board_merge` integrates the lane's worktree, or an apply task is dispatched for spec-only output.
4. Remove worktrees only after integration evidence exists and `auto_remove_done` is set (`board_worktree_remove`).

Conflicting lanes: keep the earlier accepted scope and rework the later one with a note naming the other task id.

## Deploying and syncing

The repo is deployed by copying it into the OpenCode config directory:

```
cp -r asuka ~/.config/opencode
```

Then restart OpenCode so agents, plugins and skills are picked up (`README.md:23-31`). Local plugins under `plugins/<name>/` autoload; only registry packages are listed in `opencode.json`.

There is no dedicated `.dotfiles` sync script in this repo. The install is a plain copy, and `~/.config/opencode` is itself a git repository, so keeping it in a dotfiles setup means committing that directory. `scripts/sync-version.mjs` is unrelated to deployment: it propagates `package.json`'s version into `VERSION`, `src/constants.ts`, the plugin manifest and the README/INSTALL tags.

## Scripts

Each script ships twice, as a PowerShell and a shell variant:

| Script | Purpose |
| --- | --- |
| `backup-state` | rolling backups of autoresearch state files, keep 5 |
| `cleanup` | dry-run cleanup of old experiments and caches (`-Apply` deletes) |
| `check-doc-changes` | fail when behavior files change without docs |
| `model-router` | model routing helper |
| `sync-version.mjs` | version propagation |

## Multi-OS notes

Windows is the reference platform:

- `shell: pwsh` in `opencode.json`; `read_shell` speaks PowerShell and rejects `;`, `&&`, `||`, pipes, redirection, backticks and `$()`.
- Absolute Windows paths appear in config (node binary, Moonlight data dir), board defaults (`C:/Users/Administrator/.local/share/opencode/board`) and the plugin log directory.
- Process control uses Windows primitives in `orchestrator/windows.py`: named mutexes, Job Objects, `DETACHED_PROCESS` and tree termination instead of POSIX signals.
- The `.ps1` scripts are the native variants; the `.sh` ones are ports that need bash and POSIX tooling.

On Linux the harness would need an overlay: a POSIX shell instead of pwsh, path settings, a POSIX process model, and the `.sh` scripts. The board plugin itself is Node and mostly portable, but its default paths and the `read_shell` allowlist are Windows-shaped.
