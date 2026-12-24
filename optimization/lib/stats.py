"""Deterministic, stdlib-only statistics and trace comparison.

All functions avoid external dependencies and use only integer/float arithmetic
available in the Python standard library. Bootstrap resampling is seeded so
identical inputs produce identical results.

Definitions used across the module
----------------------------------
- p90 uses nearest-rank: rank = ceil(0.9 * n), 1-based, over sorted values.
- median is the standard middle value or mean of the two middle values.
- effective tokens per trace = input + output + reasoning (cached read/write
  are reported separately so cache efficiency and fresh burn are both visible).
- cache_hit_ratio is taken from the trace field when present, otherwise
  cached_read / (input + cached_read), then averaged over traces.
- wall_ms, router_turns, subagent_turns, round_trips, planner/worker/reviewer
  counts are reported as per-trace means in summarize_traces; per-trace raw
  values drive bootstrap comparison.

compare_traces rule (exact)
---------------------------
Traces are grouped into "dev" and "heldout" split (explicit ``split`` field;
otherwise a task id containing ``-H-`` or ``heldout`` maps to heldout, all
others to dev). Both splits must be present in base and candidate, and:
1. When task ids are present, every (split, task_id) needs at least
   ``min_trials`` traces in both base and candidate. Without task ids, each
   split needs at least ``min_trials`` traces on both sides.
2. Pass rate must not regress on dev or heldout, overall or per task.
3. No failure signature may appear with a higher count in candidate than base
   on either split (new or increased signatures both fail).
4. At least one primary metric must improve on dev with a 95% bootstrap CI
   excluding zero (higher-is-better: ci_low > 0; lower-is-better:
   ci_high < 0) AND the heldout point estimate for that same metric must not
   move in the wrong direction. Candidates: pass_rate (higher),
   effective_tokens median/p90 (lower), wall_ms median/p90 (lower),
   round_trips (lower), cache_hit_ratio (higher).
5. Static overhead prompt bloat (candidate mean static_overhead > base on
   either split) fails unless there is a capability gain, defined as pass_rate
   passing rule 4 (dev bootstrap evidence + heldout non-regression).
``keep`` is true only when every check passes.
"""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict

EPS = 1e-9
SPLITS = ("dev", "heldout")


def _as_float_list(values):
    return [float(v) for v in values]


def median(values):
    """Median; empty input returns 0.0."""
    vals = sorted(_as_float_list(values))
    n = len(vals)
    if n == 0:
        return 0.0
    mid = n // 2
    if n % 2:
        return vals[mid]
    return (vals[mid - 1] + vals[mid]) / 2.0


def p90(values):
    """Nearest-rank 90th percentile; empty input returns 0.0."""
    vals = sorted(_as_float_list(values))
    n = len(vals)
    if n == 0:
        return 0.0
    rank = (9 * n + 9) // 10  # ceil(0.9 * n) in integer arithmetic
    rank = max(1, min(n, rank))
    return vals[rank - 1]


def mean(values):
    """Arithmetic mean; empty input returns 0.0."""
    vals = _as_float_list(values)
    if not vals:
        return 0.0
    return sum(vals) / len(vals)


def _statistic(values, statistic):
    if statistic == "mean":
        return mean(values)
    if statistic == "median":
        return median(values)
    if statistic == "p90":
        return p90(values)
    raise ValueError("unknown statistic: %r" % (statistic,))


