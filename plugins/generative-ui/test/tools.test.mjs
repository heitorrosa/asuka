import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";

import { registerTools, uiPreviewTool } from "../src/fence.js";
import { buildPreviewDocument, buildWrapper, htmlPreviewTool, registerHtmlTools } from "../src/html.js";
import { GUIDANCE } from "../src/tokens.js";

const PREVIEW_DIR = "/tmp/opencode/generative-ui/previews";

function descriptorLine(content) {
  const lines = content.trim().split("\n").filter((line) => /^\{.*\}$/.test(line.trim()));
  assert.equal(lines.length, 1);
  return lines[0].trim();
}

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

test("registerTools and registerHtmlTools register [\"ui_preview\", \"ui_preview_html\"] in order", () => {
  const entry = readFileSync(new URL("../index.js", import.meta.url), "utf8");
  assert.match(entry, /import\s+\{[^}]*\bregisterHtmlTools\b[^}]*\}\s+from\s+["']\.\/src\/html\.js["']/);
  assert.deepEqual(entry.match(/register(?:Html)?Tools\(editor\)/g), ["registerTools(editor)", "registerHtmlTools(editor)"]);
  const { editor, tools } = fakeEditor();
  registerTools(editor);
  registerHtmlTools(editor);
  assert.deepEqual([...tools.keys()], ["ui_preview", "ui_preview_html"]);
});

test("ui_preview description carries GUIDANCE and output keys stay [\"content\"]", async () => {
  const tool = uiPreviewTool();
  assert.ok(tool.description.includes(GUIDANCE));
  assert.match(tool.description, /--chart-1 to --chart-6/);
  const result = await tool.execute({ outline: "box Status\n  item {done} Parser · landed" });
  assert.deepEqual(Object.keys(result), ["content"]);
});

test("ui_preview_html executes valid HTML with descriptor and plain-text fallback", async () => {
  const html = "<p>Coherence</p>";
  const title = "Demo";
  const result = await htmlPreviewTool().execute({ html, title });
  assert.deepEqual(Object.keys(result), ["content"]);
  assert.ok(result.content.startsWith("Coherence\n"));
  const line = descriptorLine(result.content);
  const desc = JSON.parse(line);
  assert.equal(line, JSON.stringify(Object.fromEntries(Object.entries(desc).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))));
  assert.equal(desc.version, 1);
  assert.equal(desc.kind, "html");
  assert.deepEqual(desc.diagnostics, []);
  assert.equal(desc.path, `${PREVIEW_DIR}/${desc.sha256}.html`);
  assert.equal(desc.file_url, `file://${desc.path}`);
  assert.equal(readFileSync(desc.path, "utf8"), buildWrapper(buildPreviewDocument(html, title), title));
});

test("ui_preview_html rejects unsafe HTML without writing a file", async () => {
  const html = "<style>body{height:100vh}</style>";
  const path = `${PREVIEW_DIR}/${createHash("sha256").update(html, "utf8").digest("hex")}.html`;
  assert.equal(existsSync(path), false);
  const result = await htmlPreviewTool().execute({ html });
  assert.match(result.content, /^Invalid ui_preview_html:\n/);
  const line = descriptorLine(result.content);
  const desc = JSON.parse(line);
  assert.ok(desc.diagnostics.some((d) => /viewport-height units/.test(d)));
  assert.deepEqual(desc.diagnostics, [...desc.diagnostics].sort());
  assert.equal(desc.bytes, 0);
  assert.equal(existsSync(desc.path), false);
  assert.equal(desc.path, path);
});
