import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync } from "node:fs";

import {
  validateHtml,
  buildPreviewDocument,
  buildWrapper,
  htmlToText,
  htmlPreviewTool,
  registerHtmlTools,
} from "../src/html.js";
import { BASE_CSS, DEFAULT_THEME_CSS } from "../src/tokens.js";

const CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; " +
  "img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'";

const PREVIEW_DIR = "/tmp/opencode/generative-ui/previews";

function descriptorLine(content) {
  const lines = content.trim().split("\n").filter((line) => /^\{.*\}$/.test(line.trim()));
  assert.equal(lines.length, 1);
  return lines[0].trim();
}

function previewFiles() {
  return existsSync(PREVIEW_DIR) ? readdirSync(PREVIEW_DIR).sort() : [];
}

test("buildPreviewDocument injects DEFAULT_THEME_CSS, BASE_CSS, CSP meta and agent HTML", () => {
  const doc = buildPreviewDocument("<p>Hello</p>", "Demo & Test");
  assert.ok(doc.includes(DEFAULT_THEME_CSS));
  assert.ok(doc.includes(BASE_CSS));
  assert.ok(doc.includes(`<meta http-equiv="Content-Security-Policy" content="${CSP}">`));
  assert.ok(doc.includes("<body><p>Hello</p></body>"));
  assert.ok(doc.includes("<title>Demo &amp; Test</title>"));
  assert.doesNotMatch(doc, /\bnonce=|\b20\d\d-\d\d-\d\d/);
});

test("CSP meta is exact and omits the ignored sandbox directive", () => {
  const meta = buildPreviewDocument("<p>Hi</p>").match(/<meta http-equiv="Content-Security-Policy"[^>]*>/)[0];
  assert.ok(meta.includes(`content="${CSP}"`));
  assert.doesNotMatch(meta, /sandbox/i);
});

test("escapes & \" < > in srcdoc and never emits allow-same-origin", () => {
  const wrapper = buildWrapper('</iframe><script>alert(1)</script>&"<>');
  assert.ok(wrapper.includes("&lt;/iframe&gt;"));
  assert.ok(wrapper.includes("&amp;&quot;&lt;&gt;"));
  const srcdoc = wrapper.split('srcdoc="')[1].split('" title=')[0];
  assert.ok(!srcdoc.includes("</iframe>"));
  assert.ok(wrapper.includes('sandbox="allow-scripts allow-forms"'));
  for (const forbidden of ["allow-same-origin", "allow-top-navigation", "allow-popups"]) {
    assert.ok(!wrapper.includes(forbidden));
  }
});

test("rejects CSP breakout vectors before writing any file", async () => {
  const vectors = [
    '<base href="https://x/">',
    '<meta http-equiv="refresh" content="0;url=https://x/">',
    '<script src="https://x/a.js"></script>',
    '<link href="https://x/a.css">',
    "<style>@import url(https://x/a.css)</style>",
    "<style>.a{background:url(http://x/a.png)}</style>",
    "<style>.a{background:url(file:///etc/passwd)}</style>",
    "data:text/html,<script>alert(1)</script>",
  ];
  for (const html of vectors) {
    const result = validateHtml(html);
    assert.equal(result.ok, false, html);
    assert.ok(result.errors.length > 0, html);
  }
  const before = previewFiles();
  const failed = await htmlPreviewTool().execute({ html: vectors[0] });
  assert.ok(failed.content.includes("rejects"));
  assert.deepEqual(previewFiles(), before);
});

test("propagates coherence errors and enforces size and emptiness", () => {
  for (const html of [
    "<style>html{height:100vh}</style><p>Hi</p>",
    "<style>html{background:#000}</style><p>Hi</p>",
    "",
    "a".repeat(256 * 1024 + 1),
  ]) {
    const result = validateHtml(html);
    assert.equal(result.ok, false);
    assert.ok(result.errors.length > 0);
  }
});