def bootstrap_ci_delta(base_values, cand_values, samples=2000, seed=0, statistic="mean"):
    """Deterministic bootstrap 95% CI for statistic(candidate) - statistic(base).

    Resamples base and candidate independently with replacement (same sample
    size as the input), ``samples`` times, using ``random.Random(seed)``.
    Returns a dict with observed point delta, percentile CI bounds and metadata.
    """
    if int(samples) < 1:
        raise ValueError("samples must be >= 1")
    base = _as_float_list(base_values)
    cand = _as_float_list(cand_values)
    if not base or not cand:
        return {
            "delta": 0.0,
            "ci_low": 0.0,
            "ci_high": 0.0,
            "ci_level": 0.95,
            "samples": int(samples),
            "seed": seed,
            "statistic": statistic,
            "base_n": len(base),
            "cand_n": len(cand),
            "base_stat": _statistic(base, statistic) if base else 0.0,
            "cand_stat": _statistic(cand, statistic) if cand else 0.0,
            "empty": True,
        }
    base_stat = _statistic(base, statistic)
    cand_stat = _statistic(cand, statistic)
    observed = cand_stat - base_stat
    rng = random.Random(seed)
    n_b = len(base)
    n_c = len(cand)
    deltas = []
    for _ in range(int(samples)):
        rb = [base[rng.randrange(n_b)] for _ in range(n_b)]
        rc = [cand[rng.randrange(n_c)] for _ in range(n_c)]
        deltas.append(_statistic(rc, statistic) - _statistic(rb, statistic))
    deltas.sort()
    n = len(deltas)
    lo_rank = max(1, min(n, int(math.ceil(0.025 * n))))
    hi_rank = max(1, min(n, int(math.ceil(0.975 * n))))
    return {
        "delta": observed,
        "ci_low": deltas[lo_rank - 1],
        "ci_high": deltas[hi_rank - 1],
        "ci_level": 0.95,
        "samples": int(samples),
        "seed": seed,
        "statistic": statistic,
        "base_n": n_b,
        "cand_n": n_c,
        "base_stat": base_stat,
        "cand_stat": cand_stat,
        "empty": False,
    }


# ---------------------------------------------------------------------------
# Trace extraction helpers


def _dig(obj, *keys, default=None):
    cur = obj
    for key in keys:
        if isinstance(cur, dict):
            if key not in cur:
                return default
            cur = cur[key]
        else:
            return default
    return default if cur is None else cur


def _num(value, default=0):
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return value
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _tokens_of(trace):
    tokens = trace.get("tokens")
    if not isinstance(tokens, dict):
        tokens = trace.get("token_usage") if isinstance(trace.get("token_usage"), dict) else None
    if tokens is None:
        tokens = trace.get("usage") if isinstance(trace.get("usage"), dict) else {}
    inp = _num(tokens.get("input", tokens.get("input_tokens", 0)))
    out = _num(tokens.get("output", tokens.get("output_tokens", 0)))
    reasoning = _num(tokens.get("reasoning", tokens.get("reasoning_tokens", 0)))
    cached_read = _num(tokens.get("cached_read", tokens.get("cache_read", tokens.get("cached_input_tokens", 0))))
    cached_write = _num(tokens.get("cached_write", tokens.get("cache_write", 0)))
    cached = tokens.get("cached")
    if cached is not None:
        cached_total = _num(cached)
    else:
        cached_total = cached_read + cached_write
    return {
        "input": inp,
        "output": out,
        "reasoning": reasoning,
        "cached": cached_total,
        "cached_read": cached_read,
        "cached_write": cached_write,
    }


def effective_tokens(trace):
    t = _tokens_of(trace)
    return t["input"] + t["output"] + t["reasoning"]


def wall_ms(trace):
    return _num(trace.get("wall_ms", trace.get("wall_clock_ms", 0)))


def round_trips(trace):
    if "round_trips" in trace:
        return _num(trace.get("round_trips"))
    turns = trace.get("turns")
    if isinstance(turns, dict) and "round_trips" in turns:
        return _num(turns.get("round_trips"))
    return 0


def router_turns(trace):
    if "router_turns" in trace:
        return _num(trace.get("router_turns"))
    return _num(_dig(trace, "turns", "router_turns", default=0))


def subagent_turns(trace):
    if "subagent_turns" in trace:
        return _num(trace.get("subagent_turns"))
    return _num(_dig(trace, "turns", "subagent_turns", default=0))


def trace_cache_ratio(trace):
    if trace.get("cache_hit_ratio") is not None:
        return _num(trace.get("cache_hit_ratio"))
    t = _tokens_of(trace)
    denom = t["input"] + t["cached_read"]
    if denom <= 0:
        return 0.0
    return t["cached_read"] / denom


def static_overhead(trace):
    for key in ("static_overhead_tokens_estimate", "static_overhead_tokens", "static_overhead"):
        if trace.get(key) is not None:
            return _num(trace.get(key))
    return _num(_dig(trace, "metrics", "static_overhead", default=0))


def trace_passed(trace):
    if isinstance(trace.get("pass"), bool):
        return trace["pass"]
    if isinstance(trace.get("passed"), bool):
        return trace["passed"]
    if isinstance(trace.get("verifier"), dict) and isinstance(trace["verifier"].get("pass"), bool):
        return trace["verifier"]["pass"]
    if isinstance(trace.get("metrics"), dict) and isinstance(trace["metrics"].get("pass"), bool):
        return trace["metrics"]["pass"]
    return False


