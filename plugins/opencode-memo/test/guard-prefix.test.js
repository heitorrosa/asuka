// Guard reminders must be emitted once as trailing system blocks, never by
// mutating the frozen orientation text (prompt-cache prefix stability).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createGuard, guardBefore, drainReminders } from "../hooks.js";

const BASE = "# memo (opencode) — prose: prompts.json (memo://summary)";
const render = (e, g) => {
  const blocks = [{ type: "text", text: e.text }];
  for (const text of drainReminders(g)) blocks.push({ type: "text", text });
  return blocks;
};

test("guardBefore queues REMIND_SEARCH once as a trailing block; frozen base is untouched", () => {
  const g = createGuard();
  const e = { text: BASE };
  guardBefore({ tool: "bash" }, g, {});
  assert.equal(g.pending.length, 1);
  const remind = g.pending[0];
  assert.match(remind, /no memory_search yet this session/);
  assert.equal(Buffer.byteLength(remind), 156);

  const first = render(e, g);
  assert.equal(e.text, BASE);
  assert.equal(first.length, 2);
  assert.equal(first[0].text, BASE);
  assert.equal(first[1].text, remind);
  assert.equal(g.pending.length, 0);
  for (const tool of ["read", "edit", "shell"]) guardBefore({ tool }, g, {});
  assert.equal(g.pending.length, 0);

  const second = render(e, g);
  const third = render(e, g);
  assert.equal(JSON.stringify(first), JSON.stringify(second));
  assert.equal(JSON.stringify(second), JSON.stringify(third));
});

test("a later reminder appends one trailing block; earlier blocks stay byte-identical", () => {
  const g = createGuard();
  const e = { text: BASE };
  guardBefore({ tool: "bash" }, g, {});
  const beforeSkill = render(e, g);
  guardBefore({ tool: "write", input: { path: "/tmp/skills/demo/SKILL.md" } }, g, {});
  assert.equal(g.pending.length, 1);
  const afterSkill = render(e, g);
  assert.equal(e.text, BASE);
  assert.equal(afterSkill.length, 3);
  assert.deepEqual(afterSkill.slice(0, 2), beforeSkill);
  assert.match(afterSkill[2].text, /skill_put/);
  assert.equal(JSON.stringify(afterSkill), JSON.stringify(render(e, g)));
});
