import test from "node:test"
import assert from "node:assert/strict"
import { mkdtempSync, mkdirSync, writeFileSync, symlinkSync, rmSync } from "node:fs"
import path from "node:path"
import {
  validateCommand,
  runReadShell,
  buildSpawnSpec,
  spawnEnv,
  clampTimeout,
  DEFAULT_TIMEOUT_MS,
  MAX_TIMEOUT_MS,
  MAX_OUTPUT_BYTES,
} from "../allowlist.js"

const ROOT = "/tmp/opencode"
const PLATFORMS = ["linux", "win32"]

function fixture() {
  const dir = mkdtempSync(path.join(ROOT, "read-shell-expanded-"))
  mkdirSync(path.join(dir, "js"))
  mkdirSync(path.join(dir, "py"))
  mkdirSync(path.join(dir, "sub"))
  writeFileSync(
    path.join(dir, "js", "sample.test.js"),
    'import test from "node:test"\nimport assert from "node:assert/strict"\ntest("sample", () => assert.equal(1 + 1, 2))\n',
  )
  writeFileSync(
    path.join(dir, "py", "test_sample.py"),
    "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(1 + 1, 2)\n",
  )
  writeFileSync(path.join(dir, "py", "__init__.py"), "")
  writeFileSync(path.join(dir, "package.json"), '{"name":"fixture","scripts":{"test":"node --version"}}\n')
  writeFileSync(path.join(dir, ".hidden"), "hidden\n")
  writeFileSync(path.join(dir, "sub", "nested.txt"), "nested\n")
  writeFileSync(path.join(dir, "big.txt"), "x".repeat(MAX_OUTPUT_BYTES + 1024))
  return dir
}

test("validated templates and rule-named rejections on both platforms", () => {
  const allowed = [
    "node --check js/sample.test.js",
    "node --test js",
    "node --test js/sample.test.js",
    "python3 -m unittest discover -s py -p test_*.py",
    "python3 -m unittest py.test_sample",
    "python3 -m pytest -q py",
    "npm test",
    "ls -la",
    "ls -laR sub",
  ]
  for (const platform of PLATFORMS) {
    for (const command of allowed) {
      const r = validateCommand(command, { platform })
      assert.equal(r.ok, true, `${platform}: ${command}: ${r.reason}`)
    }
  }

  const rejected = [
    ["node -e 'process.exit(0)'", "node-dangerous-flag"],
    ["node --eval=1", "node-dangerous-flag"],
    ["node --import ./x.js --test js", "node-dangerous-flag"],
    ["node --test --test-reporter-destination=out.txt js", "node-dangerous-flag"],
    ["node --test js.js --extra", "node-test-option"],
    ["python3 -c 'print(1)'", "python-code-exec"],
    ["python3 -m http.server", "python-module"],
    ["python3 -m pip install x", "python-module"],
    ["python3 -m pytest py", "python-pytest-template"],
    ["python3 -m pytest -q -p evil py", "python-pytest-option"],
    ["python3 -m unittest discover -p ../../x", "python-unittest-pattern"],
    ["python3 -m unittest bad/name", "python-unittest-module"],
    ["git status --ext-diff=true", "git-dangerous-flag"],
    ["git --ext-diff=true status", "git-dangerous-flag"],
    ["git --output=x status", "git-dangerous-flag"],
    ["git grep --open-files-in-pager=sh foo", "git-dangerous-flag"],
    ["git diff --pager=sh", "git-dangerous-flag"],
    ["npm run build", "npm-template"],
    ["npm exec sh", "npm-template"],
    ["node foo.js", "node-template"],
    ["python3 script.py", "python-template"],
  ]
  for (const [command, rule] of rejected) {
    for (const platform of PLATFORMS) {
      const r = validateCommand(command, { platform })
      assert.equal(r.ok, false, `${platform}: ${command}`)
      assert.match(r.reason, new RegExp(`^\\[rule:${rule}\\]`), `${platform}: ${command} -> ${r.reason}`)
    }
  }
})

