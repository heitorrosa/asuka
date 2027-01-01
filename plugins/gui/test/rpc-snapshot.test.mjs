import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import { registerHooks, stripTypeScriptTypes } from "node:module"
import { fileURLToPath, pathToFileURL } from "node:url"

const pluginStub = `export const Plugin = { define: (spec) => spec }`
const rpcStub = `export const Rpc = { define: (spec) => spec }`

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (["@opencode/plugin", "@opencode/plugin/rpc"].includes(specifier)) {
      return { url: `stub:${specifier}`, shortCircuit: true }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url === "stub:@opencode/plugin") return { format: "module", source: pluginStub, shortCircuit: true }
    if (url === "stub:@opencode/plugin/rpc") return { format: "module", source: rpcStub, shortCircuit: true }
    if (url.endsWith(".ts")) {
      const source = stripTypeScriptTypes(fs.readFileSync(fileURLToPath(url), "utf8"), { mode: "strip" })
      return { format: "module", source, shortCircuit: true }
    }
    return nextLoad(url, context)
  },
})

function typeOf(value) {
  if (Array.isArray(value)) return "array"
  if (value === null) return "null"
  return typeof value
}

// Minimal validator covering the JSON-schema subset used by RPC output schemas.
function validate(schema, value, path = "$") {
  const errors = []
  if (schema.type !== undefined) {
    const allowed = Array.isArray(schema.type) ? schema.type : [schema.type]
    if (!allowed.includes(typeOf(value))) {
      errors.push(`Expected ${allowed.join("|")} at '${path.replace(/^\$\.?/, "")}', got ${typeOf(value)}`)
      return errors
    }
  }
  if (typeOf(value) === "array") {
    if (schema.maxItems !== undefined && value.length > schema.maxItems) {
      errors.push(`Expected at most ${schema.maxItems} items at '${path}', got ${value.length}`)
    }
    if (schema.items) value.forEach((item, i) => errors.push(...validate(schema.items, item, `${path}[${i}]`)))
  }
  if (typeOf(value) === "object") {
    for (const key of schema.required ?? []) {
      if (!(key in value)) errors.push(`Expected required property '${key}' at '${path}'`)
    }
    for (const [key, val] of Object.entries(value)) {
      const prop = schema.properties?.[key]
      if (prop) errors.push(...validate(prop, val, `${path}.${key}`))
      else if (schema.additionalProperties === false) errors.push(`Unexpected property '${key}' at '${path}'`)
    }
  }
  return errors
}

const BOARD_DIR = "/home/h/.local/share/opencode/board"
const tasksData = JSON.parse(fs.readFileSync(`${BOARD_DIR}/ses_d363dd303ffefzggBNZn9m0YAp.tasks.json`, "utf8"))
const rawTask = Object.values(tasksData.tasks).find((t) => typeof t.evidence === "string")

function realisticTask(overrides = {}) {
  return {
    id: rawTask.id,
    status: rawTask.status,
    title: rawTask.title,
    agent: rawTask.agent,
    attempts: rawTask.attempts,
    session_id: "ses_child0001",
    session_ids: ["ses_child0001"],
    worktree: rawTask.worktree,
    deps: ["t-1"],
    files_touched: ["plugins/gui/src/rpc.ts"],
    evidence: "Envelope verified ... behind...",
    last_verdict: "success",
    ended_at: 1700000000000,
    updated_at: 1700000000000,
    created_at: 1700000000000,
    ...overrides,
  }
}

function realisticSnapshot(overrides = {}) {
  return {
    root: "ses_d363dd303ffefzggBNZn9m0YAp",
    tasks: [
      realisticTask({ id: "t-string-evidence" }),
      realisticTask({ id: "t-array-evidence", evidence: ["first", "second"] }),
      realisticTask({ id: "t-no-evidence", evidence: undefined }),
    ],
    messages: [
      { id: "msg-1-6e14d9", seq: 1, from: "main", to: "ALL", type: "INFO", body: "CHARTER", ts: 1700000000000 },
    ],
    goal: {
      version: 1,
      headline: "Audit X11 Qtile+picom rice",
      constraints: ["C1", "C2"],
      updated_at: 1700000000000,
      expanded: true,
      source_prompt: "Audit the rice and report gaps",
      expansion: { architecture: ["A1"], non_goals: ["N1"], open_gaps: ["G1"] },
    },
    ...overrides,
  }
}

test("snapshot output schema accepts string and array evidence from a realistic board fixture", async () => {
  const { Board } = await import(pathToFileURL(fileURLToPath(new URL("../src/rpc.ts", import.meta.url))).href)
  const schema = Board.methods.snapshot.output
  const snap = JSON.parse(JSON.stringify(realisticSnapshot()))
  delete snap.tasks[2].evidence
  assert.deepEqual(validate(schema, snap), [])

  // The pre-fix schema rejected a plain string evidence; prove the regression is caught.
  const oldSchema = structuredClone(schema)
  oldSchema.properties.tasks.items.properties.evidence.type = "array"
  const errors = validate(oldSchema, snap)
  assert.ok(errors.some((e) => e.includes("evidence")), `old array-only schema rejects string evidence: ${errors}`)
})

