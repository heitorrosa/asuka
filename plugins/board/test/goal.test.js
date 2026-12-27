import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
  GOAL_MAX_CONSTRAINTS,
  GOAL_MAX_CONSTRAINT_CHARS,
  GOAL_MAX_SOURCE_PROMPT_CHARS,
  GOAL_MAX_EXPANSION_ITEMS,
  GOAL_MAX_EXPANSION_CHARS,
  normalizeBoard,
  normalizeConstraints,
  normalizeGoalExpansion,
} from "../src/tools/context.js";
import { renderGoalBlock } from "../src/digest.js";
import { registerTools } from "../src/tools/index.js";
import { BoardStore } from "../src/store.js";
import { BOARD_TOOLS, check, createRoleGate, resolveRole } from "../src/roles.js";

const ROOT = "ses-goal-root";

function harness() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-goal-"));
  const store = new BoardStore({ dir, lock_lease_ms: 30000 });
  const tools = new Map();
  const deps = {
    ctx: {
      session: {
        get: async ({ sessionID }) => (sessionID === ROOT ? {} : { parentID: ROOT }),
      },
    },
    store,
    tasks: { list: () => [], get: () => null },
    config: {},
  };
  registerTools({ add: (def) => tools.set(def.name, def) }, deps);
  return { dir, store, tools, deps };
}

function parse(res) {
  return JSON.parse(res.content);
}

const mainCtx = { sessionID: ROOT };

const DEFAULT_EXPANSION = { architecture: [], non_goals: [], open_gaps: [] };
const DEFAULT_GOAL = {
  version: 0,
  headline: "",
  constraints: [],
  updated_at: null,
  source_prompt: "",
  expanded: false,
  expansion: DEFAULT_EXPANSION,
};

test("normalizeBoard(root, value) defaults goal on existing boards", () => {
  const board = normalizeBoard(ROOT, { messages: [], next_seq: 1, participants: [], dedupe: {} });
  assert.deepEqual(board.goal, DEFAULT_GOAL);
  assert.equal(board.root, ROOT);

  // Legacy (board, root) call order stays compatible for existing callers.
  const legacy = normalizeBoard({ messages: [] }, ROOT);
  assert.deepEqual(legacy.goal, DEFAULT_GOAL);

  const partial = normalizeBoard(ROOT, {
    goal: { version: 3, headline: "Legacy", constraints: ["c1"], updated_at: 42 },
  });
  assert.deepEqual(partial.goal, {
    version: 3,
    headline: "Legacy",
    constraints: ["c1"],
    updated_at: 42,
    source_prompt: "",
    expanded: false,
    expansion: DEFAULT_EXPANSION,
  });
});

test("goal constraints are trimmed, capped at 200 chars, deduped and capped at 12 entries", () => {
  const long = "  " + "x".repeat(GOAL_MAX_CONSTRAINT_CHARS + 50) + "  ";
  const out = normalizeConstraints([
    "  keep  ",
    "keep",
    long,
    "   ",
    42,
    ...Array.from({ length: 20 }, (_, i) => `c${i}`),
  ]);
  assert.equal(out[0], "keep");
  assert.equal(out[1].length, GOAL_MAX_CONSTRAINT_CHARS);
  assert.equal(new Set(out).size, out.length);
  assert.ok(out.length <= GOAL_MAX_CONSTRAINTS);
  assert.equal(out.length, GOAL_MAX_CONSTRAINTS);
});

test("board_goal_set increments version monotonically and persists in <root>.json", async () => {
  const { store, tools } = harness();
  const set = tools.get("board_goal_set");
  const first = parse(await set.execute({ headline: " Ship it ", constraints: [" a ", "b"] }, mainCtx));
  assert.equal(first.ok, true);
  assert.equal(first.goal.version, 1);
  assert.equal(first.goal.headline, "Ship it");
  assert.deepEqual(first.goal.constraints, ["a", "b"]);
  assert.equal(typeof first.goal.updated_at, "number");

  const second = parse(
    await set.execute(
      { headline: "Next", constraints: ["c"], expected_version: 1 },
      mainCtx,
    ),
  );
  assert.equal(second.goal.version, 2);
  assert.equal(second.goal.headline, "Next");
  assert.deepEqual(second.goal.constraints, ["c"]);

  assert.deepEqual(store.readBoard(ROOT).goal, second.goal);
  assert.ok(fs.existsSync(path.join(store.dir, `${ROOT}.json`)));
});