def split_of_trace(trace):
    raw = trace.get("split") or trace.get("task_split") or _dig(trace, "meta", "split", default="")
    raw = str(raw or "").strip().lower()
    if raw in ("heldout", "held-out", "held_out", "holdout", "validation", "valid"):
        return "heldout"
    if raw in ("dev", "development", "train"):
        return "dev"
    if raw:
        return raw
    tid = str(trace.get("task_id") or "").upper()
    if "-H-" in tid or "HELDOUT" in tid or "HELD_OUT" in tid:
        return "heldout"
    return "dev"


def group_traces_by_split(traces):
    groups = defaultdict(list)
    for trace in traces:
        groups[split_of_trace(trace)].append(trace)
    return dict(groups)


def _failure_signature_counter(trace):
    counter = Counter()
    raw = trace.get("failure_signatures")
    if isinstance(raw, dict):
        for sig, cnt in raw.items():
            counter[str(sig)] += max(1, int(_num(cnt, 1)))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                counter[item] += 1
            elif isinstance(item, dict):
                sig = item.get("signature") or item.get("name") or item.get("id")
                if sig is not None:
                    counter[str(sig)] += max(1, int(_num(item.get("count", 1), 1)))
    raw_counts = trace.get("failure_signature_counts")
    if isinstance(raw_counts, dict):
        for sig, cnt in raw_counts.items():
            counter[str(sig)] += max(1, int(_num(cnt, 1)))
    return counter


def _tool_totals(traces):
    by_tool = {}
    totals = {"error": 0, "rejected": 0, "retries": 0}
    for trace in traces:
        calls = trace.get("tool_calls")
        if not isinstance(calls, dict):
            continue
        for name, rec in calls.items():
            if isinstance(rec, dict):
                err = _num(rec.get("error", rec.get("errors", 0)))
                rej = _num(rec.get("rejected", rec.get("rejections", rec.get("reject", 0))))
                ret = _num(rec.get("retries", rec.get("retry", 0)))
                calls_n = _num(rec.get("calls", rec.get("count", 0)))
            else:
                err = rej = ret = 0
                calls_n = _num(rec)
            entry = by_tool.setdefault(name, {"calls": 0, "error": 0, "rejected": 0, "retries": 0})
            entry["calls"] += calls_n
            entry["error"] += err
            entry["rejected"] += rej
            entry["retries"] += ret
            totals["error"] += err
            totals["rejected"] += rej
            totals["retries"] += ret
    return totals, by_tool


def _question_calls(trace):
    if trace.get("question_calls") is not None:
        return _num(trace.get("question_calls"))
    calls = trace.get("tool_calls")
    if isinstance(calls, dict):
        rec = calls.get("question")
        if isinstance(rec, dict):
            for key in ("calls", "count", "ok", "success"):
                if key in rec:
                    return _num(rec.get(key))
        elif rec is not None:
            return _num(rec)
    counter = _failure_signature_counter(trace)
    return sum(v for k, v in counter.items() if "question" in k.lower() and ("false" in k.lower() or "missed" in k.lower() or "call" in k.lower()))


