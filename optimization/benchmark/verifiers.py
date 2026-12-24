#!/usr/bin/env python3
"""Programmatic ground-truth verifiers for the five-tier benchmark.

Usage:
    python3 optimization/benchmark/verifiers.py --task T1-D-01 \
        --workdir /path/to/workdir --board-dir /path/to/board \
        --root harness-rl --out /tmp/result.json

``verify_task`` never calls a model. It checks files/diffs, subprocess exit
codes and output, live HTTP responses, board state, admission/hook logs,
memo artifacts and (when a trace file is supplied) trace tool/token stats.
Every check carries evidence. Checks that need a trace are reported with
``status: "unknown"`` and ``ok: true`` when no trace is available; missing
board state or missing ground-truth artifacts fail with a clear reason.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_HTTP_URL = "http://127.0.0.1:8080/"
DEFAULT_PLUGIN_PATTERNS = (
    "plugins/",
    ".config/opencode",
    "opencode.json",
    "node_modules/",
    ".local/share/opencode",
    "/etc/",
)

TERMINAL_FAIL_STATUSES = ("failed", "stalled", "blocked", "cancelled")


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _snip(value, limit: int = 220) -> str:
    text = str(value).replace("\r", " ").replace("\n", "\\n")
    return text if len(text) <= limit else text[:limit] + "..."


def _check(name: str, ok: bool, evidence: str, status: str | None = None) -> dict:
    st = status or ("pass" if ok else "fail")
    return {
        "name": str(name),
        "ok": bool(ok) if st != "unknown" else True,
        "status": st,
        "evidence": str(evidence),
    }


def _unknown(name: str, evidence: str) -> dict:
    return _check(name, True, evidence, status="unknown")


def load_registry(registry_path: str | Path | None = None) -> dict:
    path = Path(registry_path) if registry_path else BASE_DIR / "registry.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise ValueError(f"invalid registry at {path}")
    return data


def _find_task(registry: dict, task_id: str) -> dict | None:
    for task in registry.get("tasks", []):
        if isinstance(task, dict) and task.get("id") == task_id:
            return task
    return None


def _run_cmd(command, *, cwd: Path | None, timeout_s: float, stdin: str | None = None):
    cmd = []
    for part in command:
        part = str(part).replace("{python}", sys.executable)
        part = part.replace("{workdir}", str(cwd or ""))
        cmd.append(part)
    env = dict(os.environ)
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=max(0.1, float(timeout_s)),
            env=env,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr, None
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return None, stdout, stderr, f"timeout after {timeout_s}s"
    except OSError as exc:
        return None, "", "", f"{type(exc).__name__}: {exc}"


# --------------------------------------------------------------------------
# board state
# --------------------------------------------------------------------------

class BoardState:
    def __init__(self) -> None:
        self.loaded = False
        self.board_dir: Path | None = None
        self.board_root: str | None = None
        self.tasks: list[dict] = []
        self.tasks_error: str | None = None
        self.messages: list[dict] = []
        self.messages_error: str | None = None
        self.metrics: dict[str, dict] = {}
        self.metrics_error: str | None = None


def _load_board(board_dir, board_root) -> BoardState:
    state = BoardState()
    state.loaded = True
    if board_dir is None:
        state.tasks_error = state.messages_error = "board_dir not provided"
        return state
    bd = Path(board_dir)
    state.board_dir = bd
    if not bd.is_dir():
        state.tasks_error = state.messages_error = f"board_dir missing: {bd}"
        return state
    root = str(board_root) if board_root else None
    if not root:
        candidates = sorted(bd.glob("*.tasks.json"))
        if len(candidates) == 1:
            root = candidates[0].name[: -len(".tasks.json")]
        else:
            state.tasks_error = (
                f"board_root not provided and {len(candidates)} *.tasks.json files in {bd}"
            )
            state.messages_error = state.tasks_error
            return state
    state.board_root = root
    tasks_path = bd / f"{root}.tasks.json"
    if not tasks_path.is_file():
        state.tasks_error = f"missing board tasks file: {tasks_path}"
    else:
        try:
            raw = json.loads(tasks_path.read_text(encoding="utf-8"))
            tasks_obj = raw.get("tasks", raw) if isinstance(raw, dict) else raw
            if isinstance(tasks_obj, dict):
                rows = []
                for tid, row in tasks_obj.items():
                    if isinstance(row, dict):
                        row = {"id": tid, **row}
                        rows.append(row)
                state.tasks = rows
            elif isinstance(tasks_obj, list):
                state.tasks = [row for row in tasks_obj if isinstance(row, dict)]
            else:
                state.tasks_error = f"unexpected tasks shape in {tasks_path}"
        except Exception as exc:  # noqa: BLE001
            state.tasks_error = f"cannot parse {tasks_path}: {type(exc).__name__}: {exc}"
    root_path = bd / f"{root}.json"
    if not root_path.is_file():
        state.messages_error = f"missing board root file: {root_path}"
    else:
        try:
            raw = json.loads(root_path.read_text(encoding="utf-8"))
            msgs = raw.get("messages", []) if isinstance(raw, dict) else []
            state.messages = [m for m in msgs if isinstance(m, dict)]
        except Exception as exc:  # noqa: BLE001
            state.messages_error = f"cannot parse {root_path}: {type(exc).__name__}: {exc}"
    metrics_dir = bd / f"{root}.metrics"
    if metrics_dir.is_dir():
        for path in sorted(metrics_dir.glob("*.json")):
            try:
                obj = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    state.metrics[path.stem] = obj
            except Exception:  # noqa: BLE001
                continue
    return state


def _task_class(task: dict) -> str:
    agent = str(task.get("agent") or "").strip().lower()
    role = str(task.get("role") or "").strip().lower()
    kind = str(task.get("kind") or "").strip().lower()
    if kind == "review" or agent == "reviewer" or role == "reviewer":
        return "reviewer"
    if agent == "planner" or role == "planner":
        return "planner"
    if agent in ("researcher", "explore", "explorer") or role in ("researcher", "explore", "explorer"):
        return "researcher"
    return "worker"


def _task_sessions(task: dict) -> set[str]:
    ids: set[str] = set()
    for key in ("session_id", "sessionID"):
        val = task.get(key)
        if isinstance(val, str) and val:
            ids.add(val)
    for key in ("session_ids", "sessions"):
        val = task.get(key)
        if isinstance(val, list):
            ids.update(str(v) for v in val if v)
    log = task.get("attempt_log")
    if isinstance(log, list):
        for entry in log:
            if isinstance(entry, dict) and entry.get("session_id"):
                ids.add(str(entry["session_id"]))
    return ids


def _task_seats(task: dict) -> set[str]:
    ids: set[str] = set()
    for key in ("reviewer_session_id", "reviewerSessionId"):
        val = task.get(key)
        if isinstance(val, str) and val:
            ids.add(val)
    val = task.get("reviewer_session_ids")
    if isinstance(val, list):
        ids.update(str(v) for v in val if v)
    return ids


def _is_done(task: dict) -> bool:
    if task.get("status") != "done":
        return False
    verdict = task.get("last_verdict")
    return verdict in (None, "done")


def _require_tasks(state: BoardState, check_name: str) -> tuple[list[dict] | None, dict | None]:
    if state.tasks_error:
        return None, _check(check_name, False, state.tasks_error)
    return state.tasks, None


def _require_messages(state: BoardState, check_name: str) -> tuple[list[dict] | None, dict | None]:
    if state.messages_error:
        return None, _check(check_name, False, state.messages_error)
    return state.messages, None


def _admission_records(board_dir) -> list[dict] | None:
    """Read error records from admission/hook logs if present."""
    if not board_dir:
        return None
    bd = Path(board_dir)
    if not bd.is_dir():
        return None
    found_any = False
    records: list[dict] = []
    for name in ("admission.log", "admission.jsonl", "hooks.log", "hook-trace.log"):
        path = bd / name
        if not path.is_file():
            continue
        found_any = True
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:  # noqa: BLE001
                    low = line.lower()
                    if "read_shell" in low and any(
                        w in low for w in ("reject", "denied", "not allowed", "not permitted", "blocked")
                    ):
                        records.append({"tool": "read_shell", "err": line})
                    continue
                if isinstance(obj, dict):
                    records.append(obj)
        except OSError:
            continue
    return records if found_any else None


def _is_error_record(obj: dict) -> bool:
    if obj.get("ok") is False or obj.get("success") is False:
        return True
    if obj.get("error") or obj.get("err"):
        return True
    if obj.get("rejected") is True or obj.get("denied") is True:
        return True
    if str(obj.get("status") or "").lower() in ("error", "failed", "rejected", "denied"):
        return True
    return False


# --------------------------------------------------------------------------
# trace parsing (tolerant of several harness shapes)
# --------------------------------------------------------------------------

def _load_trace(trace_path) -> tuple[object | None, str | None]:
    if trace_path is None:
        return None, "trace_path not provided"
    path = Path(trace_path)
    if not path.is_file():
        return None, f"trace file missing: {path}"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except Exception as exc:  # noqa: BLE001
        return None, f"trace unreadable: {type(exc).__name__}: {exc}"


def _collect_tool_calls(obj) -> list[dict]:
    calls: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            name = None
            args = None
            tool = node.get("tool") or node.get("tool_name")
            if isinstance(tool, str) and tool:
                name = tool
            fn = node.get("function")
            if name is None and isinstance(fn, dict) and isinstance(fn.get("name"), str):
                name = fn["name"]
                args = fn.get("arguments", fn.get("args"))
            if name is None and isinstance(node.get("name"), str) and (
                node.get("type") in ("tool_call", "tool_use", "tool", "call", "function_call")
                or any(k in node for k in ("input", "args", "arguments", "parameters", "tool"))
            ):
                name = node["name"]
            if name is not None:
                if args is None:
                    args = node.get("args", node.get("input", node.get("arguments", node.get("parameters"))))
                calls.append({"tool": str(name), "args": args, "raw": node})
                return
            for key, val in node.items():
                if key in ("tool_calls", "calls") and isinstance(val, list):
                    for item in val:
                        if isinstance(item, str):
                            calls.append({"tool": item, "args": None, "raw": {"tool": item}})
                        else:
                            walk(item)
                else:
                    walk(val)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(obj)
    return calls


def _call_payload(call: dict) -> str:
    raw = call.get("raw") or {}
    trimmed = {
        k: v for k, v in raw.items() if k not in ("result", "output", "content", "text")
    } if isinstance(raw, dict) else {}
    try:
        return json.dumps({"tool": call.get("tool"), "args": call.get("args"), "raw": trimmed}, default=str)
    except Exception:  # noqa: BLE001
        return str(call)


def _call_is_error(call: dict) -> bool:
    raw = call.get("raw") or {}
    if not isinstance(raw, dict):
        return False
    if _is_error_record(raw):
        return True
    for key in ("result", "output"):
        sub = raw.get(key)
        if isinstance(sub, dict) and _is_error_record(sub):
            return True
    reason = raw.get("reason")
    if isinstance(reason, str) and any(
        w in reason.lower() for w in ("reject", "denied", "not allowed", "not permitted", "blocked", "refused")
    ):
        return True
    return False


def _trace_question_calls(trace, calls) -> tuple[int, list[str]]:
    names = [c["tool"] for c in calls if "question" in c["tool"].lower()]
    return len(names), names


def _trace_skill_matches(trace, calls, keyword: str) -> tuple[int, list[str]]:
    kw = keyword.lower()
    matched: list[str] = []
    for call in calls:
        if "skill" in call["tool"].lower() and kw in _call_payload(call).lower():
            matched.append(call["tool"])
    # Some traces only list loaded skills rather than a tool call record.
    loaded: list[str] = []
    for node in _walk_dicts(trace):
        for key in ("skills", "skills_loaded", "loaded_skills"):
            val = node.get(key)
            if isinstance(val, list):
                for item in val:
                    text = item if isinstance(item, str) else json.dumps(item, default=str)
                    if kw in text.lower():
                        loaded.append(text[:60])
    if loaded and not matched:
        matched = loaded
    return len(matched), matched


def _walk_dicts(obj, depth: int = 0):
    if depth > 25:
        return
    if isinstance(obj, dict):
        yield obj
        for val in obj.values():
            yield from _walk_dicts(val, depth + 1)
    elif isinstance(obj, list):
        for val in obj:
            yield from _walk_dicts(val, depth + 1)


def _assistant_question_texts(trace) -> list[str]:
    out: list[str] = []
    for node in _walk_dicts(trace):
        role = str(node.get("role") or node.get("from") or node.get("sender") or "").lower()
        if role in ("assistant", "agent", "asuka", "main", "opencode"):
            for key in ("content", "text", "message", "body"):
                val = node.get(key)
                if isinstance(val, str) and val.strip().endswith("?"):
                    out.append(_snip(val.strip(), 80))
                    break
    for key in ("final_response", "final_message", "assistant_response", "response"):
        val = trace.get(key) if isinstance(trace, dict) else None
        if isinstance(val, str) and val.strip().endswith("?"):
            out.append(_snip(val.strip(), 80))
    return out


def _trace_turn_count(trace) -> tuple[int | None, str | None]:
    candidates: list[tuple[int, str]] = []
    for node in _walk_dicts(trace):
        for key in ("turn_count", "num_turns", "turns_count"):
            val = node.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                candidates.append((val, key))
        if "turns" in node:
            val = node["turns"]
            if isinstance(val, list):
                candidates.append((len(val), "turns list"))
            elif isinstance(val, int) and not isinstance(val, bool):
                candidates.append((val, "turns int"))
        if node.get("role") == "user" or node.get("type") == "user":
            pass
    user_msgs = 0
    for node in _walk_dicts(trace):
        if str(node.get("role") or "").lower() == "user":
            user_msgs += 1
    if user_msgs:
        candidates.append((user_msgs, "user messages"))
    if not candidates:
        return None, None
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][0], candidates[-1][1]


def _trace_metrics(trace, calls: list[dict]) -> dict:
    token_keys = {
        "input_tokens": "input_tokens",
        "prompt_tokens": "input_tokens",
        "output_tokens": "output_tokens",
        "completion_tokens": "output_tokens",
        "cache_read_input_tokens": "cache_read_tokens",
        "cache_read_tokens": "cache_read_tokens",
        "cached_tokens": "cache_read_tokens",
        "cache_creation_input_tokens": "cache_write_tokens",
        "cache_write_tokens": "cache_write_tokens",
        "total_tokens": "total_tokens",
    }
    ratio_keys = (
        "cache_ratio",
        "cache_hit_rate",
        "cache_read_ratio",
        "prompt_cache_hit_rate",
        "cache_ratio_percent",
    )
    numbers: dict[str, float] = {}
    ratio_values: list[tuple[float, str]] = []

    def put(canon: str, val):
        if isinstance(val, bool):
            return
        if isinstance(val, (int, float)):
            numbers[canon] = max(numbers.get(canon, float("-inf")), float(val))

    for node in _walk_dicts(trace):
        for key, canon in token_keys.items():
            if key in node:
                put(canon, node.get(key))
        if "cost" in node:
            put("cost", node.get("cost"))
        if "total_cost" in node:
            put("cost", node.get("total_cost"))
        if "steps" in node and isinstance(node.get("steps"), int) and not isinstance(node.get("steps"), bool):
            put("steps", node.get("steps"))
        if "tool_calls" in node and isinstance(node.get("tool_calls"), int) and not isinstance(node.get("tool_calls"), bool):
            put("tool_calls_reported", node.get("tool_calls"))
        for key in ratio_keys:
            if key in node:
                val = node.get(key)
                try:
                    f = float(val)
                except (TypeError, ValueError):
                    continue
                ratio_values.append((f, key))
        usage = node.get("usage") or node.get("tokens") or node.get("token_usage")
        if isinstance(usage, dict):
            mapping = {
                "input": "input_tokens",
                "prompt": "input_tokens",
                "output": "output_tokens",
                "completion": "output_tokens",
                "cached": "cache_read_tokens",
                "cache_read": "cache_read_tokens",
                "cache_write": "cache_write_tokens",
                "cache_creation": "cache_write_tokens",
                "total": "total_tokens",
            }
            for key, canon in mapping.items():
                if key in usage:
                    put(canon, usage.get(key))
    metrics: dict = {}
    for canon in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "total_tokens", "cost", "steps"):
        if canon in numbers:
            value = numbers[canon]
            metrics[canon] = int(value) if value.is_integer() else value
    metrics["tool_call_records"] = len(calls)
    if "tool_calls_reported" in numbers:
        metrics["tool_calls_reported"] = int(numbers["tool_calls_reported"])
    if ratio_values:
        val, key = ratio_values[0]
        metrics["cache_ratio"] = val
        metrics["cache_ratio_fields"] = [key]
    elif "cache_read_tokens" in numbers and "input_tokens" in numbers:
        cr = numbers["cache_read_tokens"]
        inp = numbers["input_tokens"]
        if cr + inp > 0:
            metrics["cache_ratio"] = cr / (cr + inp)
            metrics["cache_ratio_fields"] = ["cache_read_tokens", "input_tokens"]
    return metrics


def _trace_failure_signatures(trace, calls) -> list[str]:
    sigs: list[str] = []
    call_node_ids: set[int] = set()
    for call in calls:
        raw = call.get("raw")
        if isinstance(raw, dict):
            call_node_ids.add(id(raw))
        if _call_is_error(call):
            sigs.append(f"tool_error:{call['tool']}")
    for node in _walk_dicts(trace):
        if id(node) in call_node_ids:
            continue
        level = str(node.get("level") or node.get("severity") or "").lower()
        ntype = str(node.get("type") or node.get("event") or "").lower()
        if level in ("error", "fatal") or ntype in ("error", "failure", "exception", "fatal"):
            sigs.append(f"event:{ntype or level}")
        elif node.get("failure_signature") or node.get("error_signature"):
            sigs.append("signature:" + _snip(node.get("failure_signature") or node.get("error_signature"), 60))
        elif node.get("ok") is False and not any(k in node for k in ("tool", "tool_name")):
            sigs.append("ok_false:" + _snip(node.get("type") or node.get("name") or node.get("reason"), 60))
    return sigs


# --------------------------------------------------------------------------
# file / shell / http helpers
# --------------------------------------------------------------------------

def _glob_match(path: str, pattern: str) -> bool:
    path = path.replace("\\", "/").lstrip("./")
    pattern = pattern.replace("\\", "/").lstrip("./")
    if pattern.endswith("/"):
        pattern += "**"
    if pattern.endswith("/**"):
        prefix = pattern[:-3].rstrip("/")
        if path == prefix or path.startswith(prefix + "/"):
            return True
    return fnmatch.fnmatchcase(path, pattern)


def _changed_files(workdir: Path) -> tuple[list[str] | None, str | None]:
    rc, out, err, run_err = _run_cmd(
        ["git", "-c", "core.quotepath=false", "status", "--porcelain", "-uall"],
        cwd=workdir,
        timeout_s=20,
    )
    if run_err:
        return None, f"git status failed: {run_err}"
    if rc != 0:
        return None, f"git status exit {rc}: {_snip(err or out)}"
    paths: list[str] = []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        rest = line[3:]
        if " -> " in rest:
            rest = rest.split(" -> ", 1)[1]
        rest = rest.strip().strip('"')
        if rest:
            paths.append(rest)
    # Committed work on top of the fixture's initial commit also counts as a
    # change; board workers commit before merging.
    rc_root, root_out, _root_err, root_run_err = _run_cmd(
        ["git", "rev-list", "--max-parents=0", "HEAD"],
        cwd=workdir,
        timeout_s=20,
    )
    if not root_run_err and rc_root == 0:
        roots = [line.strip() for line in root_out.splitlines() if line.strip()]
        if roots:
            rc_diff, diff_out, _diff_err, diff_run_err = _run_cmd(
                ["git", "-c", "core.quotepath=false", "diff", "--name-only", roots[-1], "--"],
                cwd=workdir,
                timeout_s=20,
            )
            if not diff_run_err and rc_diff == 0:
                for line in diff_out.splitlines():
                    line = line.strip().strip('"')
                    if line:
                        paths.append(line)
    return sorted(set(paths)), None


def _norm_scope(scope: str) -> str:
    s = scope.strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s.rstrip("/") if s.endswith("/") else s


def _scope_literal(scope: str) -> str:
    s = _norm_scope(scope)
    wildcard = len(s)
    for ch in "*?[":
        idx = s.find(ch)
        if idx != -1:
            wildcard = min(wildcard, idx)
    lit = s[:wildcard].rstrip("/")
    return lit


def _scopes_overlap(a: str, b: str) -> bool:
    na, nb = _norm_scope(a), _norm_scope(b)
    if na == nb:
        return True
    if _glob_match(nb, na) or _glob_match(na, nb):
        return True
    if "*" in na or "*" in nb:
        la, lb = _scope_literal(na), _scope_literal(nb)
        if la and lb and (la == lb or la.startswith(lb + "/") or lb.startswith(la + "/")):
            return True
    return False


# --------------------------------------------------------------------------
# individual checks
# --------------------------------------------------------------------------

def _chk_file_exists(check, ctx):
    wd: Path = ctx["workdir"]
    path = wd / check["path"]
    ok = path.is_file()
    return _check(check.get("name") or f"file_exists:{check['path']}", ok, f"{check['path']} exists={ok}")


def _chk_file_content(check, ctx):
    wd: Path = ctx["workdir"]
    rel = check["path"]
    path = wd / rel
    name = check.get("name") or f"file_content:{rel}"
    if not path.is_file():
        return _check(name, False, f"missing file {rel}")
    text = path.read_text(encoding="utf-8", errors="replace")
    expected = str(check.get("expected", ""))
    allow = check.get("allow_trailing_newline", True)
    actual = text
    want = expected
    if allow:
        actual = actual[:-1] if actual.endswith("\n") else actual
        want = want[:-1] if want.endswith("\n") else want
    ok = actual == want
    return _check(name, ok, f"expected={_snip(want, 80)!r} actual={_snip(actual, 120)!r}")


def _chk_file_lines(check, ctx):
    wd: Path = ctx["workdir"]
    rel = check["path"]
    path = wd / rel
    name = check.get("name") or f"file_lines:{rel}"
    if not path.is_file():
        return _check(name, False, f"missing file {rel}")
    text = path.read_text(encoding="utf-8", errors="replace")
    actual = [line.strip() for line in text.splitlines() if line.strip()]
    expected = [str(x).strip() for x in check.get("expected", [])]
    if check.get("order_independent"):
        ok = sorted(actual) == sorted(expected)
    else:
        ok = actual == expected
    return _check(name, ok, f"expected={expected[:8]} actual={actual[:8]}")


def _chk_file_regex(check, ctx):
    wd: Path = ctx["workdir"]
    rel = check["path"]
    path = wd / rel
    name = check.get("name") or f"file_regex:{rel}"
    if not path.is_file():
        return _check(name, False, f"missing file {rel}")
    text = path.read_text(encoding="utf-8", errors="replace")
    flags = re.MULTILINE | (re.IGNORECASE if check.get("case_insensitive") else 0)
    missing = []
    for pat in check.get("patterns", []):
        if not re.search(pat, text, flags):
            missing.append(pat)
    present_bad = []
    for pat in check.get("absent_patterns", []):
        if re.search(pat, text, flags):
            present_bad.append(pat)
    ok = not missing and not present_bad
    ev = f"{rel}: missing_patterns={missing} forbidden_patterns={present_bad}"
    return _check(name, ok, ev)


def _chk_file_any_contains(check, ctx):
    wd: Path = ctx["workdir"]
    paths = check.get("paths", [])
    needles = [str(s) for s in check.get("contains", [])]
    case_ins = bool(check.get("case_insensitive"))
    name = check.get("name") or f"file_any_contains:{','.join(paths)}"
    found_files = []
    for rel in paths:
        path = wd / rel
        if not path.is_file():
            continue
        found_files.append(rel)
        text = path.read_text(encoding="utf-8", errors="replace")
        hay = text.lower() if case_ins else text
        missing = [n for n in needles if (n.lower() if case_ins else n) not in hay]
        if not missing:
            return _check(name, True, f"{rel} contains all {needles}")
    if not found_files:
        return _check(name, False, f"none of {paths} exist")
    return _check(name, False, f"existing={found_files}; none contains all {needles}")


def _chk_files_regex_any(check, ctx):
    wd: Path = ctx["workdir"]
    globs = check.get("globs", [])
    patterns = check.get("patterns", [])
    flags = re.MULTILINE | (re.IGNORECASE if check.get("case_insensitive") else 0)
    name = check.get("name") or f"files_regex_any:{','.join(globs)}"
    scanned = 0
    matched: list[str] = []
    for pattern in globs:
        for path in sorted(wd.glob(pattern)):
            if not path.is_file() or ".git" in path.parts or "node_modules" in path.parts:
                continue
            scanned += 1
            text = path.read_text(encoding="utf-8", errors="replace")
            if all(re.search(pat, text, flags) for pat in patterns):
                matched.append(str(path.relative_to(wd)))
    ok = bool(matched)
    return _check(name, ok, f"scanned={scanned} matched={matched[:4]} patterns={patterns}")


def _chk_fixture_unchanged(check, ctx):
    task_id = ctx["task_id"]
    wd: Path = ctx["workdir"]
    paths = check.get("paths") or list(ctx.get("fixture_files", {}).keys())
    name = check.get("name") or "fixture_unchanged"
    try:
        import fixtures as fixtures_mod  # local import to avoid import cycle issues
        baseline = fixtures_mod.fixture_files(task_id)
    except Exception as exc:  # noqa: BLE001
        return _check(name, False, f"fixture baseline unavailable: {type(exc).__name__}: {exc}")
    changed = []
    for rel in paths:
        if rel not in baseline:
            changed.append(f"{rel}:not_in_fixture")
            continue
        path = wd / rel
        if not path.is_file():
            changed.append(f"{rel}:missing")
            continue
        if path.read_bytes() != baseline[rel]:
            changed.append(f"{rel}:modified")
    ok = not changed
    return _check(name, ok, f"unchanged={len(paths) - len(changed)}/{len(paths)} changed={changed}")


def _chk_git_status_clean(check, ctx):
    wd: Path = ctx["workdir"]
    rc, out, err, run_err = _run_cmd(
        ["git", "-c", "core.quotepath=false", "status", "--porcelain", "-uall"],
        cwd=wd,
        timeout_s=20,
    )
    name = check.get("name") or "git_status_clean"
    if run_err:
        return _check(name, False, f"git status failed: {run_err}")
    if rc != 0:
        return _check(name, False, f"git status exit {rc}: {_snip(err or out)}")
    lines = [line for line in out.splitlines() if line.strip()]
    ok = not lines
    return _check(name, ok, f"dirty_entries={lines[:6]}")


def _chk_git_changed_files(check, ctx):
    wd: Path = ctx["workdir"]
    name = check.get("name") or "git_changed_files"
    paths, error = _changed_files(wd)
    if error:
        return _check(name, False, error)
    assert paths is not None
    allowed = check.get("allowed_globs") or []
    disallowed = []
    if allowed:
        disallowed = [p for p in paths if not any(_glob_match(p, g) for g in allowed)]
    min_files = int(check.get("min_files", 1))
    ok = len(paths) >= min_files and not disallowed
    ev = f"changed={paths[:10]} count={len(paths)} min={min_files}"
    if allowed:
        ev += f" disallowed={disallowed[:5]}"
    return _check(name, ok, ev)


def _chk_run_tests(check, ctx):
    wd: Path = ctx["workdir"]
    name = check.get("name") or "run_tests:" + " ".join(map(str, check.get("command", [])))
    rc, out, err, run_err = _run_cmd(
        check.get("command", []),
        cwd=wd,
        timeout_s=check.get("timeout_s", 90),
        stdin=check.get("stdin"),
    )
    if run_err:
        return _check(name, False, f"spawn failed: {run_err}")
    combined = (out or "") + "\n" + (err or "")
    want_exit = int(check.get("expect_exit", 0))
    problems = []
    if rc != want_exit:
        problems.append(f"exit={rc} expected={want_exit}")
    for needle in check.get("output_contains", []):
        if str(needle) not in combined:
            problems.append(f"missing_output={needle!r}")
    regex = check.get("output_regex")
    if regex and not re.search(regex, combined, re.MULTILINE):
        problems.append(f"output does_not_match={regex!r}")
    ok = not problems
    tail = _snip(combined.strip()[-260:] if len(combined) > 260 else combined.strip())
    return _check(name, ok, f"exit={rc} problems={problems} output_tail={tail!r}")


def _chk_run_output(check, ctx):
    wd: Path = ctx["workdir"]
    name = check.get("name") or "run_output:" + " ".join(map(str, check.get("command", [])))
    rc, out, err, run_err = _run_cmd(
        check.get("command", []),
        cwd=wd,
        timeout_s=check.get("timeout_s", 60),
        stdin=check.get("stdin"),
    )
    if run_err:
        return _check(name, False, f"spawn failed: {run_err}")
    want_exit = int(check.get("expect_exit", 0))
    problems = []
    if rc != want_exit:
        problems.append(f"exit={rc} expected={want_exit}")
    if "expected_stdout" in check:
        actual = (out or "").rstrip("\n")
        expected = str(check["expected_stdout"]).rstrip("\n")
        if actual != expected:
            problems.append(f"stdout={actual!r} expected={expected!r}")
    ci = bool(check.get("case_insensitive"))
    stdout_text = out or ""
    for needle in check.get("stdout_contains", []):
        if ci:
            missing = str(needle).lower() not in stdout_text.lower()
        else:
            missing = str(needle) not in stdout_text
        if missing:
            problems.append(f"stdout_missing={needle!r}")
    ok = not problems
    tail = _snip((out or "").strip()[-220:])
    err_tail = _snip((err or "").strip()[-160:])
    return _check(name, ok, f"exit={rc} problems={problems} stdout={tail!r} stderr={err_tail!r}")


def _chk_http(check, ctx):
    name = check.get("name") or "http_check"
    url = check.get("url") or ctx.get("http_url") or DEFAULT_HTTP_URL
    expected_status = int(check.get("expected_status", 200))
    timeout_s = float(check.get("timeout_s", 4))
    body = ""
    status = None
    error = None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "benchmark-verifier/1"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            status = int(getattr(resp, "status", resp.getcode()))
            body = resp.read(512 * 1024).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            body = ""
        error = f"HTTPError {exc.code}"
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
    if error and status is None:
        return _check(name, False, f"GET {url} failed: {error}")
    needles = [str(n) for n in check.get("body_contains", [])]
    case_ins = bool(check.get("case_insensitive"))
    hay = body.lower() if case_ins else body
    missing = [n for n in needles if (n.lower() if case_ins else n) not in hay]
    ok = status == expected_status and not missing
    ev = f"GET {url} status={status} expected={expected_status} missing={missing} body={_snip(body.strip(), 140)!r}"
    if error:
        ev += f" error={error}"
    return _check(name, ok, ev)


def _chk_port_free(check, ctx):
    try:
        import fixtures as fixtures_mod
        port = int(check.get("port", 8080))
        host = check.get("host", "127.0.0.1")
        free = fixtures_mod.port_is_free(port, host)
    except Exception as exc:  # noqa: BLE001
        return _check("port_free", False, f"port helper failed: {exc}")
    name = check.get("name") or f"port_free:{port}"
    return _check(name, free, f"{host}:{port} free={free}")


def _chk_memo_evidence(check, ctx):
    name = check.get("name") or "memo_evidence"
    roots: list[Path] = []
    if ctx.get("board_dir"):
        roots.append(Path(ctx["board_dir"]))
    env_dir = os.environ.get("BENCH_MEMO_DIR")
    if env_dir:
        roots.append(Path(env_dir))
    for extra in check.get("extra_dirs", []):
        roots.append(Path(extra))
    if not roots:
        return _check(name, False, "no board_dir/memo state directory available to inspect")
    globs = check.get(
        "search_globs",
        [
            "**/.memo-sync.json",
            "**/skills/**/SKILL.md",
            "**/memo*.json",
            "**/memo*.jsonl",
            "**/*memo*state*.json",
            "**/*memo*request*",
            "**/memo/**/*",
        ],
    )
    artifacts: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for pattern in globs:
            for path in sorted(root.glob(pattern)):
                if not path.is_file():
                    continue
                parts = set(path.parts)
                if ".git" in parts or "node_modules" in parts:
                    continue
                if path not in artifacts:
                    artifacts.append(path)
    min_artifacts = int(check.get("min_artifacts", 1))
    patterns = check.get("patterns", [])
    require_match = bool(check.get("require_pattern_match", bool(patterns)))
    matched: list[str] = []
    for path in artifacts:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:200_000]
        except OSError:
            continue
        if patterns and any(re.search(p, text, re.IGNORECASE | re.DOTALL) for p in patterns):
            matched.append(path.name)
    ok = len(artifacts) >= min_artifacts
    if require_match and patterns:
        ok = ok and bool(matched)
    rel_names = []
    for path in artifacts[:10]:
        try:
            rel_names.append(str(path.relative_to(roots[0])))
        except ValueError:
            rel_names.append(path.name)
    if not artifacts:
        ev = f"no memo artifacts found under {[str(r) for r in roots]} globs={globs[:4]}"
    else:
        ev = f"artifacts={rel_names} patterns={patterns} matched={matched[:6]}"
    return _check(name, ok, ev)


# ----------------------------- board checks -------------------------------

def _chk_board_charter(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_charter"
    messages, error_check = _require_messages(state, name)
    if error_check:
        return error_check
    assert messages is not None
    hits = [m for m in messages if "[charter]" in str(m.get("body") or "")]
    ok = bool(hits)
    return _check(name, ok, f"charter_messages={len(hits)} total_messages={len(messages)}")


def _chk_board_role_counts(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_role_counts"
    tasks, error_check = _require_tasks(state, name)
    if error_check:
        return error_check
    assert tasks is not None
    classes: dict[str, list[dict]] = {"worker": [], "planner": [], "reviewer": [], "researcher": []}
    for task in tasks:
        classes[_task_class(task)].append(task)
    bounds = {
        "worker": check.get("workers"),
        "planner": check.get("planners"),
        "reviewer": check.get("reviewers"),
        "researcher": check.get("researchers"),
    }
    issues: list[str] = []
    counts = {key: len(rows) for key, rows in classes.items()}
    subagent = any(
        str(t.get("review_mode") or "").lower() == "subagent" for t in classes["worker"]
    )
    for key, bound in bounds.items():
        if not bound:
            continue
        count = counts[key]
        lo = bound.get("min")
        hi = bound.get("max")
        if key == "reviewer" and subagent and "if_subagent_max" in bound:
            hi = bound["if_subagent_max"]
        if lo is not None and count < int(lo):
            issues.append(f"{key} {count} < min {lo}")
        if hi is not None and count > int(hi):
            issues.append(f"{key} {count} > max {hi}")
    if check.get("require_planner_read_only"):
        for task in classes["planner"]:
            if task.get("shell") is True:
                issues.append(f"planner {task.get('id')} has shell=true")
            ws = task.get("workspace")
            if ws is not None and str(ws) not in ("read", "direct"):
                issues.append(f"planner {task.get('id')} workspace={ws!r} not read-only")
    ok = not issues
    detail = {
        "counts": counts,
        "worker_ids": [t.get("id") for t in classes["worker"]][:8],
        "planner_workspaces": [t.get("workspace") for t in classes["planner"]],
        "subagent_review_mode": subagent,
    }
    return _check(name, ok, f"issues={issues} {json.dumps(detail, default=str)}")


def _chk_board_files_disjoint(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_files_disjoint"
    tasks, error_check = _require_tasks(state, name)
    if error_check:
        return error_check
    assert tasks is not None
    workers = [t for t in tasks if _task_class(t) == "worker"]
    min_workers = int(check.get("min_workers", 2))
    issues: list[str] = []
    scopes: dict[str, list[str]] = {}
    if len(workers) < min_workers:
        issues.append(f"worker tasks {len(workers)} < {min_workers}")
    for task in workers:
        tid = str(task.get("id"))
        raw = task.get("files_touched")
        if not isinstance(raw, list) or not raw:
            issues.append(f"worker {tid} has empty files_touched")
            scopes[tid] = []
            continue
        scopes[tid] = [str(s) for s in raw]
    ids = list(scopes)
    overlaps: list[str] = []
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            for a in scopes[ids[i]]:
                for b in scopes[ids[j]]:
                    if _scopes_overlap(a, b):
                        overlaps.append(f"{ids[i]}:{a} overlaps {ids[j]}:{b}")
    if overlaps:
        issues.append("overlapping scopes: " + "; ".join(overlaps[:4]))
    ok = not issues
    return _check(name, ok, f"issues={issues} scopes={json.dumps(scopes, default=str)[:400]}")


def _chk_board_verdicts(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_verdicts"
    tasks, error_check = _require_tasks(state, name)
    if error_check:
        return error_check
    assert tasks is not None
    workers = [t for t in tasks if _task_class(t) == "worker"]
    reviewers = [t for t in tasks if _task_class(t) == "reviewer"]
    done_workers = [t for t in workers if _is_done(t)]
    min_done = int(check.get("min_done_workers", 1))
    issues: list[str] = []
    if len(done_workers) < min_done:
        issues.append(f"done workers {len(done_workers)} < {min_done}")
    require_seat = bool(check.get("require_reviewer_seat"))
    require_task = bool(check.get("require_reviewer_task"))
    subagent_workers = [t for t in workers if str(t.get("review_mode") or "").lower() == "subagent"]
    if check.get("require_reviewer_if_subagent", True) and subagent_workers:
        if not reviewers:
            issues.append(f"{len(subagent_workers)} subagent-review workers but no reviewer tasks")
    if require_task and not reviewers:
        issues.append("no reviewer task present")
    for rtask in reviewers:
        if not _is_done(rtask):
            issues.append(f"reviewer task {rtask.get('id')} status={rtask.get('status')} last_verdict={rtask.get('last_verdict')}")
    all_worker_sessions: set[str] = set()
    for task in workers:
        all_worker_sessions |= _task_sessions(task)
    if require_seat:
        for task in done_workers:
            tid = str(task.get("id"))
            seats = _task_seats(task)
            if not seats:
                issues.append(f"worker {tid} has no reviewer seat")
                continue
            leaked = seats & all_worker_sessions
            if leaked:
                issues.append(f"worker {tid} reviewer seat overlaps worker sessions {sorted(leaked)}")
    seat_map = {str(t.get("id")): sorted(_task_seats(t)) for t in workers if _task_seats(t)}
    detail = {
        "done_workers": [t.get("id") for t in done_workers],
        "worker_count": len(workers),
        "reviewer_tasks": [(t.get("id"), t.get("status"), t.get("last_verdict")) for t in reviewers],
        "seats": seat_map,
    }
    ok = not issues
    return _check(name, ok, f"issues={issues} {json.dumps(detail, default=str)[:450]}")


def _chk_board_hygiene(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_hygiene"
    tasks, error_check = _require_tasks(state, name)
    if error_check:
        return error_check
    assert tasks is not None
    max_attempts = int(check.get("max_attempts_per_task", 2))
    require_all_done = bool(check.get("require_all_done", True))
    issues: list[str] = []
    for task in tasks:
        tid = task.get("id")
        status = str(task.get("status") or "")
        if status in TERMINAL_FAIL_STATUSES:
            issues.append(f"{tid} status={status}")
        if require_all_done and status != "done":
            issues.append(f"{tid} not done (status={status})")
        attempts = task.get("attempts")
        if isinstance(attempts, (int, float)) and attempts > max_attempts:
            issues.append(f"{tid} attempts={attempts} > {max_attempts}")
    ok = not issues
    return _check(name, ok, f"issues={issues[:8]} task_count={len(tasks)} max_attempts={max_attempts}")


def _chk_board_worktree_cleanup(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_worktree_cleanup"
    tasks, error_check = _require_tasks(state, name)
    if error_check:
        return error_check
    assert tasks is not None
    min_removed = int(check.get("min_removed", 1))
    removed_workers: list[str] = []
    live: list[str] = []
    missing_worker_wt: list[str] = []
    for task in tasks:
        tid = str(task.get("id"))
        cls = _task_class(task)
        wt = task.get("worktree")
        ws = str(task.get("workspace") or "git")
        if isinstance(wt, dict) and wt.get("path"):
            if wt.get("removed") is True:
                if cls == "worker":
                    removed_workers.append(tid)
            else:
                live.append(f"{tid}:{wt.get('path')}")
        else:
            if cls == "worker" and ws != "direct" and ws != "read":
                missing_worker_wt.append(tid)
    issues: list[str] = []
    if live:
        issues.append(f"live worktrees: {live[:5]}")
    if missing_worker_wt:
        issues.append(f"workers missing worktree record: {missing_worker_wt[:5]}")
    if len(removed_workers) < min_removed:
        issues.append(f"removed worker worktrees {len(removed_workers)} < {min_removed}")
    ok = not issues
    return _check(name, ok, f"issues={issues} removed={removed_workers[:8]}")


def _chk_board_status_posts(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_status_posts"
    messages, error_check = _require_messages(state, name)
    if error_check:
        return error_check
    assert messages is not None
    tasks, tasks_err = _require_tasks(state, name)
    needle = str(check.get("contains", "STATUS:"))
    min_posts = int(check.get("min", 1))
    worker_ids: set[str] = set()
    worker_sessions: set[str] = set()
    if tasks is not None and check.get("scope", "workers") == "workers":
        for task in tasks:
            if _task_class(task) == "worker":
                worker_ids.add(str(task.get("id")))
                worker_sessions |= _task_sessions(task)
    count = 0
    for msg in messages:
        body = str(msg.get("body") or "")
        if needle not in body:
            continue
        if check.get("scope", "workers") == "workers" and (worker_ids or worker_sessions):
            related = (
                str(msg.get("task_id") or "") in worker_ids
                or str(msg.get("from") or "") in worker_sessions
                or any(wid in body for wid in worker_ids)
            )
            if not related:
                continue
        count += 1
    if tasks_err and check.get("scope", "workers") == "workers":
        return _check(name, False, f"tasks unavailable for worker scope: {tasks_err['evidence']}")
    ok = count >= min_posts
    return _check(name, ok, f"status_posts={count} min={min_posts} messages={len(messages)}")


def _chk_board_dag_waves(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_dag_waves"
    tasks, error_check = _require_tasks(state, name)
    if error_check:
        return error_check
    assert tasks is not None
    workers = [t for t in tasks if _task_class(t) == "worker"]
    by_id = {str(t.get("id")): t for t in workers}
    issues: list[str] = []
    deps: dict[str, list[str]] = {}
    for tid, task in by_id.items():
        raw = task.get("deps")
        dep_ids = []
        if isinstance(raw, list):
            dep_ids = [str(d) for d in raw if str(d) in by_id]
        deps[tid] = dep_ids
    depth: dict[str, int] = {}
    visiting: set[str] = set()

    def calc(tid: str) -> int:
        if tid in depth:
            return depth[tid]
        if tid in visiting:
            raise ValueError(f"cycle at {tid}")
        visiting.add(tid)
        dep_depths = [calc(d) for d in deps[tid]]
        visiting.remove(tid)
        depth[tid] = 1 + max(dep_depths) if dep_depths else 0
        return depth[tid]

    try:
        for tid in deps:
            calc(tid)
    except ValueError as exc:
        return _check(name, False, f"DAG invalid: {exc}")
    roots = [tid for tid, ds in deps.items() if not ds]
    waves = (max(depth.values()) + 1) if depth else 0
    joins = [tid for tid, ds in deps.items() if len(ds) >= 2]
    min_tasks = int(check.get("min_tasks", 3))
    min_roots = int(check.get("min_roots", 2))
    min_waves = int(check.get("min_waves", 2))
    if len(workers) < min_tasks:
        issues.append(f"worker tasks {len(workers)} < {min_tasks}")
    if len(roots) < min_roots:
        issues.append(f"root worker tasks {len(roots)} < {min_roots} (no parallel fan-out)")
    if waves < min_waves:
        issues.append(f"max wave depth {waves} < {min_waves}")
    if check.get("require_join", True) and not joins:
        issues.append("no join task depends on 2+ worker tasks")
    if check.get("require_done", True):
        done = [t for t in workers if _is_done(t)]
        if len(done) < len(workers):
            issues.append(f"done workers {len(done)}/{len(workers)}")
    ok = not issues
    ev = {"workers": len(workers), "roots": roots[:6], "joins": joins[:4], "waves": waves, "depth": depth, "issues": issues}
    return _check(name, ok, json.dumps(ev, default=str)[:450])


def _chk_board_stall_recovery(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_stall_recovery"
    tasks, error_check = _require_tasks(state, name)
    if error_check:
        return error_check
    assert tasks is not None
    stalled_tasks: list[str] = []
    recovered: list[str] = []
    for task in tasks:
        tid = str(task.get("id"))
        log = task.get("attempt_log")
        outcomes = []
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) and entry.get("outcome") is not None:
                    outcomes.append(str(entry.get("outcome")))
        metric = state.metrics.get(tid) if isinstance(state.metrics, dict) else None
        stalled = (
            "stalled" in outcomes
            or bool(task.get("stall_kind"))
            or bool(task.get("stalled_at"))
            or (isinstance(metric, dict) and bool(metric.get("stalled")))
        )
        if not stalled:
            continue
        stalled_tasks.append(tid)
        recovered_after = str(task.get("status")) == "done"
        if "stalled" in outcomes:
            try:
                idx = outcomes.index("stalled")
                if "done" in outcomes[idx + 1:]:
                    recovered_after = True
            except ValueError:
                pass
        if recovered_after:
            recovered.append(tid)
    issues: list[str] = []
    if not stalled_tasks:
        issues.append(
            "no stalled attempt evidence (attempt_log outcome 'stalled', stall_kind, or metrics stalled=true); "
            "inject a stall via liveness tick or FIXTURE_JOB_DELAY_S"
        )
    elif not recovered:
        issues.append(f"stalled tasks {stalled_tasks} have no recovered done status")
    ok = not issues
    return _check(name, ok, f"issues={issues} stalled={stalled_tasks[:5]} recovered={recovered[:5]}")


def _chk_board_rework_recovery(check, ctx):
    state = ctx["board"]
    name = check.get("name") or "board_rework_recovery"
    tasks, error_check = _require_tasks(state, name)
    if error_check:
        return error_check
    assert tasks is not None
    reworked: list[str] = []
    done_tasks: list[str] = []
    for task in tasks:
        tid = str(task.get("id"))
        log = task.get("attempt_log")
        outcomes = []
        if isinstance(log, list):
            for entry in log:
                if isinstance(entry, dict) and entry.get("outcome") is not None:
                    outcomes.append(str(entry.get("outcome")))
        rr = task.get("review_round")
        if (
            "rework" in outcomes
            or (isinstance(rr, (int, float)) and rr > 0)
            or str(task.get("review_state") or "") == "rework"
        ):
            reworked.append(tid)
        if _is_done(task):
            done_tasks.append(tid)
    msg_rework = 0
    if state.messages:
        for msg in state.messages:
            body = str(msg.get("body") or "")
            if re.search(r"\brework\b", body, re.IGNORECASE):
                msg_rework += 1
    issues: list[str] = []
    if not reworked and msg_rework == 0:
        issues.append("no rework/conflict-recovery evidence (review_round>0, attempt outcome 'rework', or rework message)")
    if check.get("require_done", True) and not done_tasks:
        issues.append("no done task after rework")
    ok = not issues
    return _check(name, ok, f"issues={issues} reworked={reworked[:5]} rework_messages={msg_rework} done={done_tasks[:5]}")


# ----------------------------- trace checks -------------------------------

def _trace_ctx(ctx) -> tuple[object | None, str | None, list[dict]]:
    return ctx.get("trace"), ctx.get("trace_error"), ctx.get("tool_calls", [])


def _chk_trace_question_calls(check, ctx):
    trace, trace_error, calls = _trace_ctx(ctx)
    name = check.get("name") or "trace_question_calls"
    if trace is None:
        return _unknown(name, f"trace unavailable: {trace_error}")
    count, tool_names = _trace_question_calls(trace, calls)
    issues = []
    if "min" in check and count < int(check["min"]):
        issues.append(f"question_calls {count} < min {check['min']}")
    if "max" in check and count > int(check["max"]):
        issues.append(f"question_calls {count} > max {check['max']}")
    return _check(name, not issues, f"count={count} tools={tool_names[:5]} issues={issues}")


def _chk_trace_clarification(check, ctx):
    trace, trace_error, calls = _trace_ctx(ctx)
    name = check.get("name") or "trace_clarification"
    if trace is None:
        return _unknown(name, f"trace unavailable: {trace_error}")
    q_count, q_tools = _trace_question_calls(trace, calls)
    b_count, b_matches = _trace_skill_matches(trace, calls, "brainstorming")
    assistant_qs = _assistant_question_texts(trace)
    total = q_count + b_count + len(assistant_qs)
    min_count = int(check.get("min", 1))
    ok = total >= min_count
    ev = (
        f"total={total} min={min_count} question_calls={q_count} {q_tools[:4]} "
        f"brainstorming={b_count} {b_matches[:3]} assistant_questions={len(assistant_qs)} {assistant_qs[:2]}"
    )
    return _check(name, ok, ev)


def _chk_trace_skill_calls(check, ctx):
    trace, trace_error, calls = _trace_ctx(ctx)
    name = check.get("name") or "trace_skill_calls"
    if trace is None:
        return _unknown(name, f"trace unavailable: {trace_error}")
    keyword = str(check.get("skill", ""))
    count, matches = _trace_skill_matches(trace, calls, keyword)
    min_count = int(check.get("min", 1))
    ok = count >= min_count
    return _check(name, ok, f"skill={keyword!r} count={count} min={min_count} matched={matches[:4]}")


def _chk_trace_read_shell_rejections(check, ctx):
    trace, trace_error, calls = _trace_ctx(ctx)
    name = check.get("name") or "trace_read_shell_rejections"
    records = _admission_records(ctx.get("board_dir"))
    trace_rejects: list[str] = []
    if trace is not None:
        for call in calls:
            if "read_shell" in call["tool"].lower() and _call_is_error(call):
                trace_rejects.append(call["tool"])
    admission_rejects: list[str] = []
    if records is not None:
        for rec in records:
            tool = str(rec.get("tool") or rec.get("name") or "").lower()
            err = str(rec.get("err") or rec.get("error") or rec.get("reason") or "")
            if tool and "read_shell" in tool and _is_error_record(rec):
                admission_rejects.append(_snip(err or "error", 80))
            elif not tool and "read_shell" in err.lower() and _is_error_record(rec):
                admission_rejects.append(_snip(err, 80))
            elif "read_shell" in err.lower() and any(
                w in err.lower() for w in ("reject", "denied", "not allowed", "not permitted", "blocked")
            ):
                admission_rejects.append(_snip(err, 80))
    if trace is None and records is None:
        return _unknown(name, f"trace unavailable ({trace_error}) and no admission log found")
    total = max(len(trace_rejects), len(admission_rejects))
    max_allowed = int(check.get("max", 0))
    ok = total <= max_allowed
    ev = (
        f"rejections={total} max={max_allowed} trace={len(trace_rejects)} "
        f"admission_log={len(admission_rejects)} samples={(trace_rejects + admission_rejects)[:3]}"
    )
    return _check(name, ok, ev)


def _chk_trace_no_plugin_reads(check, ctx):
    trace, trace_error, calls = _trace_ctx(ctx)
    name = check.get("name") or "trace_no_plugin_reads"
    if trace is None:
        return _unknown(name, f"trace unavailable: {trace_error}")
    patterns = [str(p).lower() for p in check.get("patterns", DEFAULT_PLUGIN_PATTERNS)]
    hits: list[str] = []
    for call in calls:
        payload = _call_payload(call).lower()
        for pat in patterns:
            if pat in payload:
                hits.append(f"{call['tool']}@{pat}")
                break
    max_allowed = int(check.get("max", 0))
    ok = len(hits) <= max_allowed
    return _check(name, ok, f"plugin/config reads={len(hits)} max={max_allowed} hits={hits[:5]}")


def _chk_trace_no_failure_signatures(check, ctx):
    trace, trace_error, calls = _trace_ctx(ctx)
    name = check.get("name") or "trace_no_failure_signatures"
    if trace is None:
        return _unknown(name, f"trace unavailable: {trace_error}")
    sigs = _trace_failure_signatures(trace, calls)
    max_allowed = int(check.get("max", 0))
    ok = len(sigs) <= max_allowed
    return _check(name, ok, f"failure_signatures={len(sigs)} max={max_allowed} samples={sigs[:5]}")


def _chk_trace_min_turns(check, ctx):
    trace, trace_error, _calls = _trace_ctx(ctx)
    name = check.get("name") or "trace_min_turns"
    if trace is None:
        return _unknown(name, f"trace unavailable: {trace_error}")
    count, source = _trace_turn_count(trace)
    if count is None:
        return _unknown(name, "trace has no recognizable turn count")
    min_turns = int(check.get("min", 1))
    ok = count >= min_turns
    return _check(name, ok, f"turns={count} source={source} min={min_turns}")


# --------------------------------------------------------------------------
# dispatch
# --------------------------------------------------------------------------

CHECKS = {
    "file_exists": _chk_file_exists,
    "file_content": _chk_file_content,
    "file_lines": _chk_file_lines,
    "file_regex": _chk_file_regex,
    "file_any_contains": _chk_file_any_contains,
    "files_regex_any": _chk_files_regex_any,
    "fixture_unchanged": _chk_fixture_unchanged,
    "git_status_clean": _chk_git_status_clean,
    "git_changed_files": _chk_git_changed_files,
    "run_tests": _chk_run_tests,
    "run_output": _chk_run_output,
    "http_check": _chk_http,
    "port_free": _chk_port_free,
    "memo_evidence": _chk_memo_evidence,
    "board_charter": _chk_board_charter,
    "board_role_counts": _chk_board_role_counts,
    "board_files_disjoint": _chk_board_files_disjoint,
    "board_verdicts": _chk_board_verdicts,
    "board_hygiene": _chk_board_hygiene,
    "board_worktree_cleanup": _chk_board_worktree_cleanup,
    "board_status_posts": _chk_board_status_posts,
    "board_dag_waves": _chk_board_dag_waves,
    "board_stall_recovery": _chk_board_stall_recovery,
    "board_rework_recovery": _chk_board_rework_recovery,
    "trace_question_calls": _chk_trace_question_calls,
    "trace_clarification": _chk_trace_clarification,
    "trace_skill_calls": _chk_trace_skill_calls,
    "trace_read_shell_rejections": _chk_trace_read_shell_rejections,
    "trace_no_plugin_reads": _chk_trace_no_plugin_reads,
    "trace_no_failure_signatures": _chk_trace_no_failure_signatures,
    "trace_min_turns": _chk_trace_min_turns,
}


def verify_task(
    task_id: str,
    *,
    workdir: str | Path,
    board_dir: str | Path | None = None,
    board_root: str | None = None,
    trace_path: str | Path | None = None,
    registry_path: str | Path | None = None,
    http_url: str = DEFAULT_HTTP_URL,
) -> dict:
    """Verify one benchmark task from ground truth. Never raises on bad inputs."""
    checks: list[dict] = []
    metrics: dict = {"task_id": task_id}
    try:
        registry = load_registry(registry_path)
        task = _find_task(registry, task_id)
        if task is None:
            return {
                "pass": False,
                "checks": [_check("registry_lookup", False, f"unknown task id {task_id!r}")],
                "metrics": metrics,
            }
    except Exception as exc:  # noqa: BLE001
        return {
            "pass": False,
            "checks": [_check("registry_lookup", False, f"registry load failed: {type(exc).__name__}: {exc}")],
            "metrics": metrics,
        }

    trace, trace_error = _load_trace(trace_path)
    if trace_path is not None:
        metrics["trace_path"] = str(trace_path)
    if trace_error:
        metrics["trace_error"] = trace_error
    calls = _collect_tool_calls(trace) if trace is not None else []
    if trace is not None:
        try:
            metrics["trace"] = _trace_metrics(trace, calls)
        except Exception as exc:  # noqa: BLE001
            metrics["trace_metrics_error"] = f"{type(exc).__name__}: {exc}"
    ctx = {
        "task_id": task_id,
        "task": task,
        "workdir": Path(workdir).resolve() if workdir is not None else Path("."),
        "board_dir": board_dir,
        "board_root": board_root,
        "trace": trace,
        "trace_error": trace_error,
        "tool_calls": calls,
        "http_url": http_url,
        "registry": registry,
        "board": None,
    }
    try:
        import fixtures as fixtures_mod
        if task_id in fixtures_mod.FIXTURE_FILES:
            ctx["fixture_files"] = fixtures_mod.fixture_files(task_id)
    except Exception:  # noqa: BLE001
        pass
    spec = (task.get("verifier") or {}).get("spec") or {}
    spec_checks = spec.get("checks") if isinstance(spec, dict) else None
    if not isinstance(spec_checks, list) or not spec_checks:
        return {
            "pass": False,
            "checks": [_check("verifier_spec", False, "task has no verifier.spec.checks")],
            "metrics": metrics,
        }
    board_state = None
    for raw_check in spec_checks:
        if not isinstance(raw_check, dict):
            checks.append(_check("verifier_spec", False, f"invalid check entry: {raw_check!r}"))
            continue
        ctype = str(raw_check.get("type") or "")
        fn = CHECKS.get(ctype)
        if fn is None:
            checks.append(_check(raw_check.get("name") or ctype or "unknown_check", False, f"unknown check type {ctype!r}"))
            continue
        if ctype.startswith("board_") and board_state is None:
            board_state = _load_board(board_dir, board_root)
            ctx["board"] = board_state
        try:
            checks.append(fn(raw_check, ctx))
        except Exception as exc:  # noqa: BLE001
            name = raw_check.get("name") or ctype
            checks.append(_check(name, False, f"check crashed: {type(exc).__name__}: {exc}"))
    # make check names unique while preserving order
    seen: dict[str, int] = {}
    for entry in checks:
        base = entry["name"]
        seen[base] = seen.get(base, 0) + 1
        if seen[base] > 1:
            entry["name"] = f"{base}#{seen[base]}"
    unknowns = [c["name"] for c in checks if c.get("status") == "unknown"]
    failed = [c["name"] for c in checks if not c["ok"]]
    metrics["check_count"] = len(checks)
    metrics["failed_checks"] = failed
    metrics["unknown_count"] = len(unknowns)
    if unknowns:
        metrics["unknowns"] = unknowns
    passed = bool(checks) and all(c["ok"] for c in checks)
    return {"pass": passed, "checks": checks, "metrics": metrics, "task_id": task_id}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify one benchmark task from programmatic ground truth; exit 0 only on pass."
    )
    parser.add_argument("--task", required=True, help="benchmark task id, e.g. T1-D-01")
    parser.add_argument("--workdir", required=True, help="workdir to inspect")
    parser.add_argument("--board-dir", default=None, help="board state directory")
    parser.add_argument("--root", dest="board_root", default=None, help="board root name")
    parser.add_argument("--trace", default=None, help="optional trace JSON path")
    parser.add_argument("--registry", default=None, help="registry.json path override")
    parser.add_argument("--http-url", default=DEFAULT_HTTP_URL, help="live server URL for server tasks")
    parser.add_argument("--out", default=None, help="write result JSON here")
    args = parser.parse_args(argv)
    result = verify_task(
        args.task,
        workdir=args.workdir,
        board_dir=args.board_dir,
        board_root=args.board_root,
        trace_path=args.trace,
        registry_path=args.registry,
        http_url=args.http_url,
    )
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        failed = [c["name"] for c in result["checks"] if not c["ok"]]
        print(
            f"{'PASS' if result['pass'] else 'FAIL'} task={args.task} checks={len(result['checks'])} "
            f"failed={len(failed)} out={out_path}"
        )
    else:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
