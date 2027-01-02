import test from "node:test";
import assert from "node:assert/strict";

import { registerTools, uiPreviewTool } from "../src/fence.js";

function fakeEditor() {
  const tools = new Map();
  return { editor: { add: (def) => tools.set(def.name, def) }, tools };
}

test("registerTools adds the exact ui_preview spec shape", () => {
  const { editor, tools } = fakeEditor();
  registerTools(editor);
  assert.deepEqual([...tools.keys()], ["ui_preview"]);
  const spec = tools.get("ui_preview");
  assert.equal(spec.name, "ui_preview");
  assert.equal(typeof spec.description, "string");
  assert.ok(spec.description.length > 0);
  assert.equal(spec.input.type, "object");
  assert.deepEqual(spec.input.required, ["outline"]);
  assert.equal(spec.input.additionalProperties, false);
  assert.deepEqual(spec.input.properties.outline.anyOf, [{ type: "string" }, { type: "object" }]);
  assert.equal(typeof spec.execute, "function");
});

test("ui_preview returns a ui fence plus TUI fallback for valid input", async () => {
  const { tools } = fakeEditor();
  registerTools({ add: (def) => tools.set(def.name, def) });
  const result = await tools.get("ui_preview").execute({
    outline: "box Status\n  item {done} Parser · landed",
  });
  assert.deepEqual(Object.keys(result), ["content"]);
  assert.match(result.content, /^```ui\nbox Status\n  item \{done\} Parser · landed\n```/);
  assert.match(result.content, /Plain text \(TUI fallback\):\nStatus\n  Parser · landed/);
});

test("ui_preview returns actionable errors for invalid input", async () => {
  const tool = uiPreviewTool();
  const bad = await tool.execute({ outline: "box A\n  buton Ship" });
  assert.match(bad.content, /Invalid ui outline:/);
  assert.match(bad.content, /unknown part `buton`; did you mean `button`/);

  const object = await tool.execute({
    outline: { nodes: [{ part: "box", text: "Status", children: [{ part: "item", tone: "done", text: "Parser" }] }] },
  });
  assert.match(object.content, /^```ui\nbox Status\n  item \{done\} Parser\n```/);

  const missing = await tool.execute({});
  assert.match(missing.content, /outline must be a string or a structured object/);
});
