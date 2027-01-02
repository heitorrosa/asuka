// Board config resolution: shipped defaults in ../config.json, then
// ctx.options, then the board directory env/home fallback.

import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const TAG = "[board]";

export const DEFAULT_CONFIG = {
  max_workers: 8,
  max_attempts: 2,
  admission_mode: "auto",
  nudge_mode: "quiet",
  worktree_base: null,
  auto_remove_done: false,
  kill_stalled: false,
  worker_agent: "worker",
  cadence_every_calls: 8,
  cadence_block_calls: 16,
  review_wake: true,
  log_dir: path.join(os.homedir(), ".local", "share", "opencode", "board").replace(/\\/g, "/"),
  max_log_bytes: 1048576,
};

// Lock lease default. Kept out of DEFAULT_CONFIG because config.json (not owned
// by every lane) must stay in key parity with loadConfig({}) output.
export const LOCK_LEASE_DEFAULT_MS = 30000;

const NUMERIC = [
  "max_workers",
  "max_attempts",
  "cadence_every_calls",
  "cadence_block_calls",
  "lock_lease_ms",
  "max_log_bytes",
];

function log(...a) {
  try {
    console.log(TAG, ...a);
  } catch {
    /* fail-open */
  }
}

function readConfigFile() {
  try {
    const parsed = JSON.parse(
      fs.readFileSync(new URL("../config.json", import.meta.url), "utf8"),
    );
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      log("ignoring config.json: not a JSON object");
      return {};
    }
    return parsed;
  } catch (e) {
    if (!e || e.code !== "ENOENT") log("ignoring config.json:", String((e && e.message) || e));
    return {};
  }
}

export function loadConfig(ctx) {
  const options = ctx && ctx.options && typeof ctx.options === "object" ? ctx.options : {};
  const fileConfig = readConfigFile();
  const optionConfig = { ...options };

  const merged = { ...DEFAULT_CONFIG, ...fileConfig, ...optionConfig };

  for (const key of NUMERIC) {
    if (!(key in merged)) continue; // optional knob, default lives with its consumer
    const n = Number(merged[key]);
    if (!Number.isFinite(n) || n < 0) {
      const fallback = DEFAULT_CONFIG[key] ?? LOCK_LEASE_DEFAULT_MS;
      log("invalid numeric config", key + "=" + String(merged[key]) + ", using", fallback);
      merged[key] = fallback;
    } else {
      merged[key] = n;
    }
  }

  const boardDir =
    options.board_dir ||
    process.env.OPENCODE_BOARD_DIR ||
    path.join(os.homedir(), ".local", "share", "opencode", "board");
  return { ...merged, board_dir: boardDir };
}
