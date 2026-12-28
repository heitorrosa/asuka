// Guard reminders must become a permanent part of the session's system text,
// so consecutive renders emit identical bytes (prompt-cache stability).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createGuard, guardBefore, contextSystem } from "../hooks.js";

const BASE = "# memo (opencode) — prose: prompts.json (memo://summary)";
const render = (e, g) => [{ type: "text", text: contextSystem(e, g) }];

test("guardBefore queues REMIND_SEARCH once and the system text keeps those bytes", () => {
  const g = createGuard();
  const e = { text: BASE };
  guardBefore({ tool: "bash" }, g, {});
  assert.equal(g.pending.length, 1);
  const remind = g.pending[0];
  assert.match(remind, /no memory_search yet this session/);
  assert.equal(Buffer.byteLength(remind), 156);

  const first = render(e, g);
  assert.equal(g.pending.length, 0);
  for (const tool of ["read", "edit", "shell"]) guardBefore({ tool }, g, {});
  assert.equal(g.pending.length, 0);

  const second = render(e, g);
  const third = render(e, g);
  assert.equal(JSON.stringify(first), JSON.stringify(second));
  assert.equal(JSON.stringify(second), JSON.stringify(third));
  assert.ok(second[0].text.endsWith(remind));
  assert.equal(Buffer.byteLength(second[0].text) - Buffer.byteLength(BASE), 158);
});

test("a later reminder appends once; following renders stay byte-identical", () => {
  const g = createGuard();
  const e = { text: BASE };
  guardBefore({ tool: "bash" }, g, {});
  const beforeSkill = JSON.stringify(render(e, g));
  guardBefore({ tool: "write", input: { path: "/tmp/skills/demo/SKILL.md" } }, g, {});
  assert.equal(g.pending.length, 1);
  const afterSkill = render(e, g);
  assert.match(afterSkill[0].text, /skill_put/);
  assert.ok(afterSkill[0].text.startsWith(JSON.parse(beforeSkill)[0].text));
  assert.equal(JSON.stringify(afterSkill), JSON.stringify(render(e, g)));
});