test("snapshot output schema rejects wrong types and over-long evidence arrays", async () => {
  const { Board } = await import(pathToFileURL(fileURLToPath(new URL("../src/rpc.ts", import.meta.url))).href)
  const schema = Board.methods.snapshot.output

  const badEvidence = realisticSnapshot({ tasks: [realisticTask({ evidence: 42 })] })
  assert.ok(validate(schema, badEvidence).some((e) => e.includes("evidence")), "non-string/array evidence rejected")

  const badArrayItem = realisticSnapshot({ tasks: [realisticTask({ evidence: ["ok", 7] })] })
  assert.ok(validate(schema, badArrayItem).some((e) => e.includes("evidence[1]")), "non-string array evidence rejected")

  const tooMany = realisticSnapshot({ tasks: [realisticTask({ evidence: Array.from({ length: 13 }, (_, i) => `e${i}`) })] })
  assert.ok(validate(schema, tooMany).some((e) => e.includes("at most 12")), "maxItems 12 still enforced")

  const badAttempts = realisticSnapshot({ tasks: [realisticTask({ attempts: "1" })] })
  assert.ok(validate(schema, badAttempts).some((e) => e.includes("attempts")), "wrong attempts type rejected")

  const extraProp = realisticSnapshot({ tasks: [realisticTask({ secret: "x" })] })
  assert.ok(validate(schema, extraProp).some((e) => e.includes("Unexpected property 'secret'")), "additionalProperties stays closed")

  const missingGoalFields = realisticSnapshot({
    goal: { version: 1, headline: "h", constraints: [], updated_at: null, expanded: true },
  })
  const missingErrors = validate(schema, missingGoalFields)
  assert.ok(missingErrors.some((e) => e.includes("'source_prompt'")), "source_prompt required")
  assert.ok(missingErrors.some((e) => e.includes("'expansion'")), "expansion required")

  const badExpansion = realisticSnapshot({
    goal: { ...realisticSnapshot().goal, expansion: { architecture: "A1", non_goals: [], open_gaps: [] } },
  })
  assert.ok(validate(schema, badExpansion).some((e) => e.includes("expansion.architecture")), "expansion arrays typed")

  const tooManyGoalItems = realisticSnapshot({
    goal: {
      ...realisticSnapshot().goal,
      expansion: { architecture: Array.from({ length: 13 }, (_, i) => `a${i}`), non_goals: [], open_gaps: [] },
    },
  })
  assert.ok(validate(schema, tooManyGoalItems).some((e) => e.includes("at most 12")), "expansion arrays capped at 12")
})

test("readBoardSnapshot output validates against the RPC schema with real-shaped board files", async () => {
  const tmp = fs.mkdtempSync("/tmp/opencode/gui-rpc-")
  const oldHome = process.env.HOME
  process.env.HOME = tmp
  try {
    const dir = `${tmp}/.local/share/opencode/board`
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(`${dir}/bind.json`, JSON.stringify({}))
    fs.writeFileSync(`${dir}/ses_root.json`, JSON.stringify({
      root: "ses_root",
      messages: [{ id: "msg-1", seq: 1, from: "main", to: "ALL", type: "INFO", body: "hello", ts: 1700000000000 }],
      goal: {
        version: 2,
        headline: "Goal",
        constraints: ["C1"],
        updated_at: 1700000000000,
        expanded: true,
        source_prompt: "Verbose source prompt",
        expansion: { architecture: ["A1"], non_goals: ["N1"], open_gaps: ["G1"] },
      },
    }))
    fs.writeFileSync(`${dir}/ses_root.tasks.json`, JSON.stringify({
      tasks: {
        "t-1": realisticTask({ id: "t-1", status: "done", evidence: "Envelope verified ... behind..." }),
        "t-2": realisticTask({ id: "t-2", status: "done", evidence: ["pass", "tests: 3"] }),
        "t-3": realisticTask({ id: "t-3", status: "done", evidence: Array.from({ length: 40 }, () => "e") }),
      },
    }))
    const { readBoardSnapshot } = await import(pathToFileURL(fileURLToPath(new URL("../src/index.ts", import.meta.url))).href)
    const { Board } = await import(pathToFileURL(fileURLToPath(new URL("../src/rpc.ts", import.meta.url))).href)
    const snap = await readBoardSnapshot("ses_root")
    assert.equal(typeof snap.tasks.find((t) => t.id === "t-1").evidence, "string")
    assert.ok(Array.isArray(snap.tasks.find((t) => t.id === "t-2").evidence))
    assert.ok(snap.tasks.find((t) => t.id === "t-3").evidence.length <= 12)
    assert.equal(snap.goal.source_prompt, "Verbose source prompt")
    assert.deepEqual(snap.goal.expansion, { architecture: ["A1"], non_goals: ["N1"], open_gaps: ["G1"] })
    assert.deepEqual(validate(Board.methods.snapshot.output, snap), [])
  } finally {
    if (oldHome === undefined) delete process.env.HOME
    else process.env.HOME = oldHome
    fs.rmSync(tmp, { recursive: true, force: true })
  }
})
