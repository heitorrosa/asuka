import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { registerTools } from "../src/tools.js";

function fakeStore(dir, board, bind = {}) {
  return {
    dir,
    async withLock(_root, fn) {
      return fn();
    },
    readBoard: () => board,
    writeBoard() {},
    boardPath: (name) => path.join(dir, "board", `${name}.json`),
    readJson: () => bind,
    writeJsonAtomic() {},
    isCallerAuthorized: () => true,
    readBind: () => bind,
  };
}

function depsFor(dir, board, task, wake, bind = {}) {
  const tools = new Map();
  registerTools(
    { add: (def) => tools.set(def.name, def) },
    {
      ctx: { session: { get: async () => ({}) } },
      store: fakeStore(dir, board, bind),
      tasks: { list: () => (task ? [task] : []), get: () => task, addPost: async () => {} },
      config: { root: "ses_root" },
      wake,
    },
  );
  return tools;
}

function baseBoard(participants = ["ses_sender"]) {
  return { messages: [], next_seq: 1, participants, dedupe: {} };
}

test("board_post ASK to main wakes the root session with actionable text and metadata", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-main-"));
  const board = baseBoard();
  const calls = [];
  const bind = { ses_sender: "ses_root" };
  const tools = depsFor(dir, board, null, async (to, text, meta) => {
    calls.push({ to, text, meta });
    return { ok: true, reason: "sent" };
  }, bind);
  const res = await tools.get("board_post").execute(
    { to: "main", type: "ASK", body: "    need a decision\nnow   " },
    { sessionID: "ses_sender", messageID: "m1" },
  );
  const parsed = JSON.parse(res.content);
  assert.deepEqual(parsed.wake, { ok: true, reason: "sent" });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].to, "main", "main routing resolves in index via config.root");
  assert.match(calls[0].text, /direct ASK from ses_sender/);
  assert.match(calls[0].text, /seq 1, id msg-\d+-[0-9a-f]+, root=ses_root, task=none/);
  assert.match(calls[0].text, /need a decision now/);
  const id = calls[0].meta.messageId;
  assert.match(id, /^msg-1-[0-9a-f]+$/);
  assert.deepEqual(calls[0].meta, { kind: "direct", root: "ses_root", taskId: undefined, seq: 1, messageId: id });
});

test("board_post self-post to main is refused and never wakes", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-selfwake-"));
  const board = baseBoard(["ses_sender"]);
  let called = 0;
  const tools = depsFor(dir, board, null, async () => {
    called += 1;
    return { ok: true, reason: "sent" };
  });
  const res = await tools.get("board_post").execute(
    { to: "main", type: "ASK", body: "ping" },
    { sessionID: "ses_root", messageID: "m2" },
  );
  const parsed = JSON.parse(res.content);
  assert.match(parsed.message || "", /No self-posts/);
  assert.equal(called, 0);
});

test("board_post forwards a wake-failed receipt when wake throws", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-wakefail-"));
  const board = baseBoard();
  const tools = depsFor(dir, board, null, async () => {
    throw new Error("host down");
  }, { ses_sender: "ses_root" });
  const res = await tools.get("board_post").execute(
    { to: "main", type: "ASK", body: "ping" },
    { sessionID: "ses_sender", messageID: "m3" },
  );
  const parsed = JSON.parse(res.content);
  assert.deepEqual(parsed.wake, { ok: false, reason: "wake-failed" });
  assert.equal(board.messages.length, 1, "the message is still stored");
});

test("board_post validates recipients against main/ALL/tasks/participants/bound sessions", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-recipient-"));
  const board = baseBoard(["ses_sender"]);
  const bind = { ses_sender: "ses_root", ses_bound: "ses_root", ses_other: "ses_elsewhere" };
  const tools = depsFor(dir, board, null, async () => ({ ok: true, reason: "sent" }), bind);
  const post = tools.get("board_post");

  const unknown = JSON.parse(
    (await post.execute({ to: "ses_stranger", type: "ASK", body: "x" }, { sessionID: "ses_sender", messageID: "r1" }))
      .content,
  );
  assert.match(unknown.message || "", /Unknown recipient.*participants/);

  const foreign = JSON.parse(
    (await post.execute({ to: "ses_other", type: "ASK", body: "x" }, { sessionID: "ses_sender", messageID: "r2" }))
      .content,
  );
  assert.match(foreign.message || "", /Unknown recipient/);

  const bound = JSON.parse(
    (await post.execute({ to: "ses_bound", type: "INFO", body: "hi" }, { sessionID: "ses_sender", messageID: "r3" }))
      .content,
  );
  assert.equal(bound.error, undefined, "a session bound to this root is a known recipient");
});

test("board src has no scheduling timers and wake queues target + coalesce", () => {
  const root = path.resolve(import.meta.dirname, "..");
  const srcDir = path.join(root, "src");
  const files = [];
  const walk = (d) => {
    for (const entry of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, entry.name);
      if (entry.isDirectory()) walk(p);
      else if (entry.name.endsWith(".js")) files.push(p);
    }
  };
  walk(srcDir);
  for (const f of files) {
    const rel = path.relative(srcDir, f);
    const text = fs.readFileSync(f, "utf8");
    for (const m of text.matchAll(/setInterval|setTimeout/g)) {
      assert.ok(rel === "store.js", `${rel} must not schedule timers (found ${m[0]})`);
    }
  }
  const index = fs.readFileSync(path.join(srcDir, "index.js"), "utf8");
  assert.match(index, /wakeQueues/);
  assert.match(index, /pending\.has\(body\)/);
  assert.match(index, /queue\.tail\.then/);
  assert.doesNotMatch(index, /wake_cooldown|Cooldown/i);
});
