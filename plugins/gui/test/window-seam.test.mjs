import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import { registerHooks, stripTypeScriptTypes } from "node:module"
import { fileURLToPath, pathToFileURL } from "node:url"

const pluginStub = `export function defineWindow(setup) { return { kind: "window", setup } }`
let uiStub = `export function genUi(input) { return { kind: "genUi", input } }`
let version = 0

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === "@opencode/plugin") return { url: `stub:@opencode/plugin?v=${version}`, shortCircuit: true }
    if (specifier === "@opencode/ui") return { url: `stub:@opencode/ui?v=${version}`, shortCircuit: true }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url.startsWith("stub:@opencode/plugin?")) return { format: "module", source: pluginStub, shortCircuit: true }
    if (url.startsWith("stub:@opencode/ui?")) return { format: "module", source: uiStub, shortCircuit: true }
    if (url.startsWith("file:") && url.endsWith(".ts")) {
      const source = stripTypeScriptTypes(fs.readFileSync(fileURLToPath(url), "utf8"), { mode: "strip" })
      return { format: "module", source, shortCircuit: true }
    }
    return nextLoad(url, context)
  },
})

const initUrl = pathToFileURL(fileURLToPath(new URL("../gui/init.js", import.meta.url))).href

async function loadSetup({ genUi = true } = {}) {
  uiStub = genUi
    ? `export function genUi(input) { return { kind: "genUi", input } }`
    : `export const box = () => null`
  const mod = await import(`${initUrl}?v=${++version}`)
  assert.equal(mod.default.kind, "window")
  return mod.default.setup
}

test("gui/init.js registers AddCodeBlock for ui language when both APIs exist", async () => {
  const setup = await loadSetup()
  const registered = []
  setup({ AddCodeBlock(spec) { registered.push(spec) } })

  assert.equal(registered.length, 1)
  const spec = registered[0]
  assert.deepEqual(spec.languages, ["ui"])
  assert.equal(typeof spec.render, "function")
  assert.deepEqual(spec.render({}, { code: "<box/>", streaming: true }), {
    kind: "genUi",
    input: { source: "<box/>", streaming: true },
  })
})

test("gui/init.js is a clean no-op when ctx.AddCodeBlock is missing", async () => {
  const setup = await loadSetup()
  assert.doesNotThrow(() => setup({}))
})

test("gui/init.js is a clean no-op when ui.genUi is missing", async () => {
  const setup = await loadSetup({ genUi: false })
  const registered = []
  assert.doesNotThrow(() => setup({ AddCodeBlock(spec) { registered.push(spec) } }))
  assert.equal(registered.length, 0)
})

test("gui/plugin.toml declares local contract and server-rpc capability", () => {
  const manifest = fs.readFileSync(fileURLToPath(new URL("../gui/plugin.toml", import.meta.url)), "utf8")
  assert.match(manifest, /^contract = "1\.22"$/m)
  assert.match(manifest, /^capabilities = \["server-rpc"\]$/m)
})
