"""Trial telemetry capture from the isolated SQLite DB and sandbox logs.

Standard library only. The isolated DB is opened read-only (SQLite URI
mode=ro, PRAGMA query_only) and never mutated. Provider token accounting is the cumulative per-session provider usage in
session_v2 token columns (all model calls attributed to the session,
including title generation); assistant session_message.data.tokens sums are
used when columns are absent and cross-checked when present. Board flat
metrics are never trusted for tokens.

Metric definitions:
- turns: assistant messages across trial sessions (router + subagent).
- router_turns: assistant messages in root sessions (parent_id null).
- subagent_turns: assistant messages in child sessions.
- round_trips: assistant messages carrying provider token usage.
- static_overhead_tokens_estimate: minimum (input + cache_read + cache_write)
  observed across assistant steps; a lower-bound prompt/tooling overhead proxy.
- cache_hit_ratio: cached_read / (input + cached_read + cached_write).
- tool_calls[name]: {ok, error, rejected, retries}. retries counts calls that
  immediately follow a failed call to the same tool.
- failure_signatures: aggregated list of {signature, count, examples}.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import quote

SCHEMA = "harness-trace/v1"
_STALL_FLAGS = {
    "IDLE",
    "LOOP",
    "NO_PROGRESS",
    "UNREPORTED",
    "UNATTACHED",
    "AWAIT_VERDICT",
}
_BOARD_GATE_RE = re.compile(
    r"(review[ _-]?gate|status[ _-]?gate|board[ _-]?gate|"
    r"gate[ _-]?(?:blocked|refused|denied|error)|"
    r"verdict.{0,60}(?:refus|denied|unauthor|not allowed|only|invalid)|"
    r"(?:refus|denied|unauthor).{0,60}verdict|"
    r"admission.{0,60}(?:unavailable|refus|denied|fail)|"
    r"(?:refus|denied|fail).{0,60}admission|"
    r"(?:review|status)[ _-]?gate.{0,60}(?:block|require|refus|denied))",
    re.IGNORECASE,
)
_INVALID_RECIPIENT_RE = re.compile(
    r"(invalid recipient|unknown recipient|recipient not found|no such recipient|"
    r"no such task|unknown task|invalid task id|not a valid recipient|"
    r"recipient.{0,30}(?:not found|unknown|invalid)|"
    r"task.{0,30}not found|no recipient)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Read-only SQLite helpers
# ---------------------------------------------------------------------------
def _open_ro(db_path: Path) -> sqlite3.Connection:
    resolved = Path(db_path).resolve()
    uri = f"file:{quote(str(resolved), safe='/')}?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=2.0)
        con.execute("pragma query_only=ON")
        con.execute("select count(*) from sqlite_master").fetchone()
        return con
    except sqlite3.Error:
        uri_imm = f"file:{quote(str(resolved), safe='/')}?mode=ro&immutable=1"
        con = sqlite3.connect(uri_imm, uri=True, timeout=2.0)
        con.execute("pragma query_only=ON")
        return con


def _tables(con: sqlite3.Connection) -> list[str]:
    try:
        rows = con.execute(
            "select name from sqlite_master where type='table' order by name"
        ).fetchall()
    except sqlite3.Error:
        return []
    return [str(r[0]) for r in rows if not str(r[0]).startswith("sqlite_")]


def _columns(con: sqlite3.Connection, table: str) -> list[str]:
    try:
        rows = con.execute(f'pragma table_info("{table}")').fetchall()
    except sqlite3.Error:
        return []
    return [str(r[1]) for r in rows]


def _pick_table(tables: Iterable[str], candidates: tuple[str, ...]) -> Optional[str]:
    existing = set(tables)
    for candidate in candidates:
        if candidate in existing:
            return candidate
    return None


def _int(value: Any) -> int:
    try:
        if value is None or isinstance(value, bool):
            return int(value or 0)
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _json_obj(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# Rejection categorisation / failure-signature helpers
# ---------------------------------------------------------------------------
def categorize_read_shell_rejection(text: str) -> Optional[str]:
    """Classify a read_shell rejection/failure text into one category.

    Categories: disallowed_verb, operator, write, timeout, cap.
    Returns None when the text does not look like a read_shell rejection.
    """
    raw = str(text or "")
    if not raw.strip():
        return None
    low = raw.lower()
    if any(k in low for k in ("timed out", "timeout exceeded", "command timeout", "killed after timeout")):
        return "timeout"
    if re.search(r'"truncated"\s*:\s*true', low) or any(
        k in low
        for k in (
            "output truncated",
            "truncated to 32",
            "32 kib cap",
            "32 kib output",
            "output cap exceeded",
            "max output bytes",
            "exceeded 32 kib",
        )
    ):
        return "cap"
    if any(
        k in low
        for k in (
            "rejected shell metacharacter",
            "prohibited operator",
            "shell metacharacter",
            "operator not allowed",
            "pipe not allowed",
            "redirect not allowed",
            "chaining not allowed",
            "chained commands",
            "metacharacter not allowed",
            "command chaining",
        )
    ):
        return "operator"
    if any(
        k in low
        for k in (
            "write verb",
            "writes a file",
            "creates a branch",
            "write attempt",
            "write not allowed",
            "mutating verb",
            "destructive command",
            "destructive verb",
        )
    ):
        return "write"
    if any(
        k in low
        for k in (
            "verb not in allowlist",
            "subcommand not allowed",
            "not in allowlist",
            "disallowed verb",
            "option not allowed",
            "command not allowed",
            "only allowed as",
            "is allowed only as",
        )
    ):
        return "disallowed_verb"
    return None


def _input_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, sort_keys=True)
    except (TypeError, ValueError):
        return str(value or "")


def _has_segment(text: str, segment: str) -> bool:
    seg = re.escape(segment)
    return re.search(rf"(?:^|[\s'\"=:,(/\\]){seg}[/\\]", text, re.IGNORECASE) is not None


def detect_source_reads(tool_name: str, input_data: Any) -> list[str]:
    """Detect reads of plugin/agent/config/harness source paths."""
    name = str(tool_name or "").lower()
    if name not in {
        "read",
        "glob",
        "grep",
        "list",
        "read_shell",
        "shell",
        "execute",
        "bash",
    }:
        return []
    text = _input_text(input_data)
    if not text:
        return []
    found: list[str] = []
    if _has_segment(text, "plugins") or re.search(r"plugins[/\\]", text, re.IGNORECASE):
        found.append("source_read:plugins")
    if _has_segment(text, "agents") or re.search(r"(?:^|[/\\\s'\"])agents[/\\]", text, re.IGNORECASE):
        found.append("source_read:agents")
    if re.search(r"(?:^|[/\\\s'\"=])opencode\.json|acp\.jsonc|cli\.json", text, re.IGNORECASE):
        found.append("source_read:config")
    if re.search(r"optimization[/\\]harness", text, re.IGNORECASE):
        found.append("source_read:harness")
    # Keep stable order, de-dup.
    out: list[str] = []
    for item in found:
        if item not in out:
            out.append(item)
    return out


def _flatten_content(value: Any, depth: int = 0) -> str:
    if value is None or depth > 6:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        parts = []
        for key in ("text", "message", "error", "content", "output", "result", "stderr", "stdout"):
            if key in value:
                parts.append(_flatten_content(value[key], depth + 1))
        return "\n".join(p for p in parts if p)
    if isinstance(value, list):
        return "\n".join(_flatten_content(item, depth + 1) for item in value if item is not None)
    return str(value)


def _is_policy_rejected(tool_name: str, status: str, text: str, error_text: str) -> tuple[bool, Optional[str]]:
    combined = (text or "") + "\n" + (error_text or "")
    if str(tool_name).lower() == "read_shell":
        cat = categorize_read_shell_rejection(combined)
        if cat:
            rejected = cat in ("disallowed_verb", "operator", "write", "timeout")
            ok_guess = status == "completed" and not re.search(r'"ok"\s*:\s*false', combined)
            if cat == "cap" and ok_guess:
                rejected = False
            return rejected, cat
    low = combined.lower()
    if status in ("error", "failed", "rejected") or re.search(r'"ok"\s*:\s*false', low):
        if any(
            k in low
            for k in (
                "rejected",
                "denied",
                "refused",
                "not allowed",
                "forbidden",
                "blocked",
                "permission",
                "unauthorized",
            )
        ):
            return True, None
    return False, None


def _record_from_part(part: dict[str, Any]) -> Optional[dict[str, Any]]:
    name = part.get("name")
    if not isinstance(name, str) or not name:
        return None
    state = part.get("state") if isinstance(part.get("state"), dict) else part
    status = str(state.get("status") or part.get("status") or "unknown")
    metadata = state.get("metadata") if isinstance(state.get("metadata"), dict) else {}
    exit_code = metadata.get("exit")
    if exit_code is not None and _int(exit_code) != 0:
        status_for_ok = "error"
    else:
        status_for_ok = status
    error_text = _flatten_content(state.get("error") or state.get("errorText") or part.get("error"))
    content_text = _flatten_content(state.get("content")) if "content" in state else _flatten_content(part.get("content") or part.get("result") or part.get("output"))
    combined = (content_text + "\n" + error_text).strip()
    ok = status_for_ok == "completed" and status not in ("error", "failed", "rejected")
    if re.search(r'"ok"\s*:\s*false', combined, re.IGNORECASE):
        ok = False
    rejected, category = _is_policy_rejected(name, status, content_text, error_text)
    input_data = state.get("input", part.get("input"))
    return {
        "name": name,
        "status": status,
        "ok": bool(ok),
        "rejected": bool(rejected),
        "rejection_category": category,
        "text": combined,
        "input": input_data,
        "input_text": _input_text(input_data),
    }


def _collect_tool_records_from_json(obj: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(obj, dict):
        if obj.get("type") == "tool" and isinstance(obj.get("name"), str):
            rec = _record_from_part(obj)
            if rec is not None:
                out.append(rec)
                return
        if isinstance(obj.get("tool"), str) and any(
            key in obj for key in ("state", "status", "input", "result", "error", "output", "ok")
        ):
            rec = _record_from_part(obj)
            if rec is not None:
                out.append(rec)
                return
        for value in obj.values():
            _collect_tool_records_from_json(value, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_tool_records_from_json(item, out)


def parse_stdout_jsonl(stdout_path: str | os.PathLike[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Return (events, stdout_tool_records, raw_text)."""
    try:
        raw = Path(stdout_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], [], ""
    events: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        events.append(obj if isinstance(obj, dict) else {"value": obj})
    records: list[dict[str, Any]] = []
    for event in events:
        _collect_tool_records_from_json(event, records)
    return events, records, raw