test("safe node --test runs a fixture and reports pass counts", async () => {
  const dir = fixture()
  try {
    const r = await runReadShell(
      { command: "node --test js", workdir: dir },
      { baseDir: dir, platform: "linux" },
    )
    assert.equal(r.ok, true, r.error)
    assert.equal(r.exit_code, 0)
    assert.equal(r.spawn.shell, false)
    assert.deepEqual(r.argv.slice(0, 2), ["node", "--test"])
    assert.match(r.stdout, /pass 1/)
    assert.match(r.stdout, /fail 0/)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test("python3 -m unittest discover and named modules run fixtures", async () => {
  const dir = fixture()
  try {
    let r = await runReadShell(
      { command: "python3 -m unittest discover -s py -p test_*.py", workdir: dir },
      { baseDir: dir, platform: "linux" },
    )
    assert.equal(r.ok, true, r.error)
    assert.equal(r.exit_code, 0)
    assert.match(r.stdout + r.stderr, /Ran 1 test/)
    assert.match(r.stdout + r.stderr, /OK/)

    r = await runReadShell(
      { command: "python3 -m unittest py.test_sample", workdir: dir },
      { baseDir: dir, platform: "linux" },
    )
    assert.equal(r.ok, true, r.error)
    assert.match(r.stdout + r.stderr, /Ran 1 test/)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test("python3 -m pytest -q and npm test use validated spawn specs", () => {
  const dir = fixture()
  try {
    const pytest = validateCommand("python3 -m pytest -q py", { platform: "linux" })
    assert.equal(pytest.ok, true)
    assert.deepEqual(buildSpawnSpec(pytest, dir), { file: "python3", args: ["-m", "pytest", "-q", "py"], cwd: dir })
    const npmCmd = validateCommand("npm test", { platform: "linux" })
    assert.equal(npmCmd.ok, true)
    assert.deepEqual(buildSpawnSpec(npmCmd, dir), { file: "npm", args: ["test"], cwd: dir })
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test("ls -la and ls -laR allowed; write verbs still rejected", async () => {
  const dir = fixture()
  try {
    let r = await runReadShell({ command: "ls -la", workdir: dir }, { baseDir: dir })
    assert.equal(r.ok, true, r.error)
    assert.match(r.stdout, /\.hidden/)
    assert.match(r.stdout, /-rw-r--r-- 7 /)

    r = await runReadShell({ command: "ls -laR sub", workdir: dir }, { baseDir: dir })
    assert.equal(r.ok, true, r.error)
    assert.match(r.stdout, /nested\.txt/)

    for (const command of ["touch created.txt", "rm big.txt", "chmod 777 .hidden"]) {
      r = await runReadShell({ command, workdir: dir }, { baseDir: dir })
      assert.equal(r.ok, false, command)
      assert.match(r.error, /^\[rule:write-verb\]/, command)
    }
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test("output cap, timeout bounds and path confinement", async () => {
  const dir = fixture()
  const outside = mkdtempSync(path.join("/tmp", "read-shell-outside-"))
  try {
    writeFileSync(path.join(outside, "secret.txt"), "top secret\n")
    symlinkSync(path.join(outside, "secret.txt"), path.join(dir, "leak"))

    let r = await runReadShell(
      { command: "cat big.txt", workdir: dir, maxOutputBytes: 64 },
      { baseDir: dir, maxOutputBytes: 64 },
    )
    assert.equal(r.truncated, true)
    assert.ok(Buffer.byteLength(r.stdout, "utf8") <= 64)

    r = await runReadShell({ command: "cat big.txt", workdir: dir }, { baseDir: dir })
    assert.equal(r.truncated, true)
    assert.ok(Buffer.byteLength(r.stdout, "utf8") <= MAX_OUTPUT_BYTES)

    r = await runReadShell({ command: `cat ${outside}/secret.txt`, workdir: dir }, { baseDir: dir })
    assert.equal(r.ok, false)
    assert.match(r.error, /^\[rule:confine\]/)

    r = await runReadShell({ command: "cat leak", workdir: dir }, { baseDir: dir })
    assert.equal(r.ok, false)
    assert.match(r.error, /^\[rule:confine\]/)

    r = await runReadShell({ command: "ls -la", workdir: outside }, { baseDir: dir })
    assert.equal(r.ok, false)
    assert.match(r.error, /^\[rule:confine\]/)

    r = await runReadShell({ command: "ls -la /tmp/opencode", workdir: dir }, { baseDir: dir })
    assert.equal(r.ok, true, r.error)

    assert.equal(clampTimeout(undefined), DEFAULT_TIMEOUT_MS)
    assert.equal(clampTimeout(999999), MAX_TIMEOUT_MS)
    assert.equal(spawnEnv("git").GIT_CONFIG_NOSYSTEM, "1")
    assert.equal(spawnEnv("git").GIT_PAGER, "cat")
  } finally {
    rmSync(dir, { recursive: true, force: true })
    rmSync(outside, { recursive: true, force: true })
  }
})
