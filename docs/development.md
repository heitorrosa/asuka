# Development

How to work on the harness itself, and how lanes of work move through it.

## Running the board suite

The board plugin is tested with Node's built-in runner, no dependencies:

```
cd plugins/board
node --test test/*.test.js
```

The suite is 320 tests: 315 pass, 0 fail, 5 skipped on Node v26.15.1 (`docs/TESTING.md`, `plugins/board/docs/TESTING.md`). Tests never import the plugin entry point; they exercise the modules directly and isolate state in a temporary `OPENCODE_BOARD_DIR`. They do not cover real git worktree creation, host hook delivery or cross-process lock contention.

## Worktree workflow

Work is isolated per board task, not per file. A task owns a worktree (`git`, `shadow`, `read` or `direct`) and a header `[<task-id>;<worktree-id>]`; two lanes never share a writable path.

- Create the task, write the brief, dispatch with the header.
- The child calls `board_task_attach(header)` first; the board moves it into the worktree and seeds it.
- Commit inside the worktree. Do not commit to a shared branch and do not merge from a worker.
- Keep the lane branch until its result is integrated and its PR merges.

On a machine where `~/.config/opencode` itself is the working repo and it is often dirty, lanes use `workspace: "direct"` with disjoint `files_touched` instead of worktrees (`agents/asuka.md:415`, `plugins/board/README.md:123-140`).

## Merging lanes

Integration is the router's job, and it is done through the board, not by hand:

1. Verify the envelope (`read_shell` diff, status, log; re-run the acceptance command).
2. `board_verdict(task_id, "done", evidence)`; rework goes back with `board_task_resume`.
3. `board_merge` integrates the lane's worktree, or an apply task is dispatched for spec-only output.
4. Remove worktrees only after integration evidence exists and `auto_remove_done` is set (`board_worktree_remove`).

Conflicting lanes: keep the earlier accepted scope and rework the later one with a note naming the other task id.

## Deploying and syncing

The repo is deployed by copying it into the OpenCode config directory:

Copy the tree into `~/.config/opencode` (for example `cp -r asuka ~/.config/opencode` on POSIX, or the Windows equivalent).

Then restart OpenCode so agents, plugins and skills are picked up (`README.md:23-31`). Local plugins under `plugins/<name>/` autoload; only registry packages are listed in `opencode.json`.

There is no dedicated `.dotfiles` sync script in this repo. The install is a plain copy, and `~/.config/opencode` is itself a git repository, so keeping it in a dotfiles setup means committing that directory. `scripts/sync-version.py` is unrelated to deployment: it propagates `package.json`'s version into `VERSION`, `src/constants.ts`, the plugin manifest and the README/INSTALL tags.

## Scripts

The scripts are Python 3, standard library only, one file each:

| Script | Purpose |
| --- | --- |
| `check-doc-changes.py` | fail when behavior files change without docs |
| `model-router.py` | model routing helper |
| `sync-version.py` | version propagation |

## Optimization harness

The permanent self-optimization subsystem lives under `optimization/`: the immutable mission checklist (`optimization/MISSION.md`), the living state tracker (`optimization/STATE.md`), the coverage audit (`optimization/audit/step0-coverage.md`), the append-only experimental ledger (`optimization/ledger.jsonl`), the sandbox/runner/capture harness, the benchmark registry and verifiers, the statistics/gate/ledger/cycle libraries, `optimization/cli.py` and tests. It is Python 3 standard library only, like the scripts above. Run it as `python3 optimization/cli.py` on POSIX and `python optimization/cli.py` on Windows.

`/optimize` (`commands/optimize.md`) tells the operator/router how to run one safe cycle: read control files, acquire the single-flight lock, evaluate one trace-driven hypothesis in isolation with at least 5 trials, gate it, commit or revert, persist evidence, and report quietly. A concurrent cycle that finds the lock held exits as a no-op without touching state. The reusable procedure for any future model or workflow is `skills/self-optimization/SKILL.md`.

See [optimization-harness.md](optimization-harness.md) for the full layout, CLI subcommands, isolation model, telemetry, five-tier benchmark, gate policy and immutable boundaries.

## Multi-OS notes

The harness is ONE cross-platform config; Windows and Linux are the same install, with no separate overlay:

- `read_shell` splits read-only verbs the same way on POSIX and Windows: `ls`, `cat`, `head`, `tail`, `wc`, `stat`, `test -e|-f|-d|-s <path>` and the cmdlet aliases `Get-ChildItem`/`Get-Content`/`Get-Item`/`Test-Path` run in-process through `node:fs`; native `rg`, `node --check <file>` and `git` read subcommands (`status|diff|log|show|branch|rev-parse|ls-files|grep`) run via `spawn(shell:false)` with an argument array (`plugins/read-shell/allowlist.js:6-9`, `:13-15`, `:17-38`). It rejects `;`, `&&`, `||`, `|`, `>`, `>>`, `<`, backticks, `$()`, write verbs and `tail -f`; one command per call, 10s default / 30s max timeout, 32 KiB output cap (`plugins/read-shell/allowlist.js:89-144`).
- `shell: bash` in `opencode.json` (where bash exists, on both OSes).
- Paths derive from `os.homedir()`: board state defaults to `<home>/.local/share/opencode/board`, overridden by `OPENCODE_BOARD_DIR` (`plugins/board/src/config.js`, `plugins/board/README.md:84-86`); `BOARD_ADMISSION_LOG` and `BOARD_HOOK_TRACE_LOG` override only the two log paths (`plugins/board/README.md:196-198`); temp files use `os.tmpdir()`.
- The scripts are Python 3: run them with `python3` on POSIX and `python` on Windows.