def summarize_tool_calls(tool_records: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    summary: dict[str, dict[str, int]] = {}
    prev_name: Optional[str] = None
    prev_failed = False
    for rec in tool_records:
        name = str(rec.get("name") or "unknown")
        entry = summary.setdefault(name, {"ok": 0, "error": 0, "rejected": 0, "retries": 0})
        if rec.get("ok"):
            entry["ok"] += 1
        else:
            entry["error"] += 1
        if rec.get("rejected"):
            entry["rejected"] += 1
        if prev_name == name and prev_failed:
            entry["retries"] += 1
        prev_name = name
        prev_failed = not bool(rec.get("ok"))
    return summary


def detect_retry_spirals(tool_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return aggregated consecutive retry-spiral signatures."""
    runs: list[dict[str, Any]] = []
    if not tool_records:
        return runs
    start = 0
    for idx in range(1, len(tool_records) + 1):
        same = idx < len(tool_records) and str(tool_records[idx].get("name")) == str(tool_records[start].get("name"))
        if same:
            continue
        run = tool_records[start:idx]
        if len(run) >= 3:
            failures = sum(1 for r in run if not r.get("ok") or r.get("rejected"))
            inputs = {str(r.get("input_text") or "") for r in run}
            same_input = len(inputs) == 1 and next(iter(inputs)) != ""
            if failures >= 3 or same_input:
                runs.append({
                    "signature": f"retry_spiral:{run[0].get('name')}",
                    "count": 1,
                    "examples": [f"{run[0].get('name')} x{len(run)} consecutive calls"],
                })
        start = idx
    return runs


def _extract_stall_flags(value: Any, out: list[str], depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "stall_flags" and isinstance(item, list):
                for flag in item:
                    name = str(flag).upper()
                    if name in _STALL_FLAGS:
                        out.append(name)
            else:
                _extract_stall_flags(item, out, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _extract_stall_flags(item, out, depth + 1)


def extract_failure_signatures(
    tool_records: list[dict[str, Any]],
    *,
    stdout_text: str = "",
    board_text: str = "",
    stall_flags: Iterable[str] = (),
    stderr_text: str = "",
) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    examples: dict[str, list[str]] = {}

    def add(signature: str, example: str = "") -> None:
        counts[signature] += 1
        bucket = examples.setdefault(signature, [])
        if example and len(bucket) < 3:
            snippet = re.sub(r"\s+", " ", example).strip()[:160]
            if snippet and snippet not in bucket:
                bucket.append(snippet)

    for rec in tool_records:
        name = str(rec.get("name") or "")
        text = str(rec.get("text") or "")
        input_text = str(rec.get("input_text") or "")
        cat = rec.get("rejection_category")
        input_obj: Any = rec.get("input")
        for sig in detect_source_reads(name, input_obj if input_obj is not None else input_text):
            add(sig, input_text or text)
        if name.lower() == "read_shell":
            rc = cat or categorize_read_shell_rejection(text)
            if rc:
                add(f"read_shell_rejection:{rc}", text)
        if name.lower() == "question":
            add("question_call", input_text or text)
        combined = (text + "\n" + input_text).strip()
        if _BOARD_GATE_RE.search(combined):
            add("board_gate_error", combined)
        if _INVALID_RECIPIENT_RE.search(combined):
            add("invalid_recipient", combined)
        if rec.get("rejected") and cat is None and not any(
            sig in counts for sig in ("board_gate_error", "invalid_recipient")
        ):
            add(f"rejected_tool:{name or 'unknown'}", text)

    for spiral in detect_retry_spirals(tool_records):
        add(spiral["signature"], "; ".join(spiral.get("examples") or []))

    for text in (stdout_text, board_text, stderr_text):
        if not text:
            continue
        for match in _BOARD_GATE_RE.finditer(text):
            start = max(0, match.start() - 40)
            add("board_gate_error", text[start : match.end() + 60])
        for match in _INVALID_RECIPIENT_RE.finditer(text):
            start = max(0, match.start() - 40)
            add("invalid_recipient", text[start : match.end() + 60])

    for flag in stall_flags:
        name = str(flag).upper()
        if name in _STALL_FLAGS:
            add(f"stall_flag:{name}", name)

    return [
        {"signature": sig, "count": int(counts[sig]), "examples": examples.get(sig, [])}
        for sig in sorted(counts)
    ]


# ---------------------------------------------------------------------------
# DB extraction
# ---------------------------------------------------------------------------
def _session_token_columns(cols: list[str]) -> dict[str, Optional[str]]:
    def choose(*names: str) -> Optional[str]:
        for name in names:
            if name in cols:
                return name
        return None

    return {
        "input": choose("tokens_input", "input_tokens", "tokens_input_total"),
        "output": choose("tokens_output", "output_tokens", "tokens_output_total"),
        "reasoning": choose("tokens_reasoning", "reasoning_tokens", "tokens_reasoning_total"),
        "cached_read": choose("tokens_cache_read", "tokens_cached_read", "cache_read_tokens"),
        "cached_write": choose("tokens_cache_write", "tokens_cached_write", "cache_write_tokens"),
    }


def _message_tokens(data: Any) -> dict[str, int] | None:
    obj = _json_obj(data)
    if not isinstance(obj, dict):
        return None
    tokens = obj.get("tokens")
    if not isinstance(tokens, dict):
        return None
    cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
    return {
        "input": _int(tokens.get("input", tokens.get("input_tokens", 0))),
        "output": _int(tokens.get("output", tokens.get("output_tokens", 0))),
        "reasoning": _int(tokens.get("reasoning", tokens.get("reasoning_tokens", 0))),
        "cached_read": _int(cache.get("read", tokens.get("cache_read", tokens.get("cached_read", 0)))),
        "cached_write": _int(cache.get("write", tokens.get("cache_write", tokens.get("cached_write", 0)))),
    }


def _read_db(db_path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "sessions": {},
        "session_order": [],
        "message_tokens": {},
        "assistant_counts": {},
        "assistant_with_tokens": 0,
        "static_overhead": None,
        "tool_records": [],
        "schema_tables": [],
        "token_source": "none",
        "token_mismatch": False,
    }
    if not db_path.is_file():
        return info
    try:
        con = _open_ro(db_path)
    except sqlite3.Error:
        return info
    try:
        tables = _tables(con)
        info["schema_tables"] = tables
        session_table = _pick_table(tables, ("session_v2", "session"))
        message_table = _pick_table(tables, ("session_message", "message"))
        part_table = _pick_table(tables, ("session_part", "part"))

        if session_table:
            cols = _columns(con, session_table)
            tok_cols = _session_token_columns(cols)
            select_parts = [
                "id",
                "parent_id" if "parent_id" in cols else "NULL",
                "agent" if "agent" in cols else "NULL",
                "model" if "model" in cols else "NULL",
                "time_created" if "time_created" in cols else "0",
            ]
            for key in ("input", "output", "reasoning", "cached_read", "cached_write"):
                col = tok_cols.get(key)
                select_parts.append(f'"{col}"' if col else "0")
            order_expr = "time_created" if "time_created" in cols else "rowid"
            rows = con.execute(
                f"select {', '.join(select_parts)} from \"{session_table}\" order by {order_expr}"
            ).fetchall()
            for row in rows:
                sid = str(row[0])
                model_val = row[3]
                if isinstance(model_val, str):
                    model_val = _json_obj(model_val) or model_val
                info["sessions"][sid] = {
                    "id": sid,
                    "parent_id": row[1],
                    "agent": row[2],
                    "model": model_val,
                    "time_created": _int(row[4]),
                    "columns": {
                        "input": _int(row[5]),
                        "output": _int(row[6]),
                        "reasoning": _int(row[7]),
                        "cached_read": _int(row[8]),
                        "cached_write": _int(row[9]),
                    },
                }
                info["session_order"].append(sid)

        if message_table:
            cols = _columns(con, message_table)
            if "session_id" in cols and "data" in cols:
                type_clause = "where type='assistant'" if "type" in cols else ""
                ordered = "order by time_created, rowid" if "time_created" in cols else "order by rowid"
                rows = con.execute(
                    f'select session_id, data from "{message_table}" {type_clause} {ordered}'
                ).fetchall()
                for sid_raw, data in rows:
                    sid = str(sid_raw)
                    info["assistant_counts"][sid] = info["assistant_counts"].get(sid, 0) + 1
                    parsed = _message_tokens(data)
                    if parsed is None:
                        continue
                    bucket = info["message_tokens"].setdefault(sid, {
                        "input": 0,
                        "output": 0,
                        "reasoning": 0,
                        "cached_read": 0,
                        "cached_write": 0,
                        "steps": 0,
                    })
                    for key in ("input", "output", "reasoning", "cached_read", "cached_write"):
                        bucket[key] += parsed[key]
                    bucket["steps"] += 1
                    info["assistant_with_tokens"] += 1
                    prompt_tokens = parsed["input"] + parsed["cached_read"] + parsed["cached_write"]
                    if info["static_overhead"] is None or prompt_tokens < info["static_overhead"]:
                        info["static_overhead"] = prompt_tokens

        if part_table:
            cols = _columns(con, part_table)
            if "data" in cols:
                where = "where type='tool'" if "type" in cols else ""
                if "time_created" in cols:
                    order = "order by time_created, rowid"
                else:
                    order = "order by rowid"
                rows = con.execute(
                    f'select data from "{part_table}" {where} {order}'
                ).fetchall()
                for (data,) in rows:
                    obj = _json_obj(data)
                    if not isinstance(obj, dict):
                        continue
                    if obj.get("type") not in (None, "tool"):
                        continue
                    rec = _record_from_part(obj)
                    if rec is not None:
                        info["tool_records"].append(rec)
    except sqlite3.Error:
        pass
    finally:
        try:
            con.close()
        except Exception:
            pass
    return info


def _collect_board(sandbox: Any) -> dict[str, Any]:
    root = Path(getattr(sandbox, "root", "."))
    board_dir = Path(getattr(sandbox, "board_dir", root / "board"))
    env = getattr(sandbox, "env", {}) or {}
    admission_path = Path(env.get("BOARD_ADMISSION_LOG", board_dir / "admission.log"))
    hook_path = Path(env.get("BOARD_HOOK_TRACE_LOG", board_dir / "hook-trace.log"))
    files: list[str] = []
    if board_dir.is_dir():
        for path in sorted(board_dir.rglob("*")):
            if path.is_file():
                try:
                    files.append(path.relative_to(board_dir).as_posix())
                except ValueError:
                    files.append(str(path))
    admissions = 0
    admission_text = ""
    if admission_path.is_file():
        try:
            admission_text = admission_path.read_text(encoding="utf-8", errors="replace")
            admissions = sum(1 for line in admission_text.splitlines() if line.strip())
        except OSError:
            pass
    hook_count = 0
    hook_text = ""
    if hook_path.is_file():
        try:
            hook_text = hook_path.read_text(encoding="utf-8", errors="replace")
            hook_count = sum(1 for line in hook_text.splitlines() if line.strip())
        except OSError:
            pass
    messages = 0
    stall_flags: list[str] = []
    board_text_parts = [admission_text, hook_text]
    board_root = str(getattr(sandbox, "board_root", "") or "")
    if board_dir.is_dir():
        for path in sorted(board_dir.glob("*.json")):
            if path.name in ("bind.json", "bind-ts.json") or path.name.endswith(".tasks.json"):
                continue
            if board_root and path.name != f"{board_root}.json" and not path.name.startswith(board_root):
                # still inspect any board state json for messages as fallback
                pass
            try:
                obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(obj, dict):
                msgs = obj.get("messages")
                if isinstance(msgs, list):
                    messages += len(msgs)
                    for msg in msgs[-50:]:
                        if isinstance(msg, dict):
                            board_text_parts.append(str(msg.get("body", "")))
                _extract_stall_flags(obj, stall_flags)
        for path in sorted(board_dir.glob("*.tasks.json")):
            try:
                obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except (OSError, json.JSONDecodeError):
                continue
            _extract_stall_flags(obj, stall_flags)
    return {
        "normalized": {
            "files": files,
            "admissions": admissions,
            "hook_trace": hook_count,
            "messages": messages,
        },
        "stall_flags": stall_flags,
        "board_text": "\n".join(part for part in board_text_parts if part),
    }


def _count_jsonl_lines(path: Optional[Path]) -> int:
    if path is None or not path.is_file():
        return 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            return sum(1 for line in fh if line.strip())
    except OSError:
        return 0


def extract_output_text(stdout_path: str | os.PathLike[str]) -> str:
    """Best-effort assistant/output text extraction from JSONL stdout."""
    events, _, raw = parse_stdout_jsonl(stdout_path)
    if not events:
        return raw

    fragments: list[str] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for key in ("text", "content", "result", "output", "response"):
                if key in obj:
                    val = obj[key]
                    if isinstance(val, str):
                        fragments.append(val)
                    else:
                        walk(val)
            for key, val in obj.items():
                if key not in ("text", "content", "result", "output", "response") and isinstance(val, (dict, list)):
                    walk(val)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    for event in events:
        walk(event)
    joined = "\n".join(f for f in fragments if isinstance(f, str) and f)
    return joined or raw


def capture_trial(
    sandbox: Any,
    run_result: Any,
    *,
    task_id: Optional[str] = None,
    trial_index: Optional[int] = None,
) -> dict[str, Any]:
    root = Path(getattr(sandbox, "root"))
    db_path = Path(getattr(sandbox, "db_path"))
    logs_dir = Path(getattr(sandbox, "logs_dir", root / "logs"))
    stdout_path = Path(getattr(run_result, "stdout_path", ""))
    stderr_path = Path(getattr(run_result, "stderr_path", ""))
    trace_path = root / "trace.json"

    db_info = _read_db(db_path)
    events, stdout_tools, raw_stdout = parse_stdout_jsonl(stdout_path)
    try:
        raw_stderr = stderr_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raw_stderr = ""

    sessions = db_info["sessions"]
    session_order = list(db_info["session_order"])
    run_sids = list(getattr(run_result, "session_ids", []) or [])
    for sid in run_sids:
        if sid not in session_order:
            session_order.append(sid)
    # Include message-visible child sessions absent from session table (alternate schema).
    for sid in db_info["message_tokens"]:
        if sid not in session_order:
            session_order.append(sid)
    for sid in db_info["assistant_counts"]:
        if sid not in session_order:
            session_order.append(sid)

    totals = {"input": 0, "output": 0, "reasoning": 0, "cached_read": 0, "cached_write": 0}
    message_totals = {k: 0 for k in totals}
    mismatch_sessions: dict[str, Any] = {}
    token_sources: set[str] = set()
    token_mismatch = False
    max_session_created = 0
    for sid in session_order:
        row = sessions.get(sid, {})
        cols = row.get("columns") or {k: 0 for k in totals}
        msg = db_info["message_tokens"].get(sid)
        col_vals = {k: _int(cols.get(k, 0)) for k in totals}
        has_cols = any(col_vals.values())
        has_msg = bool(msg and msg.get("steps", 0) > 0)
        msg_vals = {k: _int(msg.get(k, 0)) for k in totals} if has_msg else None
        if msg_vals is not None:
            for key in message_totals:
                message_totals[key] += msg_vals[key]
        if has_cols:
            vals = col_vals
            token_sources.add("session_columns")
            if msg_vals is not None and msg_vals != col_vals:
                token_mismatch = True
                mismatch_sessions[sid] = {"columns": col_vals, "messages": msg_vals}
        elif msg_vals is not None:
            vals = msg_vals
            token_sources.add("session_message.tokens")
        else:
            vals = {k: 0 for k in totals}
        for key in totals:
            totals[key] += vals[key]
        max_session_created = max(max_session_created, _int(row.get("time_created")))

    tokens = {
        "input": totals["input"],
        "output": totals["output"],
        "reasoning": totals["reasoning"],
        "cached_read": totals["cached_read"],
        "cached_write": totals["cached_write"],
        "total": sum(totals.values()),
    }
    prompt_denom = tokens["input"] + tokens["cached_read"] + tokens["cached_write"]
    cache_hit_ratio = round(tokens["cached_read"] / prompt_denom, 6) if prompt_denom > 0 else 0.0

    router_turns = 0
    subagent_turns = 0
    for sid in session_order:
        count = int(db_info["assistant_counts"].get(sid, 0))
        parent_id = (sessions.get(sid) or {}).get("parent_id")
        if parent_id:
            subagent_turns += count
        else:
            router_turns += count
    turns = router_turns + subagent_turns
    round_trips = int(db_info["assistant_with_tokens"])
    static_overhead = int(db_info["static_overhead"] or 0)

    tool_records = list(db_info["tool_records"])
    tool_source = "session_part"
    if not tool_records:
        tool_records = stdout_tools
        tool_source = "stdout_jsonl"
    tool_calls = summarize_tool_calls(tool_records)

    board_info = _collect_board(sandbox)
    stub = getattr(sandbox, "memo_stub", None)
    memo_log = None
    if stub is not None:
        memo_log = getattr(stub, "log_path", None)
    if memo_log is None:
        memo_log = logs_dir / "memo-requests.jsonl"
    memo_log_path = Path(memo_log) if memo_log else None
    memo_requests = _count_jsonl_lines(memo_log_path)

    signatures = extract_failure_signatures(
        tool_records,
        stdout_text=raw_stdout,
        board_text=board_info["board_text"],
        stall_flags=board_info["stall_flags"],
        stderr_text=raw_stderr,
    )

    artifacts: dict[str, Any] = {
        "db": str(db_path),
        "stdout": str(stdout_path),
        "stderr": str(stderr_path),
        "trace": str(trace_path),
        "board_dir": str(getattr(sandbox, "board_dir", root / "board")),
        "logs_dir": str(logs_dir),
    }
    if memo_log_path is not None and memo_log_path.exists():
        artifacts["memo_requests"] = str(memo_log_path)
    run_meta = Path(str(stdout_path) + ".meta.json")
    if run_meta.exists():
        artifacts["run_meta"] = str(run_meta)

    capture_complete = bool(db_path.is_file() and stdout_path.is_file() and stderr_path.is_file())
    trace: dict[str, Any] = {
        "schema": SCHEMA,
        "trial_id": getattr(sandbox, "trial_id", None),
        "task_id": task_id,
        "trial_index": trial_index,
        "exit_code": getattr(run_result, "exit_code", None),
        "timed_out": bool(getattr(run_result, "timed_out", False)),
        "wall_ms": int(getattr(run_result, "wall_ms", 0) or 0),
        "session_ids": session_order,
        "tokens": tokens,
        "cache_hit_ratio": cache_hit_ratio,
        "turns": turns,
        "router_turns": router_turns,
        "subagent_turns": subagent_turns,
        "round_trips": round_trips,
        "static_overhead_tokens_estimate": static_overhead,
        "tool_calls": tool_calls,
        "failure_signatures": signatures,
        "board": board_info["normalized"],
        "memo": {"requests": memo_requests},
        "artifacts_paths": artifacts,
        "capture_complete": capture_complete,
    }
    # Diagnostic extras kept out of normalized keys except token_source/mismatch.
    trace["token_source"] = ",".join(sorted(token_sources)) if token_sources else "none"
    trace["token_mismatch"] = token_mismatch
    trace["message_tokens"] = {**message_totals, "total": sum(message_totals.values())}
    if mismatch_sessions:
        trace["token_mismatch_sessions"] = mismatch_sessions
    trace["tool_source"] = tool_source
    trace["tool_events"] = tool_records

    root.mkdir(parents=True, exist_ok=True)
    tmp = trace_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(trace, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, trace_path)
    if not trace_path.is_file():
        trace["capture_complete"] = False
    return trace
