import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
  GOAL_MAX_CONSTRAINTS,
  GOAL_MAX_CONSTRAINT_CHARS,
  normalizeBoard,
  normalizeConstraints,
} from "../src/tools/context.js";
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

test("normalizeBoard(root, value) defaults goal on existing boards", () => {
  const board = normalizeBoard(ROOT, { messages: [], next_seq: 1, participants: [], dedupe: {} });
  assert.deepEqual(board.goal, { version: 0, headline: "", constraints: [], updated_at: null });
  assert.equal(board.root, ROOT);

  // Legacy (board, root) call order stays compatible for existing callers.
  const legacy = normalizeBoard({ messages: [] }, ROOT);
  assert.deepEqual(legacy.goal, { version: 0, headline: "", constraints: [], updated_at: null });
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