test("board_goal_amend appends under the 12-entry cap with monotonic version increment", async () => {
  const { store, tools } = harness();
  const set = tools.get("board_goal_set");
  const amend = tools.get("board_goal_amend");
  await set.execute({ headline: "Goal", constraints: Array.from({ length: 11 }, (_, i) => `c${i}`) }, mainCtx);

  const appended = parse(await amend.execute({ constraint: "   " + "z".repeat(250) }, mainCtx));
  assert.equal(appended.ok, true);
  assert.equal(appended.goal.version, 2);
  assert.equal(appended.goal.constraints.length, GOAL_MAX_CONSTRAINTS);
  assert.equal(appended.goal.constraints[11].length, GOAL_MAX_CONSTRAINT_CHARS);

  const atCap = parse(await amend.execute({ constraint: "  overflow  ", expected_version: 2 }, mainCtx));
  assert.equal(atCap.goal.version, 3);
  assert.equal(atCap.goal.constraints.length, GOAL_MAX_CONSTRAINTS);
  assert.ok(!atCap.goal.constraints.includes("overflow"));
  assert.deepEqual(store.readBoard(ROOT).goal, atCap.goal);
});

test("expected_version mismatch returns an error and leaves goal unchanged", async () => {
  const { store, tools } = harness();
  const set = tools.get("board_goal_set");
  const amend = tools.get("board_goal_amend");
  await set.execute({ headline: "Base", constraints: ["one"] }, mainCtx);

  const badSet = parse(await set.execute({ headline: "Bad", expected_version: 0 }, mainCtx));
  assert.match(badSet.message, /Stale goal version/);
  const badAmend = parse(await amend.execute({ constraint: "two", expected_version: 99 }, mainCtx));
  assert.match(badAmend.message, /Stale goal version/);
  assert.equal(store.readBoard(ROOT).goal.version, 1);
  assert.equal(store.readBoard(ROOT).goal.headline, "Base");
  assert.deepEqual(store.readBoard(ROOT).goal.constraints, ["one"]);
});

test("non-main denial for worker, reviewer, unbound and bound conductor sessions", async () => {
  const { store, tools, deps } = harness();
  for (const toolName of ["board_goal_set", "board_goal_amend"]) {
    assert.ok(BOARD_TOOLS.includes(toolName));
    for (const role of ["worker", "reviewer", "unbound"]) {
      assert.equal(check(role, toolName).ok, false, `${role} ${toolName}`);
    }
    assert.equal(check("conductor", toolName).ok, true, `conductor ${toolName}`);

    for (const sid of ["ses_worker", "ses_reviewer", "ses_unbound"]) {
      const res = parse(
        await tools.get(toolName).execute(
          toolName === "board_goal_set" ? { headline: "x" } : { constraint: "x" },
          { sessionID: sid },
        ),
      );
      assert.match(res.message, /Only the root/);
    }
    assert.equal(normalizeBoard(ROOT, store.readBoard(ROOT)).goal.version, 0);
  }

  // Even a top-level session that resolveRole calls conductor must be denied
  // when it is not the root identity itself.
  const boundMain = "ses-bound-top";
  store.writeBind({ [boundMain]: ROOT });
  const topCtx = { session: { get: async () => ({ parentID: null }) } };
  assert.equal(await resolveRole({ sessionID: boundMain, root: ROOT, store, ctx: topCtx }), "conductor");
  const gate = createRoleGate({ store, ctx: topCtx });
  assert.equal(await gate.beforeTool({ tool: "board_goal_set", sessionID: boundMain }, { root: ROOT }), undefined);
  const denied = parse(
    await tools.get("board_goal_set").execute({ headline: "x" }, { sessionID: boundMain }),
  );
  assert.match(denied.message, /Only the root/);
});

test("goal source_prompt is a verbatim prefix capped at 4000 chars with no rewriting", async () => {
  const verbatim = "  Keep\tthis  verbatim\n" + "p".repeat(GOAL_MAX_SOURCE_PROMPT_CHARS);
  const expected = verbatim.slice(0, GOAL_MAX_SOURCE_PROMPT_CHARS);
  const board = normalizeBoard(ROOT, { goal: { source_prompt: verbatim, expanded: true } });
  assert.equal(board.goal.source_prompt, expected);
  assert.equal(board.goal.source_prompt.length, GOAL_MAX_SOURCE_PROMPT_CHARS);
  assert.equal(board.goal.expanded, true);

  const { store, tools } = harness();
  const res = parse(
    await tools.get("board_goal_set").execute({ headline: "Goal", source_prompt: verbatim }, mainCtx),
  );
  assert.equal(res.goal.source_prompt, expected);
  assert.deepEqual(store.readBoard(ROOT).goal.source_prompt, expected);
});