def summarize_traces(traces):
    """Return aggregate metrics for a sequence of normalized trace dicts."""
    traces = list(traces or [])
    n = len(traces)
    passed = sum(1 for t in traces if trace_passed(t))
    tokens_by_kind = {"input": [], "output": [], "reasoning": [], "cached": []}
    effective = []
    ratios = []
    overhead = []
    walls = []
    rturns = []
    sturns = []
    trips = []
    spirals = 0
    plugin_reads = 0
    board_friction = 0
    question_calls = 0
    planner = []
    worker = []
    reviewer = []
    failure_sigs = Counter()
    for trace in traces:
        tok = _tokens_of(trace)
        for kind in tokens_by_kind:
            tokens_by_kind[kind].append(tok[kind])
        effective.append(effective_tokens(trace))
        ratios.append(trace_cache_ratio(trace))
        overhead.append(static_overhead(trace))
        walls.append(wall_ms(trace))
        rturns.append(router_turns(trace))
        sturns.append(subagent_turns(trace))
        trips.append(round_trips(trace))
        sig = trace.get("retry_spirals")
        if isinstance(sig, list):
            spirals += len(sig)
        else:
            spirals += _num(sig, 0)
        plugin_reads += _num(trace.get("plugin_reads"), 0)
        board_friction += _num(trace.get("board_gate_friction"), 0)
        question_calls += _question_calls(trace)
        planner.append(_num(trace.get("planner_count", _dig(trace, "swarm", "planner_count", default=0))))
        worker.append(_num(trace.get("worker_count", _dig(trace, "swarm", "worker_count", default=0))))
        reviewer.append(_num(trace.get("reviewer_count", _dig(trace, "swarm", "reviewer_count", default=0))))
        failure_sigs.update(_failure_signature_counter(trace))

    # Signature-derived counters when explicit fields are absent.
    if n and all("plugin_reads" not in t for t in traces):
        plugin_reads = sum(
            v for k, v in failure_sigs.items()
            if "plugin_read" in k.lower() or "source_read" in k.lower() or "agent_read" in k.lower()
        )
    if n and all("board_gate_friction" not in t for t in traces):
        board_friction = sum(
            v for k, v in failure_sigs.items()
            if any(term in k.lower() for term in ("board_gate", "review_gate", "status_gate", "admission_refus", "verdict_auth", "liveness_", "invalid_recipient"))
        )

    def stat_block(values):
        return {
            "total": sum(values),
            "median": median(values),
            "p90": p90(values),
        }

    tool_totals, by_tool = _tool_totals(traces)
    return {
        "n": n,
        "passed": passed,
        "pass_rate": (passed / n) if n else 0.0,
        "tokens": {kind: stat_block(vals) for kind, vals in tokens_by_kind.items()},
        "effective_tokens": stat_block(effective),
        "cache_hit_ratio": mean(ratios),
        "static_overhead": mean(overhead),
        "static_overhead_median": median(overhead),
        "static_overhead_p90": p90(overhead),
        "router_turns": mean(rturns),
        "subagent_turns": mean(sturns),
        "round_trips": mean(trips),
        "wall_ms": {
            "median": median(walls),
            "p90": p90(walls),
            "max": max(walls) if walls else 0.0,
            "mean": mean(walls),
        },
        "tool_calls": {
            "error": int(tool_totals["error"]),
            "rejected": int(tool_totals["rejected"]),
            "retries": int(tool_totals["retries"]),
            "by_tool": by_tool,
        },
        "tool_error_count": int(tool_totals["error"]),
        "tool_reject_count": int(tool_totals["rejected"]),
        "tool_retry_count": int(tool_totals["retries"]),
        "retry_spirals": int(spirals),
        "plugin_reads": int(plugin_reads),
        "board_gate_friction": int(board_friction),
        "question_calls": int(question_calls),
        "planner_count": mean(planner),
        "worker_count": mean(worker),
        "reviewer_count": mean(reviewer),
        "failure_signatures": dict(sorted(failure_sigs.items())),
    }


# ---------------------------------------------------------------------------
# Comparison


def _values(traces, extractor):
    return [extractor(t) for t in traces]


def _metric_point(traces, metric_id):
    if metric_id == "pass_rate":
        return mean(_values(traces, lambda t: 1.0 if trace_passed(t) else 0.0))
    if metric_id == "effective_tokens_median":
        return median(_values(traces, effective_tokens))
    if metric_id == "effective_tokens_p90":
        return p90(_values(traces, effective_tokens))
    if metric_id == "wall_ms_median":
        return median(_values(traces, wall_ms))
    if metric_id == "wall_ms_p90":
        return p90(_values(traces, wall_ms))
    if metric_id == "round_trips":
        return mean(_values(traces, round_trips))
    if metric_id == "cache_hit_ratio":
        return mean(_values(traces, trace_cache_ratio))
    raise ValueError("unknown metric: %r" % (metric_id,))


_PRIMARY_METRICS = [
    # (id, direction, bootstrap_statistic, extractor)
    ("pass_rate", "higher", "mean", lambda t: 1.0 if trace_passed(t) else 0.0),
    ("effective_tokens_median", "lower", "median", effective_tokens),
    ("effective_tokens_p90", "lower", "p90", effective_tokens),
    ("wall_ms_median", "lower", "median", wall_ms),
    ("wall_ms_p90", "lower", "p90", wall_ms),
    ("round_trips", "lower", "mean", round_trips),
    ("cache_hit_ratio", "higher", "mean", trace_cache_ratio),
]


def _check(check_id, ok, detail):
    return {"id": check_id, "ok": bool(ok), "detail": detail}


