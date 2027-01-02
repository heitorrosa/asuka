import test from "node:test"
import assert from "node:assert/strict"
import { mkdtempSync, writeFileSync, mkdirSync, rmSync } from "node:fs"
import os from "node:os"
import path from "node:path"
import {
  validateCommand,
  buildSpawnSpec,
  resetShellCache,
  runReadShell,
} from "../allowlist.js"

const PLATFORMS = ["linux", "win32"]

test("universal verbs accepted identically on linux and win32", () => {
  const cases = [
    ["ls -a", "ls"],
    ["ls /tmp", "ls"],
    ["cat file", "cat"],
    ["cat a b", "cat"],
    ["head file", "head"],
    ["head -n 5 file", "head"],
    ["tail file", "tail"],
    ["tail -n 5 file", "tail"],
    ["tail --lines=5 file", "tail"],
    ["wc file", "wc"],
    ["wc -l file", "wc"],
    ["stat file", "stat"],
    ["test -e /tmp", "test"],
    ["test -f /tmp", "test"],
    ["test -d /tmp", "test"],
    ["test -s /tmp", "test"],
  ]
  for (const platform of PLATFORMS) {
    for (const [command, verb] of cases) {
      const r = validateCommand(command, { platform })
      assert.equal(r.ok, true, `${platform}: ${command}`)
      assert.equal(r.kind, "inproc", `${platform}: ${command}`)
      assert.equal(r.verb, verb, `${platform}: ${command}`)
    }
  }
})

test("aliases map to the same in-process handlers on both platforms", () => {
  for (const platform of PLATFORMS) {
    let r = validateCommand("Get-ChildItem /tmp", { platform })
    assert.equal(r.ok, true)
    assert.equal(r.kind, "inproc")
    assert.equal(r.verb, "ls")
    r = validateCommand("Get-ChildItem -a /tmp", { platform })
    assert.equal(r.ok, true)
    assert.equal(r.verb, "ls")
    r = validateCommand("Get-Content file", { platform })
    assert.equal(r.ok, true)
    assert.equal(r.verb, "cat")
    r = validateCommand("Get-Item file", { platform })
    assert.equal(r.ok, true)
    assert.equal(r.verb, "stat")
    r = validateCommand("Test-Path -Path /tmp", { platform })
    assert.equal(r.ok, true)
    assert.equal(r.verb, "test")
    assert.deepEqual(r.opArgs, ["-e", "/tmp"])
    r = validateCommand("Test-Path /tmp", { platform })
    assert.equal(r.ok, true)
    assert.equal(r.verb, "test")
    assert.deepEqual(r.opArgs, ["-e", "/tmp"])
  }
})

test("test enforces exactly 3 tokens, -e|-f|-d|-s, non-option path", () => {
  for (const platform of PLATFORMS) {
    for (const command of ["test", "test -e a b", "test -x /tmp", "test -e -f"]) {
      assert.equal(validateCommand(command, { platform }).ok, false, command)
    }
  }
})

test("tail follow flags rejected; tail -n 5 allowed", () => {
  for (const platform of PLATFORMS) {
    for (const command of [
      "tail -f file",
      "tail -F file",
      "tail --follow file",
      "tail --follow=name file",
      "tail --retry file",
      "tail --pid 123 file",
      "tail -nf file",
    ]) {
      assert.equal(validateCommand(command, { platform }).ok, false, `${platform}: ${command}`)
    }
    assert.equal(validateCommand("tail -n 5 file", { platform }).ok, true)
    assert.equal(validateCommand("tail --lines=5 file", { platform }).ok, true)
  }
})

test("ls --hyperlink rejected; unknown options rejected", () => {
  for (const platform of PLATFORMS) {
    assert.equal(validateCommand("ls --hyperlink /tmp", { platform }).ok, false)
    assert.equal(validateCommand("ls --hyperlink=auto /tmp", { platform }).ok, false)
    assert.equal(validateCommand("ls -la /tmp", { platform }).ok, true)
    assert.equal(validateCommand("ls -l /tmp", { platform }).ok, true)
    assert.equal(validateCommand("ls a b", { platform }).ok, false)
  }
})

test("argument validation rejects malformed forms on both platforms", () => {
  for (const platform of PLATFORMS) {
    for (const command of [
      "cat",
      "cat -n file",
      "head",
      "head -n x file",
      "head -n file",
      "head a b",
      "tail -n -1 file",
      "wc",
      "wc a b",
      "wc -lw file",
      "stat",
      "stat a b",
      "stat -L file",
      "Test-Path",
      "Test-Path a b",
      "Get-ChildItem a b",
      "Get-Content",
    ]) {
      assert.equal(validateCommand(command, { platform }).ok, false, `${platform}: ${command}`)
    }
  }
})