test("board_goal_set requires a non-empty source_prompt when expanded is true", async () => {
  const { store, tools } = harness();
  const set = tools.get("board_goal_set");
  for (const source_prompt of [undefined, "", "   \n\t"]) {
    const res = parse(
      await set.execute({ headline: "Goal", expanded: true, source_prompt }, mainCtx),
    );
    assert.match(res.message, /source_prompt.*expanded|expanded.*source_prompt/i);
  }
  assert.equal(normalizeBoard(ROOT, store.readBoard(ROOT)).goal.version, 0);

  const ok = parse(await set.execute({ headline: "Goal", expanded: false }, mainCtx));
  assert.equal(ok.goal.version, 1);
  assert.equal(ok.goal.expanded, false);
  assert.equal(ok.goal.source_prompt, "");
});

test("normalizeGoalExpansion trims, caps at 200 chars, dedupes and caps at 12 per field", () => {
  const long = "  " + "x".repeat(GOAL_MAX_EXPANSION_CHARS + 50) + "  ";
  const out = normalizeGoalExpansion({
    architecture: ["  plan  ", "plan", long, "   ", 42, ...Array.from({ length: 20 }, (_, i) => `a${i}`)],
    non_goals: ["  no  ", "no", long, null, ...Array.from({ length: 20 }, (_, i) => `n${i}`)],
    open_gaps: ["  gap  ", "gap", 7, ...Array.from({ length: 20 }, (_, i) => `g${i}`)],
    extra: ["ignored"],
  });
  assert.deepEqual(Object.keys(out).sort(), ["architecture", "non_goals", "open_gaps"]);
  for (const key of ["architecture", "non_goals", "open_gaps"]) {
    const items = out[key];
    assert.equal(items.length, GOAL_MAX_EXPANSION_ITEMS);
    assert.equal(new Set(items).size, items.length);
    assert.ok(items.every((s) => s.length <= GOAL_MAX_EXPANSION_CHARS && s === s.trim()));
    assert.ok(!items.includes(""));
  }
  assert.equal(out.architecture[0], "plan");
  assert.equal(out.architecture[1].length, GOAL_MAX_EXPANSION_CHARS);
  assert.equal(out.non_goals[0], "no");
  assert.equal(out.open_gaps[0], "gap");
  assert.deepEqual(normalizeGoalExpansion(undefined), DEFAULT_EXPANSION);
  assert.deepEqual(normalizeGoalExpansion(["architecture"]), DEFAULT_EXPANSION);
});

test("board_goal_set stores expansion and board_goal_amend preserves it with monotonic version", async () => {
  const { store, tools } = harness();
  const set = tools.get("board_goal_set");
  const amend = tools.get("board_goal_amend");
  const expansion = {
    architecture: [" modules ", "modules"],
    non_goals: ["no rewrite"],
    open_gaps: ["missing docs"],
  };
  const first = parse(
    await set.execute(
      {
        headline: "Expand",
        constraints: ["c1"],
        source_prompt: "  original prompt  ",
        expanded: true,
        expansion,
      },
      mainCtx,
    ),
  );
  assert.equal(first.goal.version, 1);
  assert.equal(first.goal.source_prompt, "  original prompt  ");
  assert.equal(first.goal.expanded, true);
  assert.deepEqual(first.goal.expansion, {
    architecture: ["modules"],
    non_goals: ["no rewrite"],
    open_gaps: ["missing docs"],
  });
  assert.deepEqual(store.readBoard(ROOT).goal, first.goal);

  const second = parse(
    await amend.execute({ constraint: "c2", expected_version: 1 }, mainCtx),
  );
  assert.equal(second.goal.version, 2);
  assert.deepEqual(second.goal.constraints, ["c1", "c2"]);
  assert.equal(second.goal.headline, first.goal.headline);
  assert.equal(second.goal.source_prompt, first.goal.source_prompt);
  assert.equal(second.goal.expanded, first.goal.expanded);
  assert.deepEqual(second.goal.expansion, first.goal.expansion);
  assert.deepEqual(store.readBoard(ROOT).goal, second.goal);

  const third = parse(
    await set.execute({ headline: "Next", expanded: true, source_prompt: "new", expected_version: 2 }, mainCtx),
  );
  assert.equal(third.goal.version, 3);
  assert.deepEqual(third.goal.expansion, DEFAULT_EXPANSION);
  assert.equal(third.goal.source_prompt, "new");
});

test("renderGoalBlock stays verbatim headline + constraints only despite expansion fields", () => {
  const block = renderGoalBlock({
    version: 1,
    headline: "Ship it",
    constraints: ["c1", "c2"],
    source_prompt: "secret source prompt",
    expanded: true,
    expansion: { architecture: ["arch"], non_goals: ["no"], open_gaps: ["gap"] },
  });
  assert.equal(block, "## Goal (v1)\nShip it\n- c1\n- c2\n");
  assert.ok(!block.includes("secret source prompt"));
  assert.ok(!block.includes("arch"));
});
