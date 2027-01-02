// read-shell/allowlist.js — policy + executor for the read_shell tool.
//
// Pure Node builtins, no @opencode/plugin import, so tests can import this
// module directly. The policy is a set of validated command templates plus a
// rejection pass for shell metacharacters. Read-only filesystem verbs run
// in-process through node:fs on every platform; native verification binaries
// (rg, git, node, python3, npm) run through spawn(shell:false) with an
// argument array. There is no shell in the loop and no string concatenation
// of user data into a command line. See THREAT-MODEL.md for the full grammar
// and threat model.
import { spawn as nodeSpawn } from "node:child_process"
import { existsSync, readdirSync, readFileSync, realpathSync, statSync } from "node:fs"
import path from "node:path"

export const DEFAULT_TIMEOUT_MS = 10000
export const MIN_TIMEOUT_MS = 100
export const MAX_TIMEOUT_MS = 30000
export const MAX_OUTPUT_BYTES = 32 * 1024
export const MAX_COMMAND_CHARS = 4000
export const MAX_LS_DEPTH = 8

// Paths outside these roots are refused. baseDir (the session directory) is
// added by resolveAllowedRoots at run time; /tmp/opencode is the approved temp
// area for fixtures and worktrees.
const DEFAULT_EXTRA_ROOTS = ["/tmp/opencode"]

// Every rejection names the rule that fired so the caller can fix the command.
function deny(rule, message) {
  return { ok: false, reason: `[rule:${rule}] ${message}` }
}

export function resolveAllowedRoots(opts = {}) {
  const roots = [opts.baseDir || process.cwd(), ...DEFAULT_EXTRA_ROOTS, ...(opts.allowedRoots || [])]
  return roots.map((r) => path.resolve(r))
}

export function isConfinedPath(abs, roots) {
  const norm = path.resolve(abs)
  return roots.some((root) => norm === root || norm.startsWith(root.endsWith(path.sep) ? root : root + path.sep))
}

function tryRealpath(abs) {
  try {
    return realpathSync(abs)
  } catch {
    return null
  }
}

// Lexical confinement plus a realpath check to stop symlink escapes.
function checkConfined(abs, roots) {
  if (!isConfinedPath(abs, roots)) return deny("confine", `path outside allowed workspace: ${abs}`)
  const real = tryRealpath(abs)
  if (real && !isConfinedPath(real, roots)) {
    return deny("confine", `path resolves outside allowed workspace: ${abs}`)
  }
  return { ok: true }
}

// Read-only filesystem verbs, implemented in-process on every platform.
const INPROC_VERBS = new Set(["ls", "cat", "head", "tail", "wc", "stat", "test"])

// Cross-platform aliases mapped to the same in-process handlers.
const ALIASES = new Map([
  ["get-childitem", "ls"],
  ["get-content", "cat"],
  ["get-item", "stat"],
  ["test-path", "test"],
])

const TEST_FILE_FLAGS = new Set(["-e", "-f", "-d", "-s"])

const GIT_READ_SUBCOMMANDS = new Set([
  "status",
  "diff",
  "log",
  "show",
  "branch",
  "rev-parse",
  "ls-files",
  "grep",
])

// git branch flags that mutate refs.
const GIT_BRANCH_WRITE = new Set([
  "-d",
  "-D",
  "--delete",
  "-m",
  "-M",
  "--move",
  "-c",
  "-C",
  "--copy",
  "-f",
  "--force",
  "-u",
  "--set-upstream-to",
  "--unset-upstream",
  "--edit-description",
])

// git branch flags that only query.
const GIT_BRANCH_READ = new Set([
  "-l",
  "--list",
  "-a",
  "--all",
  "-r",
  "--remotes",
  "-v",
  "-vv",
  "--verbose",
  "--contains",
  "--merged",
  "--no-merged",
  "--points-at",
  "--show-current",
  "--format",
  "--sort",
  "-i",
  "--ignore-case",
  "-q",
  "--quiet",
  "--column",
])

// Node flags that execute code, load code, inspect or redirect test reports.
// The node template already refuses every option except --check/--test; this
// denylist makes the reason actionable for the common dangerous spellings.
const NODE_DANGEROUS_FLAGS = [
  /^-e$|^--eval(=|$)/,
  /^-p$|^--print(=|$)/,
  /^-r$|^--require(=|$)/,
  /^--import(=|$)/,
  /^--loader(=|$)|^--experimental-loader(=|$)/,
  /^--inspect/,
  /^--expose-/,
  /^--test-reporter(=|$)/,
  /^--test-reporter-destination(=|$)/,
  /^-c$/,
]

// Git options that spawn external programs, write files or override the repo
// config/pager. Checked on every argument including before the subcommand.
const GIT_DANGEROUS_FLAGS = [
  [/^--ext-diff(=|$)/, "git --ext-diff runs an external command"],
  [/^--output(=|$)/, "git --output writes a file"],
  [/^--open-files-in-pager(=|$)/, "git grep --open-files-in-pager runs a pager command"],
  [/^--pager(=|$)/, "git --pager runs an external pager"],
  [/^-c$|^--config(=|$)|^--config-env(=|$)/, "git config override not allowed"],
  [/^--git-dir(=|$)|^--work-tree(=|$)|^--namespace(=|$)/, "git repository override not allowed"],
]