test("metacharacter and write-verb rejections still hold", () => {
  for (const platform of PLATFORMS) {
    for (const command of ["ls; cat x", "ls | cat", "ls && true", "ls > out", "ls $(pwd)"]) {
      assert.equal(validateCommand(command, { platform }).ok, false, `${platform}: ${command}`)
    }
    for (const command of ["rm -rf /tmp/x", "touch /tmp/x", "chmod 777 x"]) {
      assert.equal(validateCommand(command, { platform }).ok, false, `${platform}: ${command}`)
    }
    assert.equal(validateCommand("Get-ChildItem [a]", { platform }).ok, false)
  }
})

test("rg, git and node validation unchanged on both platforms", () => {
  for (const platform of PLATFORMS) {
    assert.equal(validateCommand("rg foo .", { platform }).ok, true)
    assert.equal(validateCommand("rg foo .", { platform }).kind, "rg")
    assert.equal(validateCommand("rg --pre sh x", { platform }).ok, false)
    assert.equal(validateCommand("git status", { platform }).ok, true)
    assert.equal(validateCommand("git status", { platform }).kind, "git")
    assert.equal(validateCommand("git push", { platform }).ok, false)
    assert.equal(validateCommand("node --check foo.js", { platform }).ok, true)
    assert.equal(validateCommand("node --check foo.js", { platform }).kind, "node")
    assert.equal(validateCommand("node foo.js", { platform }).ok, false)
    assert.equal(validateCommand("node --check -x", { platform }).ok, false)
  }
})

test("buildSpawnSpec never spawns for in-process verbs and keeps native argv", () => {
  for (const platform of PLATFORMS) {
    const parsed = validateCommand("ls -a /tmp", { platform })
    assert.equal(parsed.ok, true)
    const spec = buildSpawnSpec(parsed, "/tmp")
    assert.equal(spec.file, null)
    assert.deepEqual(spec.args, [])
    assert.equal("shell" in spec, false)
  }
  const rg = validateCommand("rg foo .", { platform: "linux" })
  const spec = buildSpawnSpec(rg, "/tmp")
  assert.equal(spec.file, "rg")
  assert.deepEqual(spec.args, ["foo", "."])
})

test("resetShellCache remains a callable no-op", () => {
  assert.equal(resetShellCache(), undefined)
})