test("htmlToText strips tags, scripts, styles and comments", () => {
  const text = htmlToText("<p>Hello <b>world</b></p><script>alert(1)</script><style>body{}</style><!-- x -->");
  assert.equal(text, "Hello world");
  assert.ok(!text.includes("<"));
  assert.ok(!text.includes("alert(1)"));
});

test("htmlPreviewTool exposes the frozen ui_preview_html schema", () => {
  const tool = htmlPreviewTool();
  assert.equal(tool.name, "ui_preview_html");
  assert.equal(typeof tool.description, "string");
  assert.ok(tool.description.length > 0);
  assert.deepEqual(tool.input.required, ["html"]);
  assert.equal(tool.input.additionalProperties, false);
  assert.deepEqual(Object.keys(tool.input.properties), ["html", "title"]);
  assert.deepEqual(tool.input.properties.html, { type: "string" });
  assert.deepEqual(tool.input.properties.title, { type: "string" });
  let added = [];
  registerHtmlTools({ add: (def) => added.push(def) });
  assert.equal(added.length, 1);
  assert.equal(added[0].name, "ui_preview_html");
});

test("execute returns plain-text fallback plus one sorted-key JSON descriptor", async () => {
  const result = await htmlPreviewTool().execute({ html: "<h1>Hello</h1>" });
  assert.deepEqual(Object.keys(result), ["content"]);
  assert.ok(result.content.includes("Hello"));
  const line = descriptorLine(result.content);
  const desc = JSON.parse(line);
  assert.deepEqual(Object.keys(desc), ["bytes", "diagnostics", "file_url", "kind", "path", "sha256", "version"]);
  assert.equal(desc.version, 1);
  assert.equal(desc.kind, "html");
  assert.deepEqual(desc.diagnostics, []);
});

test("descriptor path and file_url are content-addressed under /tmp/opencode/generative-ui/previews", async () => {
  const html = "<p>Addressed</p>";
  const result = await htmlPreviewTool().execute({ html });
  const desc = JSON.parse(descriptorLine(result.content));
  const sha256 = createHash("sha256").update(html, "utf8").digest("hex");
  assert.equal(desc.sha256, sha256);
  assert.equal(desc.path, `${PREVIEW_DIR}/${sha256}.html`);
  assert.equal(desc.file_url, `file://${desc.path}`);
  assert.equal(desc.bytes, readFileSync(desc.path).length);
});

test("written preview file equals buildWrapper(buildPreviewDocument(html, title), title)", async () => {
  const html = "<p>Written</p>";
  const title = "Written Title";
  const result = await htmlPreviewTool().execute({ html, title });
  const desc = JSON.parse(descriptorLine(result.content));
  assert.equal(readFileSync(desc.path, "utf8"), buildWrapper(buildPreviewDocument(html, title), title));
});

test("produces identical wrapper bytes, path and diagnostics for identical input", async () => {
  const tool = htmlPreviewTool();
  const args = { html: "<p>Repeatable</p>", title: "Same" };
  const a = await tool.execute(args);
  const b = await tool.execute(args);
  const da = JSON.parse(descriptorLine(a.content));
  const db = JSON.parse(descriptorLine(b.content));
  const htmlA = readFileSync(da.path);
  const htmlB = readFileSync(db.path);
  assert.equal(Buffer.compare(htmlA, htmlB), 0);
  assert.equal(descriptorLine(a.content), descriptorLine(b.content));
  assert.deepEqual(da.diagnostics, db.diagnostics);
});

test("distinct inputs produce distinct sha256 paths", async () => {
  const tool = htmlPreviewTool();
  const a = JSON.parse(descriptorLine((await tool.execute({ html: "<p>A</p>" })).content));
  const b = JSON.parse(descriptorLine((await tool.execute({ html: "<p>B</p>" })).content));
  assert.notEqual(a.sha256, b.sha256);
  assert.notEqual(a.path, b.path);
});
