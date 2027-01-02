import test from "node:test";
import assert from "node:assert/strict";

import { CHAT, LIMITS, PARTS, SPECS, TONE_WORDS, TONES } from "../src/catalog.js";
import { plainText, renderFence, validateOutline } from "../src/fence.js";

const valid = [
  "row",
  "  box Before",
  "    text One grammar per fence",
  "  arrow",
  "  box After",
  "    text One outline",
].join("\n");

test("catalog matches the upstream CHAT profile", () => {
  assert.equal(PARTS.length, 18);
  assert.deepEqual(Object.keys(TONES), ["done", "risk", "proposal", "working", "accent"]);
  assert.ok(TONE_WORDS.includes("done") && TONE_WORDS.includes("accent"));
  assert.equal(CHAT.nodes, 120);
  assert.equal(CHAT.depth, 4);
  assert.equal(CHAT.leaf_words, 32);
  assert.deepEqual(LIMITS, { maxLines: 120, maxDepth: 4, maxWordsPerLine: 32, indent: 2 });
  assert.deepEqual(SPECS.say.kids, ["tools"]);
  assert.equal(SPECS.row.kids, "any");
  assert.equal(SPECS.arrow.kids, SPECS.text.kids);
});

test("valid outline passes, including fenced input and all five tones", () => {
  const result = validateOutline("```ui\n" + valid + "\n```");
  assert.equal(result.ok, true, result.errors.join("\n"));
  assert.deepEqual(result.errors, []);
  assert.equal(result.source, valid);

  const tones = [
    "box Status",
    "  item {done} Parser",
    "  item {risk} Views",
    "  item {proposal} Draft",
    "  item {working} Building",
    "  item {accent} Pick",
    "  kv Owner: #108",
    "  say Alex {voice}: filter Lumen to Hex",
    "    tools harbor, lumen",
    "  toggle {on} Skip a closed laptop's mic",
    "  button {primary} Ship",
    "  field Message",
    "  chips voice, spoken, agent",
    "  rule",
  ].join("\n");
  assert.equal(validateOutline(tones).ok, true, validateOutline(tones).errors.join("\n"));
});

test("structured object outline validates and serializes", () => {
  const result = validateOutline({
    nodes: [
      { part: "box", text: "Status", children: [
        { part: "item", tone: "done", text: "Parser", detail: "landed" },
        { part: "kv", key: "Owner", text: "#108" },
      ] },
    ],
  });
  assert.equal(result.ok, true, result.errors.join("\n"));
  assert.equal(result.source, "box Status\n  item {done} Parser · landed\n  kv Owner: #108");
});

test("max 120 lines", () => {
  const lines = ["box Big", ...Array.from({ length: LIMITS.maxLines }, (_, i) => `  text Line ${i}`)];
  const result = validateOutline(lines.join("\n"));
  assert.equal(result.ok, false);
  assert.ok(result.errors.some((e) => /121 lines; the most is 120/.test(e)));
});

test("max 4 nested frames", () => {
  const lines = ["row", "  box A", "    box B", "      box C", "        box D", "          text Too deep"];
  const result = validateOutline(lines.join("\n"));
  assert.equal(result.ok, false);
  assert.ok(result.errors.some((e) => /frames nested 5 deep; the most is 4/.test(e)));
});

test("max 32 words on one line", () => {
  const result = validateOutline("text " + Array.from({ length: 32 }, (_, i) => `w${i}`).join(" "));
  assert.equal(result.ok, false);
  assert.ok(result.errors.some((e) => /33 words on one line; the most is 32/.test(e)));
});

test("2-space indent, spaces only", () => {
  const odd = validateOutline("box A\n   text Three spaces");
  assert.equal(odd.ok, false);
  assert.ok(odd.errors.some((e) => /indent by two spaces a level/.test(e)));

  const tabs = validateOutline("box A\n\ttext Tabbed");
  assert.equal(tabs.ok, false);
  assert.ok(tabs.errors.some((e) => /indent with spaces, not tabs/.test(e)));

  const skip = validateOutline("box A\n    text Skipped a level");
  assert.equal(skip.ok, false);
  assert.ok(skip.errors.some((e) => /indent two spaces under `box`/.test(e)));

  const first = validateOutline("  box Indented first line");
  assert.equal(first.ok, false);
  assert.ok(first.errors.some((e) => /the first line of an outline isn't indented/.test(e)));
});

test("unknown part gets a did-you-mean", () => {
  const result = validateOutline("box A\n  buton Ship");
  assert.equal(result.ok, false);
  assert.ok(result.errors.some((e) => /unknown part `buton`; did you mean `button`/.test(e)));
});

test("unknown tone rejected, toggle needs on/off", () => {
  const result = validateOutline("box A\n  item {bogus} Nope");
  assert.equal(result.ok, false);
  assert.ok(result.errors.some((e) => /unknown tone `\{bogus\}`/.test(e)));

  const toggle = validateOutline("screen Settings\n  toggle {maybe} Label");
  assert.equal(toggle.ok, false);
  assert.ok(toggle.errors.some((e) => /`toggle` needs \{on\} or \{off\}/.test(e)));
});

test("kids rules and required words", () => {
  const kids = validateOutline("arrow\n  text Below");
  assert.equal(kids.ok, false);
  assert.ok(kids.errors.some((e) => /`arrow` takes nothing under it/.test(e)));

  const sayKids = validateOutline("screen A\n  say Kit: hi\n    text Wrong");
  assert.equal(sayKids.ok, false);
  assert.ok(sayKids.errors.some((e) => /`say` takes only `tools` under it/.test(e)));

  const empty = validateOutline("```ui\n\n```");
  assert.equal(empty.ok, false);
  assert.ok(empty.errors.some((e) => /the ui fence is empty/.test(e)));

  const kv = validateOutline("box A\n  kv MissingColon");
  assert.equal(kv.ok, false);
  assert.ok(kv.errors.some((e) => /`kv` is written/.test(e)));

  const unclosed = validateOutline("```ui\nbox A\n  text Still writing");
  assert.equal(unclosed.ok, false);
  assert.ok(unclosed.errors.some((e) => /the ui fence is never closed/.test(e)));
});

test("renderFence returns the fenced block plus plain-text fallback", () => {
  const out = renderFence(valid);
  assert.ok(out.startsWith("```ui\n" + valid + "\n```"));
  assert.match(out, /Plain text \(TUI fallback\):/);
  assert.match(out, /Before/);
  assert.equal(plainText("box Status\n  item {done} Parser · landed"), "Status\n  Parser · landed");
  assert.equal(plainText("row\n  box A\n  arrow\n  box B"), "  A\n  →\n  B");
});
