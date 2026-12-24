#!/usr/bin/env python3
"""Permanent optimization control-plane CLI (Python 3 stdlib only).

Subcommands:
  baseline          Run a multi-trial baseline batch over benchmark tasks
  trial             Run a candidate batch of benchmark trials
  gate              Tier 0 + Tier 1 keep/revert verdict and ledger append
  compare           Compare two baseline/candidate trace outputs
  harvest           Distil recurring failure signatures into dev drafts
  ledger-verify     Verify the append-only ledger hash chain
  cycle-status      Show MISSION/STATE/ledger control state
  cycle-check-lock  Inspect the single-flight cycle lock

Examples:
  python3 optimization/cli.py baseline --repo <dir> --out <dir> --trials 5 --tiers 1-4
  python3 optimization/cli.py gate --repo <dir> --base-ref <sha> --candidate-ref <sha> \
      --base-out <dir> --candidate-out <dir> --ledger optimization/ledger.jsonl

Harness/benchmark modules are imported lazily inside baseline/trial so --help
and parse tests work before those parallel lanes merge. Missing modules exit 2
with an actionable error message.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

OPTIMIZATION_DIR = Path(__file__).resolve().parent
if str(OPTIMIZATION_DIR) not in sys.path:
    sys.path.insert(0, str(OPTIMIZATION_DIR))

from lib import cycle as cycle_mod  # noqa: E402
from lib import gate as gate_mod  # noqa: E402
from lib import harvest as harvest_mod  # noqa: E402
from lib import ledger as ledger_mod  # noqa: E402
from lib import stats as stats_mod  # noqa: E402

DEFAULT_MODEL = "opencode-go/deepseek-v4.1-flash"
DEFAULT_HTTP_URL = "http://127.0.0.1:8080/"
DEFAULT_TIMEOUT_S = 300


class RuntimeUnavailable(RuntimeError):
    """Raised when parallel Phase 0 harness/benchmark modules are absent."""


class FreezeIntegrityError(RuntimeUnavailable):
    """Raised when frozen benchmark tiers drifted from freeze.json."""


def _utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _json_safe(value, depth=0):
    if depth > 8:
        return str(value)[:1000]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v, depth + 1) for v in value]
    if hasattr(value, "__dict__"):
        return _json_safe(dict(vars(value)), depth + 1)
    return str(value)[:1000]


def _getfield(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def parse_tiers(spec):
    """Parse tier specs like '1-4', '1,3,5-5', or 'all' into sorted ints."""
    if spec is None:
        return None
    if isinstance(spec, (list, tuple, set)):
        text = ",".join(str(x) for x in spec)
    else:
        text = str(spec).strip()
    if not text or text.lower() == "all":
        return None if not text or text.lower() == "all" else []
    tiers = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            bits = part.split("-", 1)
            try:
                lo, hi = int(bits[0]), int(bits[1])
            except ValueError:
                raise ValueError("invalid tier range: %r" % part)
            if lo > hi or lo < 1 or hi > 5:
                raise ValueError("tier range out of bounds: %r" % part)
            tiers.update(range(lo, hi + 1))
        else:
            try:
                val = int(part)
            except ValueError:
                raise ValueError("invalid tier: %r" % part)
            if val < 1 or val > 5:
                raise ValueError("tier out of bounds: %r" % part)
            tiers.add(val)
    if not tiers:
        raise ValueError("no tiers selected")
    return sorted(tiers)


def parse_splits(spec):
    if spec is None:
        return ["dev", "heldout"]
    if isinstance(spec, (list, tuple, set)):
        parts = [str(x).strip().lower() for x in spec]
    else:
        parts = [p.strip().lower() for p in str(spec).split(",")]
    parts = [p for p in parts if p]
    out = []
    for p in parts:
        if p in ("dev", "development"):
            p = "dev"
        elif p in ("heldout", "held-out", "held_out", "holdout"):
            p = "heldout"
        if p not in ("dev", "heldout"):
            raise ValueError("invalid split: %r" % p)
        if p not in out:
            out.append(p)
    if not out:
        raise ValueError("no splits selected")
    return out


def plan_turns(task):
    """Expand a task prompt/turns list into [{prompt, new_session, name}]."""
    if task.get("turns"):
        raw_turns = task["turns"]
    else:
        raw_turns = [{"prompt": task.get("prompt", "")}]
    planned = []
    last_group = object()
    for idx, turn in enumerate(raw_turns):
        if isinstance(turn, str):
            turn = {"prompt": turn}
        if not isinstance(turn, dict):
            raise ValueError("turn %d is not an object" % idx)
        prompt = turn.get("prompt", turn.get("text", turn.get("message", "")))
        if not isinstance(prompt, str):
            raise ValueError("turn %d prompt must be a string" % idx)
        explicit_new = bool(turn.get("new_session") or turn.get("new_conversation") or turn.get("separate_session"))
        group = turn.get("session", turn.get("conversation", None))
        if idx == 0:
            new_session = True
        elif explicit_new:
            new_session = True
        elif group is not None:
            new_session = group != last_group
        else:
            new_session = False
        if group is not None:
            last_group = group
        planned.append({
            "prompt": prompt,
            "new_session": new_session,
            "name": turn.get("name") or ("turn-%d" % (idx + 1)),
        })
    return planned


def _runtime_search_dirs(repo_root, extra_paths=None):
    if extra_paths is not None:
        return [Path(p) for p in extra_paths]
    dirs = []
    for candidate in (Path(repo_root) / "optimization", OPTIMIZATION_DIR):
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved not in dirs:
            dirs.append(resolved)
    return dirs


def import_runtime(repo_root, extra_paths=None):
    """Lazily import harness/benchmark modules from repo optimization dir."""
    dirs = _runtime_search_dirs(repo_root, extra_paths)
    for d in reversed(dirs):
        if d.exists() and str(d) not in sys.path:
            sys.path.insert(0, str(d))
    needed = {
        "sandbox": ("provision_sandbox",),
        "runner": ("run_headless", "teardown_run"),
        "capture": ("capture_trial",),
        "fixtures": ("materialize_fixture",),
        "verifiers": ("verify_task",),
    }
    loaded = {}
    missing = []
    for modname, attrs in needed.items():
        try:
            mod = importlib.import_module("harness." + modname) if modname in ("sandbox", "runner", "capture") else importlib.import_module("benchmark." + modname)
        except Exception as exc:
            missing.append("%s (%s: %s)" % (modname, type(exc).__name__, exc))
            continue
        for attr in attrs:
            if not hasattr(mod, attr):
                missing.append("%s.%s" % (modname, attr))
        loaded[modname] = mod
    if missing:
        msg = (
            "harness/benchmark runtime unavailable: missing %s. Expected modules under %s "
            "(optimization/harness/{sandbox,runner,capture}.py and "
            "optimization/benchmark/{fixtures,verifiers}.py). Merge/install Phase 0 harness and "
            "benchmark lanes, or pass --repo pointing at a checkout that contains them."
            % (", ".join(missing), " or ".join(str(d) for d in dirs))
        )
        raise RuntimeUnavailable(msg)
    cleanup_fn = None
    for mod in (loaded["sandbox"],):
        cleanup_fn = getattr(mod, "cleanup_sandbox", None)
    runtime = {
        "provision_sandbox": loaded["sandbox"].provision_sandbox,
        "cleanup_sandbox": cleanup_fn,
        "run_headless": loaded["runner"].run_headless,
        "teardown_run": loaded["runner"].teardown_run,
        "capture_trial": loaded["capture"].capture_trial,
        "materialize_fixture": loaded["fixtures"].materialize_fixture,
        "verify_task": loaded["verifiers"].verify_task,
    }
    for optional_attr in ("reset_workdir", "ensure_port_free"):
        if hasattr(loaded["sandbox"], optional_attr):
            runtime[optional_attr] = getattr(loaded["sandbox"], optional_attr)
        if hasattr(loaded["runner"], optional_attr):
            runtime[optional_attr] = getattr(loaded["runner"], optional_attr)
    return runtime


def load_registry(repo_root, registry_path=None):
    path = Path(registry_path) if registry_path else Path(repo_root) / "optimization" / "benchmark" / "registry.json"
    if not path.exists():
        raise RuntimeUnavailable("benchmark registry not found at %s; expected frozen Phase 0 registry" % path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeUnavailable("benchmark registry %s is not valid JSON: %s" % (path, exc))
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list):
        raise RuntimeUnavailable("benchmark registry %s has no tasks list" % path)
    return path, tasks


def select_tasks(tasks, tiers=None, splits=None, task_ids=None):
    tier_set = set(tiers) if tiers else None
    split_set = set(splits) if splits else None
    id_set = set(task_ids) if task_ids else None
    selected = []
    for task in tasks:
        if not isinstance(task, dict):
            continue
        try:
            tier = int(task.get("tier"))
        except (TypeError, ValueError):
            continue
        split = str(task.get("split", "")).strip().lower()
        if split in ("held-out", "held_out", "holdout"):
            split = "heldout"
        if tier_set is not None and tier not in tier_set:
            continue
        if split_set is not None and split not in split_set:
            continue
        if id_set is not None and task.get("id") not in id_set:
            continue
        selected.append(task)
    return selected


def _load_benchmark_freeze(benchmark_dir):
    freeze_py = Path(benchmark_dir) / "freeze.py"
    if freeze_py.is_file():
        spec = importlib.util.spec_from_file_location("_harness_benchmark_freeze", freeze_py)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    return importlib.import_module("benchmark.freeze")


def check_frozen_tier_integrity(selected_tasks, registry_path):
    """Fail loudly if any selected task is in a frozen tier with drifted hashes."""
    selected_tiers = set()
    for task in selected_tasks or []:
        if isinstance(task, dict):
            try:
                selected_tiers.add(int(task.get("tier")))
            except (TypeError, ValueError):
                continue
    if not selected_tiers:
        return None
    reg_path = Path(registry_path)
    benchmark_dir = reg_path.resolve().parent
    try:
        freeze_mod = _load_benchmark_freeze(benchmark_dir)
        report = freeze_mod.verify_freeze(
            registry_path=reg_path,
            fixtures_path=benchmark_dir / "fixtures.py",
            verifier_path=benchmark_dir / "verifiers.py",
            freeze_path=benchmark_dir / "freeze.json",
        )
    except Exception as exc:
        report = {
            "ok": False,
            "errors": ["freeze verification failed: %s: %s" % (type(exc).__name__, exc)],
            "frozen_tiers": [],
        }
    frozen_tiers = report.get("frozen_tiers") or []
    if not frozen_tiers:
        frozen_tiers = [1, 2, 3, 4]
    try:
        frozen_set = {int(t) for t in frozen_tiers}
    except (TypeError, ValueError):
        frozen_set = {1, 2, 3, 4}
    overlap = sorted(selected_tiers & frozen_set)
    if overlap and not report.get("ok"):
        errors = "; ".join(str(e) for e in (report.get("errors") or ["unknown drift"]))
        raise FreezeIntegrityError(
            "frozen benchmark tier integrity check FAILED for frozen tier(s) %s "
            "(selected tiers %s): %s. Restore the frozen benchmark files or refresh "
            "freeze.json only when authorized (python3 optimization/benchmark/freeze.py --verify); "
            "draft Tier 5 runs are not blocked (use --tiers 5)."
            % (",".join(str(t) for t in overlap),
               ",".join(str(t) for t in sorted(selected_tiers)), errors)
        )
    return report


def _preflight_freeze(repo_root, registry_path, tiers, splits, task_ids):
    try:
        reg_path, tasks = load_registry(repo_root, registry_path)
    except RuntimeUnavailable as exc:
        raise RuntimeUnavailable("harness/benchmark runtime unavailable: %s" % exc)
    selected = select_tasks(tasks, tiers=tiers, splits=splits, task_ids=task_ids)
    return check_frozen_tier_integrity(selected, reg_path)


def _fixture_dir_for_trial(task_id, run_tag, trial_index):
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(task_id))[:48]
    return tempfile.mkdtemp(prefix="opt-fixture-%s-t%s-" % (safe, trial_index))


_RUNTIME_ATTRS = (
    "provision_sandbox", "cleanup_sandbox", "run_headless", "teardown_run",
    "capture_trial", "materialize_fixture", "verify_task",
    "reset_workdir", "ensure_port_free",
)


def _normalize_runtime(runtime):
    """Accept either the import_runtime() dict or an object exposing the same callables."""
    if isinstance(runtime, dict):
        return runtime
    return {name: getattr(runtime, name) for name in _RUNTIME_ATTRS if hasattr(runtime, name)}


def _safe_teardown(runtime, run_result, sandbox, teardown_errors):
    try:
        runtime["teardown_run"](run_result, sandbox=sandbox)
    except TypeError:
        try:
            runtime["teardown_run"](run_result)
        except Exception as exc:
            teardown_errors.append("teardown_run: %s: %s" % (type(exc).__name__, exc))
    except Exception as exc:
        teardown_errors.append("teardown_run: %s: %s" % (type(exc).__name__, exc))


def _safe_cleanup(runtime, sandbox, teardown_errors):
    try:
        cleanup_fn = runtime.get("cleanup_sandbox")
        if cleanup_fn is not None:
            cleanup_fn(sandbox)
        elif hasattr(sandbox, "cleanup") and callable(sandbox.cleanup):
            sandbox.cleanup()
    except Exception as exc:
        teardown_errors.append("cleanup_sandbox: %s: %s" % (type(exc).__name__, exc))


def _capture_trace_path(sandbox, trace):
    paths = trace.get("artifacts_paths") if isinstance(trace, dict) else None
    if isinstance(paths, dict) and paths.get("trace"):
        return str(paths["trace"])
    root = getattr(sandbox, "root", None)
    if root:
        return str(Path(root) / "trace.json")
    return None


def _trial_trace_path(out_dir, task_id, trial_index, run_tag):
    safe_task = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(task_id))[:48]
    safe_tag = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(run_tag or "run"))[:32]
    return Path(out_dir) / "trial-traces" / ("%s-t%d-%s.json" % (safe_task, int(trial_index), safe_tag))


def run_trial(task, trial_index, *, repo_root, runtime, run_tag="run", model=DEFAULT_MODEL,
              timeout_s=None, registry_path=None, out_dir=None):
    """Execute one task trial: fixture, sandbox, turns, capture, verify, teardown."""
    runtime = _normalize_runtime(runtime)
    task_id = str(task.get("id"))
    timeout = int(timeout_s if timeout_s is not None else task.get("timeout_s", DEFAULT_TIMEOUT_S))
    model_name = model or DEFAULT_MODEL
    fixture_dir = _fixture_dir_for_trial(task_id, run_tag, trial_index)
    sandbox = None
    runs = []
    teardown_errors = []
    turn_meta = []
    verify_result = {"pass": False, "checks": [], "metrics": {}}
    trace = {}
    trace_path = None
    try:
        runtime["materialize_fixture"](task_id, fixture_dir)
        trial_id = "%s-t%d-%s" % (task_id, trial_index, run_tag)
        sandbox = runtime["provision_sandbox"](str(repo_root), trial_id, fixture_dir=fixture_dir)
        turns = plan_turns(task)
        current_session = None
        for turn in turns:
            session_arg = None if turn["new_session"] else current_session
            res = runtime["run_headless"](
                turn["prompt"], sandbox=sandbox, timeout_s=timeout,
                model=model_name, session_id=session_arg,
            )
            runs.append(res)
            sids = _getfield(res, "session_ids", None) or []
            if isinstance(sids, str):
                sids = [sids]
            if sids:
                current_session = sids[-1]
            turn_meta.append({
                "name": turn["name"],
                "new_session": bool(turn["new_session"]),
                "session_id_used": session_arg,
                "session_ids": list(sids),
                "exit_code": _getfield(res, "exit_code", None),
                "timed_out": _getfield(res, "timed_out", None),
                "wall_ms": _getfield(res, "wall_ms", None),
            })
        reg_path = str(registry_path) if registry_path else str(Path(repo_root) / "optimization" / "benchmark" / "registry.json")
        http_url = task.get("expectations", {}).get("http_url", DEFAULT_HTTP_URL) if isinstance(task.get("expectations"), dict) else DEFAULT_HTTP_URL
        board_dir = getattr(sandbox, "board_dir", "")
        board_root = getattr(sandbox, "board_root", None) or board_dir
        last_run = runs[-1] if runs else None
        try:
            captured = runtime["capture_trial"](sandbox, last_run, task_id=task_id, trial_index=trial_index)
            trace = dict(captured) if isinstance(captured, dict) else {}
        except Exception as exc:
            trace = {"capture_error": "%s: %s" % (type(exc).__name__, exc)}
        trace_path = _capture_trace_path(sandbox, trace)
        try:
            verify_result = runtime["verify_task"](
                task_id, workdir=str(getattr(sandbox, "workdir", "")),
                board_dir=str(board_dir), board_root=str(board_root),
                trace_path=trace_path, registry_path=reg_path, http_url=http_url,
            )
        except Exception as exc:
            verify_result = {
                "pass": False,
                "checks": [{"name": "verify_exception", "ok": False, "evidence": "%s: %s" % (type(exc).__name__, exc)}],
                "metrics": {},
                "error": "%s: %s" % (type(exc).__name__, exc),
            }
        if not isinstance(verify_result, dict):
            verify_result = {"pass": bool(verify_result), "checks": [], "metrics": {}}
    finally:
        for run in reversed(runs):
            _safe_teardown(runtime, run, sandbox, teardown_errors)
        if sandbox is not None:
            _safe_cleanup(runtime, sandbox, teardown_errors)
        shutil.rmtree(fixture_dir, ignore_errors=True)
    trace["task_id"] = task_id
    trace["trial_index"] = int(trial_index)
    trace["tier"] = task.get("tier")
    trace["split"] = str(task.get("split", "dev")).lower().replace("held-out", "heldout")
    trace["verifier"] = verify_result
    trace["pass"] = bool(verify_result.get("pass"))
    trace["turns"] = turn_meta
    if teardown_errors:
        trace["teardown_errors"] = teardown_errors
        trace["pass"] = False
        sigs = list(trace.get("failure_signatures") or [])
        if isinstance(trace.get("failure_signatures"), dict):
            sigs = list(trace["failure_signatures"].keys())
        if "harness_teardown_error" not in sigs:
            sigs.append("harness_teardown_error")
        trace["failure_signatures"] = sigs
    if out_dir is not None:
        try:
            dest = _trial_trace_path(out_dir, task_id, trial_index, run_tag)
            paths = trace.get("artifacts_paths")
            if isinstance(paths, dict):
                paths["trace"] = str(dest)
            else:
                trace["artifacts_paths"] = {"trace": str(dest)}
            _write_json(dest, trace)
        except Exception as exc:
            trace.setdefault("trace_persist_errors", []).append(
                "%s: %s" % (type(exc).__name__, exc)
            )
    return trace


def _empty_error_trace(task, trial_index, exc):
    return {
        "task_id": str(task.get("id")),
        "trial_index": int(trial_index),
        "tier": task.get("tier"),
        "split": str(task.get("split", "dev")).lower(),
        "pass": False,
        "verifier": {"pass": False, "checks": [], "metrics": {}},
        "error": "%s: %s" % (type(exc).__name__, exc),
        "failure_signatures": ["harness_error"],
        "tokens": {"input": 0, "output": 0, "reasoning": 0, "cached_read": 0, "cached_write": 0, "total": 0},
        "wall_ms": 0,
        "tool_calls": {},
    }


def _write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_json_safe(data), indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def run_batch(repo_root, out_dir, *, command="trial", trials=5, tiers=None, splits=None,
              registry_path=None, task_ids=None, run_tag=None, model=DEFAULT_MODEL,
              runtime=None, tasks=None, progress=None):
    """Run a multi-trial batch and write traces.jsonl + summary.json under out_dir."""
    repo_root = Path(repo_root).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if runtime is None:
        runtime = import_runtime(repo_root)
    runtime = _normalize_runtime(runtime)
    if tasks is None:
        reg_path, tasks = load_registry(repo_root, registry_path)
    else:
        reg_path = Path(registry_path) if registry_path else (repo_root / "optimization" / "benchmark" / "registry.json")
    if splits is None:
        splits = ["dev", "heldout"]
    selected = select_tasks(tasks, tiers=tiers, splits=splits, task_ids=task_ids)
    check_frozen_tier_integrity(selected, reg_path)
    run_tag = run_tag or uuid.uuid4().hex[:8]
    traces_path = out_dir / "traces.jsonl"
    if traces_path.exists():
        traces_path.unlink()
    all_traces = []
    task_records = []
    for task in selected:
        task_records.append({
            "id": task.get("id"), "tier": task.get("tier"),
            "split": str(task.get("split", "dev")).lower(), "trials": int(trials),
        })
        for trial_index in range(1, int(trials) + 1):
            try:
                trace = run_trial(
                    task, trial_index, repo_root=repo_root, runtime=runtime,
                    run_tag=run_tag, model=model, registry_path=reg_path,
                    out_dir=out_dir,
                )
            except Exception as exc:
                trace = _empty_error_trace(task, trial_index, exc)
            trace = _json_safe(trace)
            all_traces.append(trace)
            with open(traces_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(trace, sort_keys=True, ensure_ascii=False) + "\n")
            if progress is not None:
                progress(task.get("id"), trial_index, trace)
    grouped = stats_mod.group_traces_by_split(all_traces)
    overall = stats_mod.summarize_traces(all_traces)
    by_split = {}
    for split in ("dev", "heldout"):
        if grouped.get(split):
            by_split[split] = stats_mod.summarize_traces(grouped[split])
        elif split in splits:
            by_split[split] = stats_mod.summarize_traces([])
    summary = {
        "schema": "optimization-summary-v1",
        "command": command,
        "generated_at": _utc_now(),
        "repo": str(repo_root),
        "out_dir": str(out_dir),
        "run_tag": run_tag,
        "trials_requested": int(trials),
        "tiers": list(tiers) if tiers else None,
        "splits": list(splits),
        "registry_path": str(reg_path),
        "task_count": len(selected),
        "tasks": task_records,
        "trace_count": len(all_traces),
        "traces_path": str(traces_path),
        "overall": overall,
        "by_split": by_split,
        "failure_signatures": overall.get("failure_signatures", {}),
        "token_accounting": {
            "fields": ["input", "output", "reasoning", "cached_read", "cached_write", "total"],
            "effective_tokens_definition": "input + output + reasoning",
            "note": "Exact provider token totals come from the isolated harness capture; board flat metrics are not trusted alone.",
        },
    }
    _write_json(out_dir / "summary.json", summary)
    if command == "baseline":
        _write_json(out_dir / "report.json", summary)
    return summary


def _parse_trace_payload(text, source):
    if not text.strip():
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        out = []
        for lineno, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("%s:%d: malformed JSON line: %s" % (source, lineno, exc))
            if isinstance(rec, dict):
                out.append(rec)
        return out
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict) and isinstance(data.get("traces"), list):
        return [r for r in data["traces"] if isinstance(r, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def load_traces_from_dir(path):
    """Load traces from traces.jsonl, trace.json files, or a tracing file/dir."""
    p = Path(path)
    if p.is_file():
        return _parse_trace_payload(p.read_text(encoding="utf-8"), p)
    if not p.is_dir():
        raise FileNotFoundError("trace path not found: %s" % p)
    preferred = p / "traces.jsonl"
    if preferred.exists():
        return _parse_trace_payload(preferred.read_text(encoding="utf-8"), preferred)
    files = sorted([f for f in p.rglob("*.jsonl") if f.is_file()])
    if not files:
        files = sorted([f for f in p.rglob("trace*.json") if f.is_file()])
    if not files:
        skip = {"summary.json", "report.json", "registry.json", "freeze.json", "harvested_candidates.json"}
        files = sorted([f for f in p.rglob("*.json") if f.is_file() and f.name not in skip])
    traces = []
    for f in files:
        traces.extend(_parse_trace_payload(f.read_text(encoding="utf-8"), f))
    return traces


# ---------------------------------------------------------------------------
# Subcommand handlers


def _cmd_baseline(args):
    tiers = parse_tiers(args.tiers)
    splits = parse_splits(args.splits)
    _preflight_freeze(Path(args.repo).resolve(), args.registry, tiers, splits, args.task_id or None)
    runtime = import_runtime(Path(args.repo).resolve())
    summary = run_batch(
        args.repo, args.out, command="baseline", trials=args.trials, tiers=tiers,
        splits=splits, registry_path=args.registry, task_ids=args.task_id or None,
        run_tag=args.run_id, model=args.model, runtime=runtime,
    )
    if args.ledger:
        repo = Path(args.repo).resolve()
        head = "working-tree"
        try:
            proc = gate_mod._git(repo, "rev-parse", "HEAD")
            if proc.returncode == 0 and proc.stdout.strip():
                head = proc.stdout.strip()
        except Exception:
            pass
        summary_bytes = json.dumps(_json_safe(summary), sort_keys=True).encode("utf-8")
        entry = {
            "iteration": 0,
            "phase": "baseline",
            "act": "pre-act-I",
            "hypothesis": "Baseline 0 measurement",
            "target_files": [],
            "diff_sha256": ledger_mod._entry_sha256({}) if False else __import__("hashlib").sha256(summary_bytes).hexdigest(),
            "base_ref": head,
            "candidate_ref": head,
            "trials": {"dev": summary["by_split"].get("dev"), "heldout": summary["by_split"].get("heldout")},
            "tier0": [],
            "tier1": None,
            "verdict": "keep",
            "reason": "Baseline 0 recorded (no candidate promoted)",
            "commit_sha": head,
            "mission_ids": ["CTRL-08"],
        }
        appended = ledger_mod.append_entry(args.ledger, entry)
        summary["ledger"] = appended
        _write_json(Path(args.out) / "summary.json", summary)
        _write_json(Path(args.out) / "report.json", summary)
    print(json.dumps(_json_safe(summary), indent=2, sort_keys=True, ensure_ascii=False))
    return 0


def _cmd_trial(args):
    tiers = parse_tiers(args.tiers)
    splits = parse_splits(args.splits)
    _preflight_freeze(Path(args.repo).resolve(), args.registry, tiers, splits, args.task_id or None)
    runtime = import_runtime(Path(args.repo).resolve())
    summary = run_batch(
        args.repo, args.out, command="trial", trials=args.trials, tiers=tiers,
        splits=splits, registry_path=args.registry, task_ids=args.task_id or None,
        run_tag=args.run_id, model=args.model, runtime=runtime,
    )
    print(json.dumps(_json_safe(summary), indent=2, sort_keys=True, ensure_ascii=False))
    return 0


def _cmd_gate(args):
    repo = Path(args.repo).resolve()
    registry_path = args.registry or str(repo / "optimization" / "benchmark" / "registry.json")
    base_traces = load_traces_from_dir(args.base_out)
    cand_traces = load_traces_from_dir(args.candidate_out)
    metadata = {
        "iteration": args.iteration,
        "hypothesis": args.hypothesis,
        "phase": args.phase,
        "act": args.act,
        "mission_ids": list(args.mission_id or []),
    }
    result = gate_mod.run_gate(
        repo, args.base_ref, args.candidate_ref,
        registry_path=registry_path,
        base_traces=base_traces, cand_traces=cand_traces,
        ledger_path=args.ledger, metadata=metadata,
    )
    if args.out:
        _write_json(args.out, result)
    print(json.dumps(_json_safe(result), indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if result.get("keep") else 1


def _cmd_compare(args):
    base_traces = load_traces_from_dir(args.base_out)
    cand_traces = load_traces_from_dir(args.candidate_out)
    result = stats_mod.compare_traces(base_traces, cand_traces, min_trials=args.min_trials)
    if args.out:
        _write_json(args.out, result)
    print(json.dumps(_json_safe(result), indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if result.get("keep") else 1


def _cmd_harvest(args):
    drafts = harvest_mod.harvest_traces(args.traces, min_count=args.min_count)
    registry = args.registry or str(Path(args.repo).resolve() / "optimization" / "benchmark" / "registry.json") if getattr(args, "repo", None) else args.registry
    out = harvest_mod.write_harvested_candidates(drafts, args.out, registry_path=registry)
    print(json.dumps({"ok": True, "out": out, "count": len(drafts), "ids": [d["id"] for d in drafts]}))
    return 0


def _cmd_ledger_verify(args):
    result = ledger_mod.verify_ledger(args.ledger)
    print(json.dumps(_json_safe(result), indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if result.get("ok") else 1


def _cmd_cycle_status(args):
    state = cycle_mod.read_control_state(Path(args.repo).resolve())
    print(json.dumps(_json_safe(state), indent=2, sort_keys=True, ensure_ascii=False))
    return 0


def _cmd_cycle_check_lock(args):
    status = cycle_mod.lock_status(args.lock_path, stale_after_s=args.stale_after)
    print(json.dumps(_json_safe(status), indent=2, sort_keys=True, ensure_ascii=False))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="optimization/cli.py",
        description="Harness RL optimization control plane: baseline/trial runs, gates, ledger, harvest, cycle state.",
        epilog=(
            "Examples:\n"
            "  python3 optimization/cli.py baseline --repo <dir> --out <dir> --trials 5 --tiers 1-4\n"
            "  python3 optimization/cli.py trial --repo <dir> --out <dir> --trials 5 --tiers 1-4\n"
            "  python3 optimization/cli.py gate --repo <dir> --base-ref <sha> --candidate-ref <sha> "
            "--base-out <dir> --candidate-out <dir> --ledger optimization/ledger.jsonl\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="subcommand", metavar="<subcommand>")
    sub.required = True

    def add_batch_args(p):
        p.add_argument("--repo", required=True, help="Repository/checkout containing optimization/harness and optimization/benchmark")
        p.add_argument("--out", required=True, help="Output directory for traces.jsonl and summary.json")
        p.add_argument("--trials", type=int, default=5, help="Independent trials per task (default 5, minimum gate is 5)")
        p.add_argument("--tiers", default="1-4", help="Tier filter such as 1-4, 1,2,5 (default 1-4)")
        p.add_argument("--splits", default="dev,heldout", help="Comma-separated splits: dev,heldout (default both)")
        p.add_argument("--registry", default=None, help="Benchmark registry.json path (default <repo>/optimization/benchmark/registry.json)")
        p.add_argument("--task-id", action="append", default=[], help="Restrict to task id(s); repeatable")
        p.add_argument("--run-id", default=None, help="Deterministic run tag for trial ids (default random hex)")
        p.add_argument("--model", default=DEFAULT_MODEL, help="OpenCode model reference (default %s)" % DEFAULT_MODEL)

    p_base = sub.add_parser("baseline", help="Run Baseline 0 multi-trial batch and write report JSON")
    add_batch_args(p_base)
    p_base.add_argument("--ledger", default=None, help="Optional ledger path to append the Baseline 0 section")
    p_base.set_defaults(func=_cmd_baseline)

    p_trial = sub.add_parser("trial", help="Run a candidate multi-trial batch and write traces + summary JSON")
    add_batch_args(p_trial)
    p_trial.set_defaults(func=_cmd_trial)

    p_gate = sub.add_parser("gate", help="Run Tier 0 checks + Tier 1 comparison, append ledger, print keep/revert")
    p_gate.add_argument("--repo", required=True, help="Repository containing base/candidate refs")
    p_gate.add_argument("--base-ref", required=True, help="Baseline git ref/sha")
    p_gate.add_argument("--candidate-ref", required=True, help="Candidate git ref/sha (checked out in isolated worktree)")
    p_gate.add_argument("--base-out", required=True, help="Baseline output dir (traces.jsonl) or trace file")
    p_gate.add_argument("--candidate-out", required=True, help="Candidate output dir (traces.jsonl) or trace file")
    p_gate.add_argument("--ledger", default=None, help="Append-only ledger JSONL path")
    p_gate.add_argument("--registry", default=None, help="Benchmark registry path (default <repo>/optimization/benchmark/registry.json)")
    p_gate.add_argument("--out", default=None, help="Optional JSON file for full gate result")
    p_gate.add_argument("--iteration", type=int, default=0, help="Iteration number for the ledger entry")
    p_gate.add_argument("--hypothesis", default="", help="Hypothesis text for the ledger entry")
    p_gate.add_argument("--phase", default="phase0", help="Phase for the ledger entry")
    p_gate.add_argument("--act", default="pre-act-I", help="Act for the ledger entry")
    p_gate.add_argument("--mission-id", action="append", default=[], help="MISSION.md item id targeted; repeatable")
    p_gate.set_defaults(func=_cmd_gate)

    p_cmp = sub.add_parser("compare", help="Compare baseline and candidate trace outputs (Tier 1 decision)")
    p_cmp.add_argument("--base-out", required=True, help="Baseline output dir (traces.jsonl) or trace file")
    p_cmp.add_argument("--candidate-out", required=True, help="Candidate output dir (traces.jsonl) or trace file")
    p_cmp.add_argument("--min-trials", type=int, default=5, help="Minimum trials per task per split (default 5)")
    p_cmp.add_argument("--out", default=None, help="Optional JSON file for compare result")
    p_cmp.set_defaults(func=_cmd_compare)

    p_harv = sub.add_parser("harvest", help="Distil recurring failure signatures into dev-split candidate drafts JSON")
    p_harv.add_argument("--traces", nargs="+", required=True, help="Trace JSON/JSONL file(s)")
    p_harv.add_argument("--out", required=True, help="Harvested candidates JSON (never registry/freeze/heldout)")
    p_harv.add_argument("--min-count", type=int, default=1, help="Minimum occurrence count (default 1)")
    p_harv.add_argument("--repo", default=None, help="Optional repo dir used to guard against overwriting its registry.json")
    p_harv.add_argument("--registry", default=None, help="Optional registry path guard")
    p_harv.set_defaults(func=_cmd_harvest)

    p_led = sub.add_parser("ledger-verify", help="Verify append-only ledger sequence/hash chain")
    p_led.add_argument("--ledger", required=True, help="Ledger JSONL path")
    p_led.set_defaults(func=_cmd_ledger_verify)

    p_cs = sub.add_parser("cycle-status", help="Show MISSION/STATE/ledger state and next unchecked item")
    p_cs.add_argument("--repo", required=True, help="Repository containing optimization/MISSION.md and STATE.md")
    p_cs.set_defaults(func=_cmd_cycle_status)

    p_cl = sub.add_parser("cycle-check-lock", help="Inspect the single-flight cycle lock without acquiring it")
    p_cl.add_argument("--lock-path", default=cycle_mod.DEFAULT_LOCK_PATH, help="Lock file path (default %s)" % cycle_mod.DEFAULT_LOCK_PATH)
    p_cl.add_argument("--stale-after", type=int, default=cycle_mod.DEFAULT_STALE_AFTER_S, help="Stale lock age in seconds")
    p_cl.set_defaults(func=_cmd_cycle_check_lock)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except RuntimeUnavailable as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except (ValueError, ledger_mod.LedgerError, harvest_mod.HarvestError, FileNotFoundError, OSError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
