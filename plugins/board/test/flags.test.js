import test from "node:test";
import assert from "node:assert/strict";
import { flagsFor } from "../src/liveness/flags.js";

const ctx = { cfg: { loop_threshold: 5, no_progress_steps: 3 } };

test("ended done task without result_seen produces no UNREPORTED flag", () => {
  const record = { taskId: "t_done", ended: true, result_seen: false, attached: true };
  assert.deepEqual(flagsFor(ctx, record, { id: "t_done", status: "done" }), []);
  assert.deepEqual(flagsFor(ctx, { ...record, taskStatus: "done" }, null), []);
});

test("ended running task without result_seen still produces UNREPORTED", () => {
  const record = { taskId: "t_run", ended: true, result_seen: false, attached: true };
  assert.deepEqual(flagsFor(ctx, record, { id: "t_run", status: "running" }), ["UNREPORTED"]);
  assert.deepEqual(flagsFor(ctx, { ...record, taskStatus: "running" }, null), ["UNREPORTED"]);
  assert.deepEqual(flagsFor(ctx, { ...record, result_seen: true }, { id: "t_run", status: "running" }), []);
});
