"""Single-flight cycle lock, control-file state reader, and cycle runner.

Lock file is JSON with pid, host, timestamp and owner token, created with
O_CREAT|O_EXCL. Stale locks (dead local pid or age > stale_after_s) are
recovered via atomic rename so a live owner's lock is never deleted blindly.
Release requires the exact owner token. run_cycle always releases its own
lock in a finally block; a busy lock returns {outcome: "busy-noop"}.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import socket
import time
import uuid
from pathlib import Path

from . import ledger as ledger_mod

DEFAULT_LOCK_PATH = "/tmp/opencode/harness-rl/cycle.lock"
DEFAULT_STALE_AFTER_S = 3600
NEXT_ITEMS_LIMIT = 10
CYCLE_RUNS_RELPATH = os.path.join("optimization", "cycle_runs.jsonl")


class LockError(RuntimeError):
    pass


def _utc_now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        # On some platforms (e.g. Windows) a dead pid raises a generic OSError.
        return False
    return True


def _read_lock_raw(path):
    try:
        raw = Path(path).read_text(encoding="utf-8")
        stat = os.stat(path)
    except FileNotFoundError:
        return None, None, None
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            payload = {"corrupt": True, "raw": raw}
    except Exception:
        payload = {"corrupt": True, "raw": raw}
    return payload, raw, stat


def _lock_age(payload, stat, now):
    ts = payload.get("ts") if isinstance(payload, dict) else None
    base = ts if isinstance(ts, (int, float)) and not isinstance(ts, bool) else stat.st_mtime
    return max(0.0, now - float(base))


def _is_stale(payload, stat, now, stale_after_s):
    if payload is None:
        return False
    host = payload.get("host")
    same_host = host is None or host == socket.gethostname()
    if not payload.get("corrupt") and same_host and payload.get("pid") is not None:
        if not _pid_alive(payload.get("pid")):
            return True
    age = _lock_age(payload, stat, now)
    return age > float(stale_after_s)


def _try_create(lock_path, pid, owner, now):
    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": int(pid),
        "host": socket.gethostname(),
        "ts": float(now),
        "ts_iso": _utc_now(),
        "owner": owner,
    }
    data = json.dumps(payload, sort_keys=True).encode("utf-8")
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return None
    try:
        os.write(fd, data)
        try:
            os.fsync(fd)
        except OSError:
            pass
    finally:
        os.close(fd)
    return payload


def acquire_lock(lock_path, pid=None, *, stale_after_s=DEFAULT_STALE_AFTER_S, now=None, owner=None):
    """Try to acquire the single-flight lock. Returns an acquired/busy dict."""
    lock_path = os.fspath(lock_path)
    pid = os.getpid() if pid is None else int(pid)
    owner = owner or uuid.uuid4().hex
    recovered = False
    for _attempt in range(2):
        now_ts = time.time() if now is None else float(now)
        created = _try_create(lock_path, pid, owner, now_ts)
        if created is not None:
            return {
                "acquired": True,
                "owner": owner,
                "pid": pid,
                "path": lock_path,
                "ts": created["ts"],
                "recovered_stale": recovered,
            }
        payload, raw, stat = _read_lock_raw(lock_path)
        if payload is None:
            continue  # released between create and read; retry once
        now_ts = time.time() if now is None else float(now)
        if not _is_stale(payload, stat, now_ts, stale_after_s):
            return {
                "acquired": False,
                "reason": "busy",
                "path": lock_path,
                "pid": payload.get("pid"),
                "age_s": _lock_age(payload, stat, now_ts),
                "recovered_stale": recovered,
            }
        # Atomic claim of the stale file; verify it is still the file judged stale.
        stale_tmp = "%s.stale.%d.%s" % (lock_path, os.getpid(), uuid.uuid4().hex[:8])
        try:
            os.replace(lock_path, stale_tmp)
        except FileNotFoundError:
            continue
        try:
            moved_raw = Path(stale_tmp).read_text(encoding="utf-8")
        except OSError:
            moved_raw = None
        if moved_raw != raw:
            # Another process replaced the lock between read and rename.
            try:
                if not os.path.exists(lock_path):
                    os.replace(stale_tmp, lock_path)
                else:
                    os.unlink(stale_tmp)
            except OSError:
                pass
            return {
                "acquired": False,
                "reason": "busy",
                "path": lock_path,
                "pid": payload.get("pid"),
                "age_s": _lock_age(payload, stat, now_ts),
                "recovered_stale": recovered,
            }
        try:
            os.unlink(stale_tmp)
        except OSError:
            pass
        recovered = True
    payload, raw, stat = _read_lock_raw(lock_path)
    now_ts = time.time() if now is None else float(now)
    return {
        "acquired": False,
        "reason": "busy",
        "path": lock_path,
        "pid": payload.get("pid") if payload else None,
        "age_s": _lock_age(payload, stat, now_ts) if payload and stat else None,
        "recovered_stale": recovered,
    }


def release_lock(lock_path, owner_token):
    """Release only if the caller owns the lock token; return bool."""
    if not owner_token:
        return False
    lock_path = os.fspath(lock_path)
    payload, _raw, _stat = _read_lock_raw(lock_path)
    if payload is None:
        return False
    if payload.get("owner") != owner_token:
        return False
    try:
        os.unlink(lock_path)
    except FileNotFoundError:
        return False
    return True


def lock_status(lock_path, *, stale_after_s=DEFAULT_STALE_AFTER_S, now=None):
    payload, _raw, stat = _read_lock_raw(lock_path)
    if payload is None:
        return {"path": str(lock_path), "locked": False, "stale": False, "pid": None, "age_s": None}
    now_ts = time.time() if now is None else float(now)
    return {
        "path": str(lock_path),
        "locked": True,
        "stale": bool(_is_stale(payload, stat, now_ts, stale_after_s)),
        "pid": payload.get("pid"),
        "age_s": _lock_age(payload, stat, now_ts),
        "corrupt": bool(payload.get("corrupt")),
        "stale_after_s": stale_after_s,
    }


# ---------------------------------------------------------------------------
# Control state


_MISSION_RE = re.compile(r"^\s*[-*]\s*\[([ xX])\]\s+([A-Z][A-Z0-9]*-\d+)\s*(.*)$")


def _parse_mission(text):
    checked = []
    unchecked = []
    for line in text.splitlines():
        m = _MISSION_RE.match(line)
        if not m:
            continue
        mark, item_id, item_text = m.groups()
        entry = {"id": item_id, "text": item_text.strip()}
        if mark.lower() == "x":
            checked.append(entry)
        else:
            unchecked.append(entry)
    return checked, unchecked


def _parse_state(text):
    info = {"updated": None, "phase": None, "act": None, "hypotheses": []}
    for line in text.splitlines():
        stripped = line.strip()
        m = re.match(r"(?i)^(updated|phase|act)\s*:\s*(.*)$", stripped)
        if m:
            info[m.group(1).lower()] = m.group(2).strip()
            continue
        hm = re.match(r"^[-*]\s+([Hh]\d+)\b([^:]*):?\s*(.*)$", stripped)
        if hm:
            info["hypotheses"].append({
                "id": hm.group(1).upper(),
                "text": (hm.group(2).strip() + (" " + hm.group(3).strip() if hm.group(3).strip() else "")).strip(" -:"),
                "raw": stripped,
            })
    return info


def _ledger_tail(repo_dir, limit=5):
    path = Path(repo_dir) / "optimization" / "ledger.jsonl"
    if not path.exists():
        return {"path": str(path), "present": False, "tail": [], "verify": {"ok": True, "count": 0, "errors": []}}
    verify = ledger_mod.verify_ledger(path)
    tail = []
    try:
        entries = ledger_mod.read_ledger(path)
        for entry in entries[-limit:]:
            tail.append({
                "seq": entry.get("seq"),
                "ts": entry.get("ts"),
                "iteration": entry.get("iteration"),
                "verdict": entry.get("verdict"),
                "reason": entry.get("reason"),
                "hypothesis": entry.get("hypothesis"),
                "phase": entry.get("phase"),
                "act": entry.get("act"),
                "sha256": entry.get("sha256"),
            })
    except Exception as exc:  # malformed ledger must not crash cycle status
        verify = dict(verify)
        verify.setdefault("errors", [])
        verify["errors"] = list(verify["errors"]) + ["tail read failed: %s" % exc]
    return {"path": str(path), "present": True, "tail": tail, "verify": verify}


def read_control_state(repo_dir):
    """Re-read MISSION.md, STATE.md and ledger tail from disk."""
    repo = Path(repo_dir)
    mission_path = repo / "optimization" / "MISSION.md"
    state_path = repo / "optimization" / "STATE.md"
    mission_present = mission_path.exists()
    state_present = state_path.exists()
    checked, unchecked = ([], [])
    if mission_present:
        checked, unchecked = _parse_mission(mission_path.read_text(encoding="utf-8", errors="replace"))
    state_text = state_path.read_text(encoding="utf-8", errors="replace") if state_present else ""
    state_info = _parse_state(state_text)
    ledger_info = _ledger_tail(repo)
    next_items = [dict(item) for item in unchecked[:NEXT_ITEMS_LIMIT]]
    return {
        "repo_dir": str(repo),
        "mission": {
            "path": str(mission_path),
            "present": mission_present,
            "total": len(checked) + len(unchecked),
            "checked": [item["id"] for item in checked],
            "checked_count": len(checked),
            "remaining_count": len(unchecked),
            "unchecked": unchecked,
        },
        "state": {
            "path": str(state_path),
            "present": state_present,
            "updated": state_info["updated"],
            "phase": state_info["phase"],
            "act": state_info["act"],
            "hypotheses": state_info["hypotheses"],
        },
        "ledger": ledger_info,
        "next_items": next_items,
        "next_item": next_items[0] if next_items else None,
    }


def _json_safe(value, depth=0):
    if depth > 6:
        return str(value)[:1000]
    if value is None or isinstance(value, (str, int, float, bool)):
        if isinstance(value, str) and len(value) > 4000:
            return value[:4000] + "...[truncated]"
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v, depth + 1) for k, v in list(value.items())[:100]}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v, depth + 1) for v in list(value)[:100]]
    return str(value)[:1000]


def _persist_cycle_result(repo_dir, summary):
    path = Path(repo_dir) / CYCLE_RUNS_RELPATH
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(summary, sort_keys=True, ensure_ascii=False) + "\n"
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line)
    return str(path)


def run_cycle(repo_dir, *, lock_path=DEFAULT_LOCK_PATH, dry_run=False, callback=None):
    """Single-flight one cycle: lock, refresh state, select item, callback, persist."""
    repo = Path(repo_dir)
    lock = acquire_lock(lock_path)
    if not lock.get("acquired"):
        return {
            "outcome": "busy-noop",
            "lock_path": str(lock_path),
            "locked_by_pid": lock.get("pid"),
            "wrote": False,
        }
    try:
        state = read_control_state(repo)
        selected = None
        if state["mission"]["unchecked"]:
            item = state["mission"]["unchecked"][0]
            selected = {"kind": "mission", "id": item["id"], "text": item["text"]}
        elif state["state"]["hypotheses"]:
            hyp = state["state"]["hypotheses"][0]
            selected = {"kind": "hypothesis", "id": hyp["id"], "text": hyp["text"]}
        context = {
            "repo_dir": str(repo),
            "lock_path": str(lock_path),
            "selected": selected,
            "state": state,
            "dry_run": bool(dry_run),
        }
        if dry_run:
            return {
                "outcome": "dry-run",
                "selected": selected,
                "state_phase": state["state"]["phase"],
                "state_act": state["state"]["act"],
                "remaining": state["mission"]["remaining_count"],
                "wrote": False,
            }
        result = None
        if callback is not None:
            try:
                result = callback(context)
            except Exception as exc:
                summary = {
                    "ts": _utc_now(),
                    "selected": selected,
                    "outcome": "error",
                    "error": "%s: %s" % (type(exc).__name__, exc),
                    "repo_dir": str(repo),
                }
                _persist_cycle_result(repo, _json_safe(summary))
                raise
        summary = {
            "ts": _utc_now(),
            "selected": selected,
            "outcome": "ok",
            "callback_result": _json_safe(result),
            "repo_dir": str(repo),
        }
        persisted = _persist_cycle_result(repo, summary)
        return {
            "outcome": "ok",
            "selected": selected,
            "callback_result": result,
            "persisted": persisted,
            "wrote": True,
        }
    finally:
        release_lock(lock_path, lock.get("owner"))