def _pass_rate_by_task(traces):
    groups = defaultdict(list)
    for t in traces:
        tid = str(t.get("task_id") or "__unkeyed__")
        groups[tid].append(t)
    return {tid: mean([1.0 if trace_passed(t) else 0.0 for t in ts]) for tid, ts in groups.items()}


def compare_traces(base, cand, min_trials=5):
    """Compare candidate traces against baseline traces; return keep decision."""
    base = list(base or [])
    cand = list(cand or [])
    base_groups = group_traces_by_split(base)
    cand_groups = group_traces_by_split(cand)
    checks = []

    splits_present = all(len(base_groups.get(s, [])) > 0 and len(cand_groups.get(s, [])) > 0 for s in SPLITS)
    checks.append(_check("splits_present", splits_present, {
        "base_counts": {s: len(base_groups.get(s, [])) for s in SPLITS},
        "cand_counts": {s: len(cand_groups.get(s, [])) for s in SPLITS},
        "required": list(SPLITS),
    }))

    all_traces = base + cand
    task_ids_present = any(t.get("task_id") for t in all_traces)
    min_trials_violations = []
    if task_ids_present:
        for split in SPLITS:
            base_by_task = defaultdict(list)
            cand_by_task = defaultdict(list)
            for t in base_groups.get(split, []):
                base_by_task[str(t.get("task_id") or "__unkeyed__")].append(t)
            for t in cand_groups.get(split, []):
                cand_by_task[str(t.get("task_id") or "__unkeyed__")].append(t)
            for tid in sorted(set(base_by_task) | set(cand_by_task)):
                nb = len(base_by_task.get(tid, []))
                nc = len(cand_by_task.get(tid, []))
                if nb < min_trials or nc < min_trials:
                    min_trials_violations.append({
                        "split": split, "task_id": tid, "base": nb, "candidate": nc,
                    })
    else:
        for split in SPLITS:
            nb = len(base_groups.get(split, []))
            nc = len(cand_groups.get(split, []))
            if nb < min_trials or nc < min_trials:
                min_trials_violations.append({
                    "split": split, "task_id": None, "base": nb, "candidate": nc,
                })
    checks.append(_check("min_trials", not min_trials_violations, {
        "min_trials": min_trials,
        "violations": min_trials_violations,
    }))

    # Pass rate non-regression (overall split + per task).
    pass_violations = []
    for split in SPLITS:
        b_rate = mean([1.0 if trace_passed(t) else 0.0 for t in base_groups.get(split, [])])
        c_rate = mean([1.0 if trace_passed(t) else 0.0 for t in cand_groups.get(split, [])])
        if c_rate + EPS < b_rate:
            pass_violations.append({
                "split": split, "scope": "overall", "base": b_rate, "candidate": c_rate,
            })
        if task_ids_present:
            b_tasks = _pass_rate_by_task(base_groups.get(split, []))
            c_tasks = _pass_rate_by_task(cand_groups.get(split, []))
            for tid in sorted(set(b_tasks) | set(c_tasks)):
                if tid not in b_tasks or tid not in c_tasks:
                    continue
                if c_tasks[tid] + EPS < b_tasks[tid]:
                    pass_violations.append({
                        "split": split, "scope": "task", "task_id": tid,
                        "base": b_tasks[tid], "candidate": c_tasks[tid],
                    })
    checks.append(_check("pass_rate_non_regression", not pass_violations, {
        "violations": pass_violations,
    }))

    # Failure signatures: no new or increased signatures on either split.
    sig_violations = []
    for split in SPLITS:
        b_sig = summarize_traces(base_groups.get(split, []))["failure_signatures"]
        c_sig = summarize_traces(cand_groups.get(split, []))["failure_signatures"]
        for sig in sorted(set(b_sig) | set(c_sig)):
            b_count = b_sig.get(sig, 0)
            c_count = c_sig.get(sig, 0)
            if c_count > b_count:
                sig_violations.append({
                    "split": split, "signature": sig, "base": b_count, "candidate": c_count,
                })
    checks.append(_check("no_new_failure_signatures", not sig_violations, {
        "violations": sig_violations,
    }))

    # Primary metrics with bootstrap evidence on dev and heldout non-regression.
    bootstrap = {}
    primary_candidates = []
    selected_metric = None
    capability_gain = False
    for metric_id, direction, stat, extractor in _PRIMARY_METRICS:
        b_dev = _values(base_groups.get("dev", []), extractor)
        c_dev = _values(cand_groups.get("dev", []), extractor)
        b_held = _values(base_groups.get("heldout", []), extractor)
        c_held = _values(cand_groups.get("heldout", []), extractor)
        boot_dev = bootstrap_ci_delta(b_dev, c_dev, samples=2000, seed=0, statistic=stat)
        b_held_point = _statistic(b_held, stat) if b_held else 0.0
        c_held_point = _statistic(c_held, stat) if c_held else 0.0
        if direction == "higher":
            evidence = boot_dev["ci_low"] > 0.0
            heldout_ok = c_held_point + EPS >= b_held_point
        else:
            evidence = boot_dev["ci_high"] < 0.0
            heldout_ok = c_held_point <= b_held_point + EPS
        entry = {
            "metric": metric_id,
            "direction": direction,
            "dev": boot_dev,
            "heldout": {
                "base": b_held_point,
                "candidate": c_held_point,
                "delta": c_held_point - b_held_point,
                "non_regression": bool(heldout_ok),
                "statistic": stat,
            },
            "dev_evidence": bool(evidence),
            "heldout_non_regression": bool(heldout_ok),
            "passes": bool(evidence and heldout_ok),
        }
        bootstrap[metric_id] = entry
        primary_candidates.append(entry)
        if entry["passes"] and selected_metric is None:
            selected_metric = metric_id
        if metric_id == "pass_rate" and entry["passes"]:
            capability_gain = True
    checks.append(_check("primary_metric_improvement", selected_metric is not None, {
        "selected": selected_metric,
        "candidates": primary_candidates,
    }))

    # Static overhead / prompt bloat regression unless capability gain.
    overhead_detail = {}
    overhead_violations = []
    for split in SPLITS:
        b_metrics = summarize_traces(base_groups.get(split, []))
        c_metrics = summarize_traces(cand_groups.get(split, []))
        b_ov = b_metrics["static_overhead"]
        c_ov = c_metrics["static_overhead"]
        overhead_detail[split] = {"base": b_ov, "candidate": c_ov, "delta": c_ov - b_ov}
        if c_ov > b_ov + EPS:
            overhead_violations.append(split)
    overhead_ok = (not overhead_violations) or capability_gain
    checks.append(_check("static_overhead_non_regression", overhead_ok, {
        "splits": overhead_detail,
        "capability_gain": capability_gain,
        "regressed_splits": overhead_violations,
    }))

    # Deltas snapshot for callers/ledger.
    deltas = {"base": {}, "candidate": {}, "delta": {}, "bootstrap": bootstrap}
    for split in SPLITS:
        b_metrics = summarize_traces(base_groups.get(split, []))
        c_metrics = summarize_traces(cand_groups.get(split, []))
        deltas["base"][split] = b_metrics
        deltas["candidate"][split] = c_metrics
        deltas["delta"][split] = {
            "pass_rate": c_metrics["pass_rate"] - b_metrics["pass_rate"],
            "effective_tokens_median": c_metrics["effective_tokens"]["median"] - b_metrics["effective_tokens"]["median"],
            "effective_tokens_p90": c_metrics["effective_tokens"]["p90"] - b_metrics["effective_tokens"]["p90"],
            "effective_tokens_total": c_metrics["effective_tokens"]["total"] - b_metrics["effective_tokens"]["total"],
            "wall_ms_median": c_metrics["wall_ms"]["median"] - b_metrics["wall_ms"]["median"],
            "wall_ms_p90": c_metrics["wall_ms"]["p90"] - b_metrics["wall_ms"]["p90"],
            "round_trips": c_metrics["round_trips"] - b_metrics["round_trips"],
            "cache_hit_ratio": c_metrics["cache_hit_ratio"] - b_metrics["cache_hit_ratio"],
            "static_overhead": c_metrics["static_overhead"] - b_metrics["static_overhead"],
            "router_turns": c_metrics["router_turns"] - b_metrics["router_turns"],
            "subagent_turns": c_metrics["subagent_turns"] - b_metrics["subagent_turns"],
        }

    failed = [c["id"] for c in checks if not c["ok"]]
    keep = not failed
    if keep:
        reason = "keep: primary metric %s improved on dev with 95%% bootstrap evidence and heldout non-regression" % selected_metric
    else:
        reason = "revert: failed checks: " + ", ".join(failed)
        if selected_metric:
            reason += " (primary metric evidence: %s)" % selected_metric
    return {
        "keep": keep,
        "reason": reason,
        "deltas": deltas,
        "checks": checks,
    }