const PYTHON_UNITTEST_FLAGS = new Set(["-v", "--verbose", "-q", "--quiet", "-f", "--failfast"])
const PYTHON_PYTEST_FLAGS = new Set(["-v", "--verbose", "-x", "--exitfirst", "--tb=short", "--tb=line", "--tb=no"])

// Destructive or side-effecting commands, rejected wherever they appear as a
// standalone token. Defense in depth: the verb allowlist already blocks them.
const WRITE_VERBS = new Set([
  "out-file",
  "set-content",
  "add-content",
  "clear-content",
  "set-item",
  "set-itemproperty",
  "new-item",
  "remove-item",
  "move-item",
  "copy-item",
  "rename-item",
  "export-csv",
  "export-clixml",
  "start-process",
  "start-job",
  "invoke-expression",
  "invoke-command",
  "invoke-webrequest",
  "invoke-restmethod",
  "stop-process",
  "remove-variable",
  "set-variable",
  "new-variable",
  "tee-object",
  "curl",
  "wget",
  "rm",
  "del",
  "erase",
  "rd",
  "rmdir",
  "mkdir",
  "touch",
  "sed",
  "tee",
  "chmod",
  "chown",
])

// Ordered longest first so the reported reason is the real cause.
const SHELL_METACHARACTERS = [
  ["&&", "&&"],
  ["||", "||"],
  [">>", ">>"],
  ["$(", "$("],
  ["\r", "carriage return"],
  ["\n", "newline"],
  ["\0", "NUL"],
  [";", ";"],
  [">", ">"],
  ["<", "<"],
  ["`", "backtick"],
  ["|", "|"],
  ["&", "&"],
]

