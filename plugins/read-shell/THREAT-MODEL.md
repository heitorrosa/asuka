# read_shell: threat model and allowlist grammar

`read_shell` is the router's only command path (`plugins/board/src/gates/status-gate.js`
classifies `shell` as mutating). It exists so read-only verification (test suites,
repo inspection) can run without granting `shell`.

## Trust boundary

The command string is untrusted data from an LLM. It is split into argv without a
shell (`splitCommand`, shell:false on spawn), checked against the grammar below,
and every path argument plus the working directory is confined to
`[session directory (opts.baseDir), /tmp/opencode]` lexically and by `realpathSync`
(symlink escape denial). No `READ_SHELL_NODE` interpreter override is honoured.

## Threats and controls

| Threat | Control |
| --- | --- |
| Shell chaining, pipes, redirection, substitions | `SHELL_METACHARACTERS` rejection pass before argv split; PowerShell argument metacharacters on aliases |
| Arbitrary writes / destructive verbs | `WRITE_VERBS` standalone denylist + verb allowlist |
| Code execution via interpreters | `node -e/-p/-r/--import/--loader/--inspect`, `node --test-reporter*`, `python3 -c/--eval`, arbitrary `python3 -m <module>` (only `unittest`, `pytest`), `npm run/exec` all rejected |
| Side-effecting test flags | `node --test` refuses all options; `python3 -m pytest` requires `-q` and an explicit allowlist of flags (`-p`/`--plugin`/`-c`/`--rootdir` rejected); `python3 -m unittest` allows only `-s/-t/-p/-v/-q/-f` and valid dotted module names |
| git spawning helpers or writing files | `GIT_DANGEROUS_FLAGS` blocks `--ext-diff*`, `--output*`, `--open-files-in-pager*`, `--pager*`, `-c/--config*`, `--git-dir/--work-tree/--namespace` anywhere in argv; `GIT_READ_SUBCOMMANDS` + `git branch` write-flag denylist; spawn env sets `GIT_PAGER=cat`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=/dev/null` and removes `GIT_EXTERNAL_DIFF` |
| Reading secrets outside the workspace | Path confinement (lexical + realpath) of cwd and every path argument; `/tmp/opencode` is the only extra root |
| Unbounded time or output | `timeout_ms` clamped to 100..30000 (default 10000); stdout+stderr capped at 32 KiB together; `ls -R` capped at depth 8 and never descends symlinks; `tail -f` refused |
| Unclear denials | Every rejection returns `[rule:<name>] <actionable message>` naming the rule that fired |

## Exact allowlist grammar

Tokens are split on whitespace with quote grouping; no globbing or variable expansion.
One command per call. Uppercase PowerShell aliases are case-insensitive.

In-process (`kind: inproc`, never spawns):

- `ls [-a] [-l] [-R] [--all] [path]` — short flags combinable (`-la`, `-laR`, `-al`); `-l` long format, `-R` recursive find-style listing
- `cat <file...>`
- `head [-n N|--lines=N] <file>` · `tail [-n N|--lines=N] <file>` (no follow flags)
- `wc [-l|-w|-c] <file>` · `stat <path>` · `test -e|-f|-d|-s <path>`
- aliases: `Get-ChildItem`, `Get-Content`, `Get-Item`, `Test-Path [-Path] <path>`

Native (`shell:false`, argv array):

- `rg [--pre|--hostname-bin forbidden] <args...>`
- `node --check <file>` · `node --test <dir|file...>` (targets must be confined paths; no other options)
- `python3 -m unittest [discover] [-s|--start-directory <dir>] [-t|--top-level-directory <dir>] [-p|--pattern <glob>] [-v|-q|-f|--verbose|--quiet|--failfast] [<dotted.module>...]`
  - `-p` pattern matches `^[A-Za-z0-9_.*?[\]-]+$` and cannot contain `..`
  - named modules match `^[A-Za-z_][A-Za-z0-9_.]*$`
- `python3 -m pytest -q <path...>` — `-q` (or `-qq`/`--quiet`) required; also allows `-v`, `-x`, `--tb=short|line|no`
- `npm test` (exact two tokens only)
- `git [--no-pager] <status|diff|log|show|branch|rev-parse|ls-files|grep> <read flags...>` with `GIT_DANGEROUS_FLAGS`, `GIT_BRANCH_WRITE`, and `GIT_BRANCH_READ` applied

## Residual risk

- Test runners execute the test files they are pointed at (`node --test`,
  `python3 -m unittest`, `python3 -m pytest -q`) and `npm test` runs package.json
  `pretest`/`test`/`posttest` scripts. Confinement limits *which* files can be
  run, not what a committed test or package script does. Only point them at
  trusted workspace tests.
- A git alias in the workspace `.git/config` that shadows a read subcommand
  could run a shell command; global/system config is disabled but repo config
  is still read.
- `rg` accepts arbitrary search patterns and `--glob` flags; it cannot write
  files because `--pre`/`--hostname-bin` are denied.
- Full suites can exceed the 10s default timeout; callers may pass
  `timeout_ms: 30000` (the max). Output is truncated at 32 KiB, so summary
  lines beyond that cap are not shown.