test("in-process verbs: ls/cat/head/tail/wc/stat/test on temp fixtures", async () => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "read-shell-test-"))
  try {
    mkdirSync(path.join(dir, "sub"))
    writeFileSync(path.join(dir, ".hidden"), "secret\n")
    writeFileSync(path.join(dir, "a.txt"), "one\ntwo\nthree\nfour\nfive\n")
    writeFileSync(path.join(dir, "b.txt"), "alpha beta\ngamma\n")
    writeFileSync(path.join(dir, "empty.txt"), "")
    for (const platform of PLATFORMS) {
      const opts = { baseDir: dir, platform }

      let r = await runReadShell({ command: "ls", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.exit_code, 0)
      assert.equal(r.stdout, "a.txt\nb.txt\nempty.txt\nsub/\n")
      assert.equal(r.in_process, true)
      assert.equal(r.spawn.shell, false)

      r = await runReadShell({ command: "ls -a", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, ".hidden\na.txt\nb.txt\nempty.txt\nsub/\n")

      r = await runReadShell({ command: "cat a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "one\ntwo\nthree\nfour\nfive\n")

      r = await runReadShell({ command: `cat ${path.join(dir, "a.txt")}`, workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "one\ntwo\nthree\nfour\nfive\n")

      r = await runReadShell({ command: "head a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "one\ntwo\nthree\nfour\nfive\n")

      r = await runReadShell({ command: "head -n 2 a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "one\ntwo\n")

      r = await runReadShell({ command: "tail -n 2 a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "four\nfive\n")

      r = await runReadShell({ command: "tail -n 0 a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "")

      r = await runReadShell({ command: "wc b.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "2 3 17 b.txt\n")

      r = await runReadShell({ command: "wc -l b.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "2 b.txt\n")

      r = await runReadShell({ command: "wc -w b.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "3 b.txt\n")

      r = await runReadShell({ command: "wc -c b.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "17 b.txt\n")

      r = await runReadShell({ command: "stat a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      const info = JSON.parse(r.stdout)
      assert.equal(info.size, 24)
      assert.equal(info.isDirectory, false)
      assert.equal(info.isFile, true)
      assert.match(info.mtime, /^\d{4}-\d{2}-\d{2}T/)

      r = await runReadShell({ command: "stat sub", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(JSON.parse(r.stdout).isDirectory, true)

      r = await runReadShell({ command: "test -e a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.exit_code, 0)
      assert.equal(r.stdout, "")

      r = await runReadShell({ command: "test -f a.txt", workdir: dir }, opts)
      assert.equal(r.exit_code, 0)

      r = await runReadShell({ command: "test -d sub", workdir: dir }, opts)
      assert.equal(r.exit_code, 0)

      r = await runReadShell({ command: "test -s b.txt", workdir: dir }, opts)
      assert.equal(r.exit_code, 0)

      r = await runReadShell({ command: "test -s empty.txt", workdir: dir }, opts)
      assert.equal(r.exit_code, 1)
      assert.equal(r.ok, false)
      assert.equal(r.stdout, "")

      r = await runReadShell({ command: "test -e missing.txt", workdir: dir }, opts)
      assert.equal(r.exit_code, 1)
      assert.equal(r.stdout, "")

      r = await runReadShell({ command: "Get-ChildItem .", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "a.txt\nb.txt\nempty.txt\nsub/\n")

      r = await runReadShell({ command: "Get-Content a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(r.stdout, "one\ntwo\nthree\nfour\nfive\n")

      r = await runReadShell({ command: "Get-Item a.txt", workdir: dir }, opts)
      assert.equal(r.ok, true)
      assert.equal(JSON.parse(r.stdout).size, 24)

      r = await runReadShell({ command: "Test-Path -Path a.txt", workdir: dir }, opts)
      assert.equal(r.exit_code, 0)
      r = await runReadShell({ command: "Test-Path missing.txt", workdir: dir }, opts)
      assert.equal(r.exit_code, 1)
    }
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test("head and tail default to 10 lines", async () => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "read-shell-test-"))
  try {
    const content = Array.from({ length: 15 }, (_, i) => `l${i + 1}`).join("\n") + "\n"
    writeFileSync(path.join(dir, "many.txt"), content)
    let r = await runReadShell({ command: "head many.txt", workdir: dir }, { baseDir: dir, platform: "linux" })
    assert.equal(r.ok, true)
    assert.equal(r.stdout, Array.from({ length: 10 }, (_, i) => `l${i + 1}`).join("\n") + "\n")
    r = await runReadShell({ command: "tail many.txt", workdir: dir }, { baseDir: dir, platform: "win32" })
    assert.equal(r.ok, true)
    assert.equal(r.stdout, Array.from({ length: 10 }, (_, i) => `l${i + 6}`).join("\n") + "\n")
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test("missing file is an error with exit_code 1, not a spawn error", async () => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "read-shell-test-"))
  try {
    let r = await runReadShell({ command: "cat nope.txt", workdir: dir }, { baseDir: dir, platform: "linux" })
    assert.equal(r.ok, false)
    assert.equal(r.exit_code, 1)
    assert.equal(r.in_process, true)
    assert.match(r.stderr, /cat:/)
    r = await runReadShell({ command: "ls nope", workdir: dir }, { baseDir: dir, platform: "win32" })
    assert.equal(r.ok, false)
    assert.equal(r.exit_code, 1)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test("runReadShell runs ls /tmp in-process on both platforms without invoking spawn", async () => {
  for (const platform of PLATFORMS) {
    let spawned = 0
    const r = await runReadShell(
      { command: "ls /tmp", workdir: "/tmp" },
      {
        baseDir: "/tmp",
        platform,
        spawn: () => {
          spawned++
          throw new Error("should not spawn")
        },
      },
    )
    assert.equal(r.ok, true, platform)
    assert.equal(r.exit_code, 0)
    assert.equal(r.in_process, true)
    assert.equal(r.spawn.shell, false)
    assert.equal(r.spawn.file, null)
    assert.equal(spawned, 0)
    const lines = r.stdout.split("\n").filter(Boolean)
    assert.ok(lines.length >= 0)
    assert.equal(lines.some((l) => l.startsWith(".")), false)
  }
})

test("runReadShell spawns native binaries with shell false", async () => {
  let calls = []
  const fakeSpawn = (file, args, options) => {
    calls.push({ file, args, options })
    const handlers = {}
    const child = {
      stdout: { setEncoding() {}, on() {} },
      stderr: { setEncoding() {}, on() {} },
      on(event, fn) {
        handlers[event] = fn
        if (event === "close") queueMicrotask(() => fn(0, null))
      },
      kill() {},
    }
    return child
  }
  const r = await runReadShell(
    { command: "rg foo .", workdir: "/tmp" },
    { baseDir: "/tmp", platform: "win32", spawn: fakeSpawn },
  )
  assert.equal(r.ok, true)
  assert.equal(r.exit_code, 0)
  assert.equal(r.in_process, false)
  assert.equal(r.spawn.shell, false)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].options.shell, false)
  assert.equal(calls[0].file, "rg")
})