// Characters that, in a PowerShell argument, could be re-parsed as a
// subexpression, array, splat, statement separator or redirection.
const PS_ARG_FORBIDDEN = /[(){}[\],@`;|&><$\r\n]/

// Splits a command line into argv without a shell. Single and double quotes
// group, a backslash escapes a double quote inside double quotes, and every
// other character is literal. No globbing, no variable expansion.
export function splitCommand(command) {
  const out = []
  let cur = ""
  let quote = null
  let has = false
  const raw = String(command ?? "")
  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i]
    if (quote) {
      if (ch === quote) {
        quote = null
        continue
      }
      if (ch === "\\" && quote === '"' && raw[i + 1] === '"') {
        cur += '"'
        i++
        continue
      }
      cur += ch
      continue
    }
    if (ch === '"' || ch === "'") {
      quote = ch
      has = true
      continue
    }
    if (ch === " " || ch === "\t") {
      if (has) {
        out.push(cur)
        cur = ""
        has = false
      }
      continue
    }
    cur += ch
    has = true
  }
  if (quote) return { ok: false, reason: "unbalanced quote in command" }
  if (has) out.push(cur)
  return { ok: true, argv: out }
}

export function findForbiddenSequence(command) {
  const raw = String(command ?? "")
  for (const [needle, label] of SHELL_METACHARACTERS) {
    if (raw.includes(needle)) return label
  }
  return null
}

// Validates the arguments of an in-process verb and returns canonical opArgs,
// so the alias and the native spelling hit the exact same handler.
function validateInproc(op, args) {
  if (op === "ls") {
    let showHidden = false
    let longFormat = false
    let recursive = false
    const paths = []
    for (const arg of args) {
      if (arg.includes("--hyperlink")) return deny("ls-dangerous-flag", "ls --hyperlink not allowed")
      if (arg === "--all") showHidden = true
      else if (arg === "-a" || arg === "-l" || arg === "-R") {
        if (arg === "-a") showHidden = true
        if (arg === "-l") longFormat = true
        if (arg === "-R") recursive = true
      } else if (/^-[alR]+$/.test(arg)) {
        for (const ch of arg.slice(1)) {
          if (ch === "a") showHidden = true
          if (ch === "l") longFormat = true
          if (ch === "R") recursive = true
        }
      } else if (arg.startsWith("-")) return deny("ls-option", `ls option not allowed: ${arg}`)
      else paths.push(arg)
    }
    if (paths.length > 1) return deny("ls-argc", "ls accepts at most one path")
    const opArgs = []
    if (showHidden) opArgs.push("-a")
    if (longFormat) opArgs.push("-l")
    if (recursive) opArgs.push("-R")
    if (paths.length) opArgs.push(paths[0])
    return { ok: true, opArgs, paths }
  }
  if (op === "cat") {
    for (const arg of args) {
      if (arg.startsWith("-")) return deny("cat-option", `cat option not allowed: ${arg}`)
    }
    if (!args.length) return deny("cat-argc", "cat needs at least one file")
    return { ok: true, opArgs: args.slice(), paths: args.slice() }
  }
  if (op === "head" || op === "tail") {
    if (op === "tail") {
      for (const arg of args) {
        if (
          arg === "-f" ||
          arg === "-F" ||
          arg.startsWith("--follow") ||
          arg.startsWith("--retry") ||
          arg.startsWith("--pid") ||
          /^-[^-]*[fF]/.test(arg)
        ) {
          return deny("tail-follow", `tail follow flag not allowed: ${arg}`)
        }
      }
    }
    let lines = 10
    let file = null
    for (let i = 0; i < args.length; ) {
      const arg = args[i]
      if (arg === "-n") {
        const next = args[i + 1]
        if (next == null || !/^\d+$/.test(next)) {
          return deny(`${op}-n`, `${op} -n needs a non-negative integer`)
        }
        lines = Number(next)
        i += 2
      } else if (/^-n\d+$/.test(arg)) {
        lines = Number(arg.slice(2))
        i++
      } else if (/^--lines=\d+$/.test(arg)) {
        lines = Number(arg.slice("--lines=".length))
        i++
      } else if (arg.startsWith("-")) {
        return deny(`${op}-option`, `${op} option not allowed: ${arg}`)
      } else {
        if (file !== null) return deny(`${op}-argc`, `${op} accepts one file`)
        file = arg
        i++
      }
    }
    if (file === null) return deny(`${op}-argc`, `${op} needs a file`)
    return { ok: true, opArgs: ["-n", String(lines), file], paths: [file] }
  }
  if (op === "wc") {
    let mode = null
    const files = []
    for (const arg of args) {
      if (arg === "-l" || arg === "-w" || arg === "-c") {
        if (mode) return deny("wc-option", "wc accepts one of -l|-w|-c")
        mode = arg
      } else if (arg.startsWith("-")) {
        return deny("wc-option", `wc option not allowed: ${arg}`)
      } else {
        files.push(arg)
      }
    }
    if (files.length !== 1) return deny("wc-argc", "wc needs exactly one file")
    return { ok: true, opArgs: mode ? [mode, files[0]] : [files[0]], paths: [files[0]] }
  }
  if (op === "stat") {
    for (const arg of args) {
      if (arg.startsWith("-")) return deny("stat-option", `stat option not allowed: ${arg}`)
    }
    if (args.length !== 1) return deny("stat-argc", "stat needs exactly one path")
    return { ok: true, opArgs: [args[0]], paths: [args[0]] }
  }
  if (op === "test") {
    if (args.length !== 2 || !TEST_FILE_FLAGS.has(args[0])) {
      return deny("test-template", "test is allowed only as: test -e|-f|-d|-s <path>")
    }
    if (!args[1] || args[1].startsWith("-")) {
      return deny("test-path", "test needs a non-option path")
    }
    return { ok: true, opArgs: [args[0], args[1]], paths: [args[1]] }
  }
  return deny("verb", `verb not in allowlist: ${op}`)
}

function validatePythonUnittest(args) {
  let discover = false
  const modules = []
  const paths = []
  for (let i = 0; i < args.length; ) {
    const arg = args[i]
    if (arg === "discover" && i === 0) {
      discover = true
      i++
      continue
    }
    if (PYTHON_UNITTEST_FLAGS.has(arg)) {
      i++
      continue
    }
    if (
      arg === "-s" ||
      arg === "--start-directory" ||
      arg === "-t" ||
      arg === "--top-level-directory" ||
      arg === "-p" ||
      arg === "--pattern"
    ) {
      const val = args[i + 1]
      if (val == null || val.startsWith("-")) return deny("python-unittest-option", `${arg} needs a value`)
      if (arg === "-s" || arg === "--start-directory" || arg === "-t" || arg === "--top-level-directory") {
        paths.push(val)
      } else if (!/^[A-Za-z0-9_.*?[\]-]+$/.test(val) || val.includes("..")) {
        return deny("python-unittest-pattern", `unittest pattern not allowed: ${val}`)
      }
      i += 2
      continue
    }
    if (arg.startsWith("-")) return deny("python-unittest-option", `python3 -m unittest option not allowed: ${arg}`)
    if (!/^[A-Za-z_][A-Za-z0-9_.]*$/.test(arg)) {
      return deny("python-unittest-module", `unittest module name not allowed: ${arg}`)
    }
    modules.push(arg)
    i++
  }
  if (discover && modules.length) return deny("python-unittest-template", "unittest discover does not take module names")
  if (!discover && !modules.length) return deny("python-unittest-template", "python3 -m unittest needs discover or module names")
  return { ok: true, paths }
}

function validatePythonPytest(args) {
  let quiet = false
  const paths = []
  for (const arg of args) {
    if (/^-q+$/.test(arg) || arg === "--quiet") {
      quiet = true
    } else if (arg === "-p" || arg.startsWith("--plugin") || arg === "-c" || arg.startsWith("--confcutdir") || arg === "--rootdir" || arg.startsWith("--rootdir=")) {
      return deny("python-pytest-option", `python3 -m pytest option not allowed: ${arg}`)
    } else if (PYTHON_PYTEST_FLAGS.has(arg)) {
      continue
    } else if (arg.startsWith("-")) {
      return deny("python-pytest-option", `python3 -m pytest option not allowed: ${arg}`)
    } else {
      paths.push(arg)
    }
  }
  if (!quiet) return deny("python-pytest-template", "python3 -m pytest is allowed only as: python3 -m pytest -q <path...>")
  if (!paths.length) return deny("python-pytest-template", "python3 -m pytest -q needs a path")
  return { ok: true, paths }
}

// Validates one command string. Returns { ok, argv, verb, kind, paths? }
// or { ok:false, reason }. kind is "inproc" | "rg" | "git" | "node" |
// "python3" | "npm". paths are raw path arguments confined by the runner.
// In-process verbs and aliases are accepted identically on every platform.
export function validateCommand(command, opts = {}) {
  const raw = String(command ?? "").trim()
  if (!raw) return deny("empty", "command is required")
  if (raw.length > MAX_COMMAND_CHARS) {
    return deny("length", `command too long (max ${MAX_COMMAND_CHARS} chars)`)
  }
  const bad = findForbiddenSequence(raw)
  if (bad) return deny("metachar", `rejected shell metacharacter: ${bad}`)

  const split = splitCommand(raw)
  if (!split.ok) return { ok: false, reason: `[rule:quote] ${split.reason}` }
  const argv = split.argv
  if (!argv.length) return deny("empty", "command is required")

  for (const token of argv) {
    if (WRITE_VERBS.has(token.toLowerCase())) {
      return deny("write-verb", `write verb not allowed: ${token}`)
    }
  }

  // Optional lexical confinement for callers that validate without a runner.
  // runReadShell always supplies allowedRoots.
  const roots = opts.allowedRoots
  const finish = (result) => {
    if (!result.ok || !roots) return result
    for (const p of result.paths || []) {
      const abs = path.isAbsolute(p) ? path.normalize(p) : path.resolve(opts.baseDir || process.cwd(), p)
      const checked = checkConfined(abs, roots)
      if (!checked.ok) return checked
    }
    return result
  }

  const head = argv[0].toLowerCase()

  const isAlias = ALIASES.has(head)
  if (isAlias || (INPROC_VERBS.has(head) && argv[0] === head)) {
    if (isAlias) {
      for (const token of argv) {
        if (PS_ARG_FORBIDDEN.test(token)) {
          return deny("ps-metachar", `rejected PowerShell metacharacter in argument: ${token}`)
        }
      }
    }
    const op = isAlias ? ALIASES.get(head) : head
    let rawArgs = argv.slice(1)
    if (isAlias && head === "test-path") {
      if (rawArgs.length === 2 && rawArgs[0].toLowerCase() === "-path") rawArgs = [rawArgs[1]]
      if (rawArgs.length !== 1) {
        return deny("test-path-template", "Test-Path is allowed only as: Test-Path [-Path] <path>")
      }
      rawArgs = ["-e", rawArgs[0]]
    }
    const validated = validateInproc(op, rawArgs)
    if (!validated.ok) return validated
    return finish({ ok: true, argv, verb: op, op, opArgs: validated.opArgs, kind: "inproc", paths: validated.paths })
  }

  if (head === "rg") {
    for (const arg of argv.slice(1)) {
      const l = arg.toLowerCase()
      if (l === "--pre" || l.startsWith("--pre=")) {
        return deny("rg-spawn", "rg --pre spawns a command")
      }
      if (l === "--hostname-bin" || l.startsWith("--hostname-bin=")) {
        return deny("rg-spawn", "rg --hostname-bin spawns a command")
      }
    }
    return finish({ ok: true, argv, verb: "rg", kind: "rg" })
  }

  if (head === "node") {
    const rest = argv.slice(1)
    for (const arg of rest) {
      if (NODE_DANGEROUS_FLAGS.some((re) => re.test(arg.toLowerCase()))) {
        return deny("node-dangerous-flag", `node flag not allowed: ${arg}`)
      }
    }
    if (rest[0] === "--check") {
      if (rest.length !== 2) return deny("node-template", "node is allowed only as: node --check <file> or node --test <dir|file...>")
      if (rest[1].startsWith("-")) return deny("node-check-path", "node --check needs a file path")
      return finish({ ok: true, argv, verb: "node", kind: "node", paths: [rest[1]] })
    }
    if (rest[0] === "--test") {
      if (rest.length < 2) return deny("node-template", "node --test needs a directory or file")
      const paths = []
      for (const target of rest.slice(1)) {
        if (target.startsWith("-")) return deny("node-test-option", `node --test option not allowed: ${target}`)
        paths.push(target)
      }
      return finish({ ok: true, argv, verb: "node --test", kind: "node", paths })
    }
    return deny("node-template", "node is allowed only as: node --check <file> or node --test <dir|file...>")
  }

  if (head === "python3" || head === "python3.exe") {
    const rest = argv.slice(1)
    if (!rest.length) return deny("python-template", "python3 is allowed only as: python3 -m unittest ... or python3 -m pytest -q <path...>")
    for (const arg of rest) {
      if (arg === "-c" || /^-c.+|^--eval(=|$)/.test(arg)) {
        return deny("python-code-exec", `python3 code execution flag not allowed: ${arg}`)
      }
    }
    if (rest[0] !== "-m") return deny("python-template", "python3 is allowed only as: python3 -m unittest ... or python3 -m pytest -q <path...>")
    const mod = rest[1]
    if (mod === "unittest") {
      const v = validatePythonUnittest(rest.slice(2))
      if (!v.ok) return v
      return finish({ ok: true, argv, verb: "python3 -m unittest", kind: "python3", paths: v.paths })
    }
    if (mod === "pytest") {
      const v = validatePythonPytest(rest.slice(2))
      if (!v.ok) return v
      return finish({ ok: true, argv, verb: "python3 -m pytest", kind: "python3", paths: v.paths })
    }
    return deny("python-module", `python3 -m allows only unittest and pytest, not: ${mod}`)
  }

  if (head === "npm" || head === "npm.cmd") {
    if (argv.length === 2 && argv[1] === "test") {
      return finish({ ok: true, argv, verb: "npm", kind: "npm", paths: [] })
    }
    return deny("npm-template", "npm is allowed only as: npm test")
  }

  if (head === "git") {
    for (const arg of argv.slice(1)) {
      const l = arg.toLowerCase()
      for (const [re, message] of GIT_DANGEROUS_FLAGS) {
        if (re.test(l)) return deny("git-dangerous-flag", message)
      }
    }
    let i = 1
    if (argv[1] && argv[1].toLowerCase() === "--no-pager") i = 2
    const sub = (argv[i] || "").toLowerCase()
    if (!sub) return deny("git-subcommand", "git needs a read subcommand")
    if (sub.startsWith("-")) {
      return deny("git-global-option", `git global option not allowed before the subcommand: ${argv[i]}`)
    }
    if (!GIT_READ_SUBCOMMANDS.has(sub)) {
      return deny("git-subcommand", `git subcommand not allowed: ${sub}`)
    }
    const rest = argv.slice(i + 1)
    const paths = []
    for (const arg of rest) {
      if (arg.startsWith("/") || arg.startsWith("../") || arg.includes("/../")) paths.push(arg)
    }
    if (sub === "branch") {
      for (const arg of rest) {
        if (GIT_BRANCH_WRITE.has(arg)) {
          return deny("git-branch-write", `git branch flag mutates refs: ${arg}`)
        }
      }
      const hasPositional = rest.some((arg) => !arg.startsWith("-"))
      const hasReadFlag = rest.some((arg) => GIT_BRANCH_READ.has(arg.split("=")[0]))
      if (hasPositional && !hasReadFlag) {
        return deny("git-branch-write", "git branch with a name creates a branch; only read flags are allowed")
      }
    }
    return finish({ ok: true, argv, verb: `git ${sub}`, kind: "git", sub, paths })
  }

  return deny("verb", `verb not in allowlist: ${argv[0]}`)
}

export function clampTimeout(ms) {
  const n = Number(ms)
  if (!Number.isFinite(n) || n <= 0) return DEFAULT_TIMEOUT_MS
  return Math.min(MAX_TIMEOUT_MS, Math.max(MIN_TIMEOUT_MS, Math.floor(n)))
}

// Resolves and checks the working directory. Missing workdir falls back to
// baseDir, which the tool sets from the session directory.
export function resolveWorkdir(workdir, baseDir) {
  const fallback = baseDir || process.cwd()
  if (workdir == null) return { ok: true, cwd: fallback }
  const s = String(workdir).trim()
  if (!s) return { ok: true, cwd: fallback }
  if (s.includes("\0")) return { ok: false, reason: "invalid workdir" }
  const abs = path.isAbsolute(s) ? path.normalize(s) : path.resolve(fallback, s)
  try {
    if (!existsSync(abs)) return { ok: false, reason: `workdir does not exist: ${abs}` }
    if (!statSync(abs).isDirectory()) return { ok: false, reason: `workdir is not a directory: ${abs}` }
  } catch (e) {
    return { ok: false, reason: `workdir unusable: ${String((e && e.message) || e)}` }
  }
  return { ok: true, cwd: abs }
}

function cutUtf8(buf, n) {
  if (n <= 0) return ""
  return buf.subarray(0, n).toString("utf8").replace(/\uFFFD+$/, "")
}

// PowerShell emits SGR colour codes on stderr even when piped. Strip them so
// the tool result stays readable and JSON-safe.
export function stripAnsi(text) {
  return String(text ?? "").replace(/\u001B\[[0-9;]*[A-Za-z]/g, "")
}

export function capOutput(text, max = MAX_OUTPUT_BYTES) {
  const buf = Buffer.from(String(text ?? ""), "utf8")
  if (buf.length <= max) return { text: buf.toString("utf8"), truncated: false }
  return { text: cutUtf8(buf, max), truncated: true }
}

// Caps stdout+stderr together at max bytes. stdout has priority; stderr gets
// whatever budget is left. Never returns more than max bytes of text.
export function capCombined(stdout, stderr, max = MAX_OUTPUT_BYTES) {
  const outBuf = Buffer.from(String(stdout ?? ""), "utf8")
  const errBuf = Buffer.from(String(stderr ?? ""), "utf8")
  if (outBuf.length + errBuf.length <= max) {
    return { stdout: outBuf.toString("utf8"), stderr: errBuf.toString("utf8"), truncated: false }
  }
  const outTake = Math.min(outBuf.length, max)
  const errTake = Math.min(errBuf.length, Math.max(0, max - outTake))
  return {
    stdout: cutUtf8(outBuf, outTake),
    stderr: cutUtf8(errBuf, errTake),
    truncated: outTake < outBuf.length || errTake < errBuf.length,
  }
}

// Kept as an exported no-op for callers that reset the old pwsh cache; no
// PowerShell interpreter is resolved or spawned anymore.
export function resetShellCache() {}

// Builds the spawn call. In-process verbs never spawn: file is null. Native
// binaries keep their parsed argument array with shell:false. No interpreter
// override is honoured: the validated argv[0] is the only executable.
export function buildSpawnSpec(parsed, cwd) {
  if (parsed.kind === "inproc") {
    return { file: null, args: [], cwd }
  }
  return { file: parsed.argv[0], args: parsed.argv.slice(1), cwd }
}

// Prevent user/system git config from defining aliases, pagers or external
// diff helpers that would spawn commands on a "read-only" git invocation.
export function spawnEnv(kind) {
  const env = { ...process.env, NO_COLOR: "1", TERM: "dumb" }
  // A nested test runner (NODE_TEST_CONTEXT=child-v8) suppresses child output.
  delete env.NODE_TEST_CONTEXT
  delete env.NODE_TEST_REPORTER
  if (kind === "git") {
    env.GIT_PAGER = "cat"
    env.GIT_CONFIG_NOSYSTEM = "1"
    env.GIT_CONFIG_GLOBAL = "/dev/null"
    delete env.GIT_EXTERNAL_DIFF
    delete env.GIT_DIFF_EXTERNAL
  }
  return env
}

// Resolves the session directory through the V2 session API. A failure is a
// refusal: the caller must never fall back to the server cwd.
export async function resolveSessionDirectory(ctx, sessionID) {
  if (!sessionID) return { ok: false, reason: "session id is required" }
  const api = ctx && ctx.session
  if (!api || typeof api.get !== "function") {
    return { ok: false, reason: "session API unavailable; cannot resolve the working directory" }
  }
  try {
    const session = await api.get({ sessionID })
    // The host may wrap the payload as {data: ...}; unwrap before reading.
    const s = session?.data ?? session
    // Probe the known V2 shapes in order.
    const directory =
      s?.directory ??
      s?.location?.directory ??
      s?.info?.location?.directory ??
      s?.info?.directory
    if (!directory) {
      const keys = s && typeof s === "object" ? Object.keys(s).join(",") : "none"
      return { ok: false, reason: `session has no directory (keys: ${keys})` }
    }
    return { ok: true, directory }
  } catch (e) {
    return { ok: false, reason: `session lookup failed: ${String((e && e.message) || e)}` }
  }
}

// V2 shape: { sessionID, action, resources }. assert() resolves on allow and
// rejects with a Tool.Error on deny; the rejection is deliberately not caught
// so a deny can never be turned into a successful tool result.
export async function assertReadShellPermission(ctx, { sessionID, resource } = {}) {
  const api = ctx && ctx.permission
  if (!api || typeof api.assert !== "function") return { ok: true, skipped: true }
  await api.assert({
    sessionID,
    action: "read_shell",
    resources: [String(resource || "*")],
  })
  return { ok: true }
}

// Full pre-spawn gate: session directory first, then permission. Returns
// { ok:true, baseDir } or { ok:false, error }. A permission deny throws.
export async function prepareReadShell(ctx, args, context) {
  const sessionID = context && context.sessionID
  const dir = await resolveSessionDirectory(ctx, sessionID)
  if (!dir.ok) return { ok: false, error: dir.reason }
  await assertReadShellPermission(ctx, { sessionID, resource: dir.directory })
  return { ok: true, baseDir: dir.directory }
}

function resolveInProcPath(cwd, p) {
  const s = String(p)
  return path.isAbsolute(s) ? path.normalize(s) : path.resolve(cwd, s)
}

function lineTerminated(lines) {
  return lines.length ? lines.join("\n") + "\n" : ""
}

function splitTextLines(text) {
  if (!text) return []
  const parts = text.split("\n")
  if (parts[parts.length - 1] === "") parts.pop()
  return parts
}

// Long-format or plain listing, optionally recursive (find-style), with a
// depth cap and no symlink descent. Every visited directory is confined.
function listDirectory(dirAbs, opts, prefix, depth, roots) {
  const checked = checkConfined(dirAbs, roots)
  if (!checked.ok) throw new Error(checked.reason.replace(/^\[rule:\w+\]\s*/, ""))
  const entries = []
  for (const entry of readdirSync(dirAbs, { withFileTypes: true })) {
    if (!opts.showHidden && entry.name.startsWith(".")) continue
    const full = path.join(dirAbs, entry.name)
    let st = null
    try {
      st = statSync(full)
    } catch {
      st = null
    }
    const isDir = st ? st.isDirectory() : entry.isDirectory()
    entries.push({ name: entry.name, isDir, isSymlink: entry.isSymbolicLink(), st })
  }
  entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
  let out = ""
  for (const e of entries) {
    const display = prefix + e.name + (e.isDir ? "/" : "")
    if (opts.longFormat && e.st) {
      let perm = ""
      for (let bit = 8; bit >= 0; bit--) {
        perm += e.st.mode & (1 << bit) ? "rwx"[(8 - bit) % 3] : "-"
      }
      const mode = (e.isDir ? "d" : "-") + perm
      out += lineTerminated([`${mode} ${e.st.size} ${e.st.mtime.toISOString()} ${display}`])
    } else {
      out += lineTerminated([display])
    }
    if (opts.recursive && e.isDir && !e.isSymlink && depth < MAX_LS_DEPTH) {
      out += listDirectory(path.join(dirAbs, e.name), opts, display.replace(/\/$/, "") + "/", depth + 1, roots)
    }
  }
  return out
}

// Executes one in-process read-only verb. Returns { stdout, stderr, exitCode }.
function executeInProc(op, args, cwd, roots) {
  if (op === "ls") {
    const opts = { showHidden: false, longFormat: false, recursive: false }
    let i = 0
    for (; i < args.length && args[i].startsWith("-"); i++) {
      for (const ch of args[i].slice(1)) {
        if (ch === "a") opts.showHidden = true
        if (ch === "l") opts.longFormat = true
        if (ch === "R") opts.recursive = true
      }
    }
    const target = args[i] ? resolveInProcPath(cwd, args[i]) : cwd
    return {
      stdout: listDirectory(target, opts, "", 0, roots),
      stderr: "",
      exitCode: 0,
    }
  }
  if (op === "cat") {
    let out = ""
    for (const file of args) out += readFileSync(resolveInProcPath(cwd, file), "utf8")
    return { stdout: out, stderr: "", exitCode: 0 }
  }
  if (op === "head" || op === "tail") {
    const n = Number(args[1])
    const lines = splitTextLines(readFileSync(resolveInProcPath(cwd, args[2]), "utf8"))
    let selected
    if (op === "head") selected = lines.slice(0, n)
    else selected = n === 0 ? [] : lines.slice(-n)
    return { stdout: lineTerminated(selected), stderr: "", exitCode: 0 }
  }
  if (op === "wc") {
    const two = args.length === 2
    const mode = two ? args[0] : null
    const fileArg = two ? args[1] : args[0]
    const buf = readFileSync(resolveInProcPath(cwd, fileArg))
    const text = buf.toString("utf8")
    const lines = (text.match(/\n/g) || []).length
    const words = (text.match(/\S+/g) || []).length
    const bytes = buf.length
    let stdout
    if (mode === "-l") stdout = `${lines} ${fileArg}\n`
    else if (mode === "-w") stdout = `${words} ${fileArg}\n`
    else if (mode === "-c") stdout = `${bytes} ${fileArg}\n`
    else stdout = `${lines} ${words} ${bytes} ${fileArg}\n`
    return { stdout, stderr: "", exitCode: 0 }
  }
  if (op === "stat") {
    const st = statSync(resolveInProcPath(cwd, args[0]))
    const info = {
      path: args[0],
      size: st.size,
      isDirectory: st.isDirectory(),
      isFile: st.isFile(),
      mtime: st.mtime.toISOString(),
    }
    return { stdout: JSON.stringify(info) + "\n", stderr: "", exitCode: 0 }
  }
  if (op === "test") {
    const flag = args[0]
    let passed = false
    try {
      const st = statSync(resolveInProcPath(cwd, args[1]))
      passed =
        flag === "-e"
          ? true
          : flag === "-f"
            ? st.isFile()
            : flag === "-d"
              ? st.isDirectory()
              : flag === "-s"
                ? st.size > 0
                : false
    } catch {
      passed = false
    }
    return { stdout: "", stderr: "", exitCode: passed ? 0 : 1 }
  }
  throw new Error(`verb not in allowlist: ${op}`)
}

function runInProc(parsed, command, wd, timeout_ms, started, opts, roots) {
  const maxBytes = Number.isFinite(opts.maxOutputBytes) ? opts.maxOutputBytes : MAX_OUTPUT_BYTES
  let stdout = ""
  let stderr = ""
  let exit_code = 0
  try {
    const r = executeInProc(parsed.op, parsed.opArgs, wd.cwd, roots)
    stdout = r.stdout
    stderr = r.stderr
    exit_code = r.exitCode
  } catch (e) {
    stderr = `${parsed.op}: ${String((e && e.message) || e)}\n`
    exit_code = 1
  }
  const capped = capCombined(stripAnsi(stdout), stripAnsi(stderr), maxBytes)
  return {
    ok: exit_code === 0,
    command,
    verb: parsed.verb,
    argv: parsed.argv,
    in_process: true,
    spawn: { file: null, args: [], shell: false },
    cwd: wd.cwd,
    timeout_ms,
    exit_code,
    signal: null,
    timed_out: false,
    stdout: capped.stdout,
    stderr: capped.stderr,
    truncated: capped.truncated,
    duration_ms: Date.now() - started,
    error: exit_code === 0 ? null : capped.stderr.trim() || `command failed with exit code ${exit_code}`,
  }
}

export async function runReadShell(input = {}, opts = {}) {
  const started = Date.now()
  const command = String((input && input.command) ?? "").trim()
  const roots = resolveAllowedRoots(opts)
  const parsed = validateCommand(command, {
    platform: opts.platform,
    allowedRoots: roots,
    baseDir: opts.baseDir || process.cwd(),
  })
  if (!parsed.ok) return { ok: false, command, error: parsed.reason }

  const wd = resolveWorkdir(input && input.workdir, opts.baseDir)
  if (!wd.ok) return { ok: false, command, error: wd.reason }
  const cwdCheck = checkConfined(wd.cwd, roots)
  if (!cwdCheck.ok) return { ok: false, command, error: cwdCheck.reason }
  for (const p of parsed.paths || []) {
    const abs = path.isAbsolute(p) ? path.normalize(p) : path.resolve(wd.cwd, p)
    const checked = checkConfined(abs, roots)
    if (!checked.ok) return { ok: false, command, error: checked.reason }
  }

  const timeout_ms = clampTimeout(input && input.timeout_ms)
  if (parsed.kind === "inproc") {
    return runInProc(parsed, command, wd, timeout_ms, started, opts, roots)
  }
  const spec = buildSpawnSpec(parsed, wd.cwd)
  const spawnFn = typeof opts.spawn === "function" ? opts.spawn : nodeSpawn
  const maxBytes = Number.isFinite(opts.maxOutputBytes) ? opts.maxOutputBytes : MAX_OUTPUT_BYTES

  const result = await new Promise((resolve) => {
    let stdout = ""
    let stderr = ""
    let timedOut = false
    let settled = false
    let timer = null

    const finish = (exitCode, signal, error) => {
      if (settled) return
      settled = true
      if (timer) clearTimeout(timer)
      const capped = capCombined(stripAnsi(stdout), stripAnsi(stderr), maxBytes)
      resolve({
        ok: !error,
        command,
        verb: parsed.verb,
        argv: parsed.argv,
        in_process: false,
        spawn: { file: spec.file, args: spec.args, shell: false },
        cwd: wd.cwd,
        timeout_ms,
        exit_code: typeof exitCode === "number" ? exitCode : null,
        signal: signal || null,
        timed_out: timedOut,
        stdout: capped.stdout,
        stderr: capped.stderr,
        truncated: capped.truncated || timedOut,
        duration_ms: Date.now() - started,
        error: error ? String((error && error.message) || error) : null,
      })
    }

    let child
    try {
      child = spawnFn(spec.file, spec.args, {
        cwd: wd.cwd,
        shell: false,
        windowsHide: true,
        timeout: timeout_ms,
        stdio: ["ignore", "pipe", "pipe"],
        env: spawnEnv(parsed.kind),
      })
    } catch (e) {
      finish(null, null, e)
      return
    }
    if (!child || typeof child.on !== "function") {
      finish(null, null, new Error("spawn returned no process"))
      return
    }

    if (child.stdout && typeof child.stdout.on === "function") {
      if (typeof child.stdout.setEncoding === "function") child.stdout.setEncoding("utf8")
      child.stdout.on("data", (chunk) => {
        if (stdout.length < maxBytes * 2) stdout += String(chunk)
      })
    }
    if (child.stderr && typeof child.stderr.on === "function") {
      if (typeof child.stderr.setEncoding === "function") child.stderr.setEncoding("utf8")
      child.stderr.on("data", (chunk) => {
        if (stderr.length < maxBytes * 2) stderr += String(chunk)
      })
    }
    child.on("error", (e) => finish(null, null, e))
    child.on("close", (code, signal) => finish(code, signal, null))

    timer = setTimeout(() => {
      timedOut = true
      try {
        child.kill()
      } catch {}
    }, timeout_ms)
    if (timer && typeof timer.unref === "function") timer.unref()
  })

  return result
}
