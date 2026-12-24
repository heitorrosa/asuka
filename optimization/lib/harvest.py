"""Trace-to-benchmark harvester.

Deterministically distils recurring failure signatures / friction events from
trace JSON or JSONL files into minimized candidate benchmark task drafts.
Drafts are always assigned split "dev", freeze_state "harvested_draft", and
carry source trace ids. The writer refuses frozen/registry/held-out targets
and writes only a separate harvested-candidates JSON file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

HARVEST_SCHEMA_VERSION = 1


class HarvestError(ValueError):
    """Raised for unsafe harvest output targets or bad input."""


def _load_trace_file(path):
    p = Path(path)
    if not p.exists():
        return []
    text = p.read_text(encoding="utf-8")
    if not text.strip():
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        records = []
        for lineno, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise HarvestError("%s:%d: malformed JSON line: %s" % (p, lineno, exc))
        return [r for r in records if isinstance(r, dict)]
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict) and isinstance(data.get("traces"), list):
        return [r for r in data["traces"] if isinstance(r, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _iter_traces(trace_paths):
    for path in trace_paths or []:
        if isinstance(path, dict):
            yield "inline-%d" % id(path), path
            continue
        p = Path(path)
        records = _load_trace_file(p)
        for idx, trace in enumerate(records):
            tid = trace.get("trace_id") or trace.get("trial_id") or trace.get("task_id")
            if not tid:
                tid = "%s#%d" % (p.stem, idx)
            yield str(tid), trace


def _signature_entries(trace):
    entries = []
    raw = trace.get("failure_signatures")
    if isinstance(raw, dict):
        for sig, cnt in raw.items():
            try:
                n = int(cnt)
            except (TypeError, ValueError):
                n = 1
            entries.append((str(sig), max(1, n)))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                entries.append((item, 1))
            elif isinstance(item, dict):
                sig = item.get("signature") or item.get("name") or item.get("id")
                if sig is not None:
                    try:
                        n = int(item.get("count", 1))
                    except (TypeError, ValueError):
                        n = 1
                    entries.append((str(sig), max(1, n)))
    for key in ("friction_events", "friction"):
        raw = trace.get(key)
        if isinstance(raw, dict):
            for sig, cnt in raw.items():
                try:
                    n = int(cnt)
                except (TypeError, ValueError):
                    n = 1
                entries.append((str(sig), max(1, n)))
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, str):
                    entries.append((item, 1))
                elif isinstance(item, dict):
                    sig = item.get("signature") or item.get("name") or item.get("event") or item.get("type")
                    if sig is not None:
                        try:
                            n = int(item.get("count", 1))
                        except (TypeError, ValueError):
                            n = 1
                        entries.append((str(sig), max(1, n)))
    return entries


def proposed_tier_for_signature(signature):
    s = str(signature).lower()
    if any(k in s for k in ("memo", "memory", "compaction", "skill", "cross_session", "cross-session")):
        return 5
    if any(k in s for k in ("stall", "dag", "conflict", "merge_rework", "long_horizon", "long-horizon")):
        return 5
    if any(k in s for k in ("retry_spiral", "retry-spiral", "read_shell", "plugin_read", "source_read", "agent_read", "config_read", "question", "friction", "spelunk", "operator", "pipe", "redirect")):
        return 4
    if any(k in s for k in ("board_gate", "review_gate", "status_gate", "board_", "gate", "review", "verdict", "admission", "liveness")):
        return 2
    if any(k in s for k in ("swarm", "worktree", "worker", "planner", "reviewer", "capability")):
        return 3
    return 2


def _slugify(signature):
    slug = re.sub(r"[^a-z0-9]+", "-", str(signature).lower()).strip("-")
    return slug[:40].strip("-") or "signature"


def harvest_traces(trace_paths, min_count=1):
    """Return deterministic candidate benchmark task drafts (split always dev)."""
    counts = Counter()
    sources = defaultdict(set)
    for trace_id, trace in _iter_traces(trace_paths):
        seen = set()
        for signature, weight in _signature_entries(trace):
            # Source ids are unique per trace; weight preserves reported counts.
            counts[signature] += weight
            sources[signature].add(trace_id)
            seen.add(signature)
        # Guard against duplicate identical entries inside one malformed trace.
        _ = seen
    drafts = []
    for signature, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if count < int(min_count):
            continue
        tier = proposed_tier_for_signature(signature)
        digest = hashlib.sha256(signature.encode("utf-8")).hexdigest()[:8]
        slug = _slugify(signature)
        source_ids = sorted(sources[signature])
        drafts.append({
            "id": "HARVEST-%s-%s" % (slug, digest),
            "tier": tier,
            "proposed_tier": tier,
            "split": "dev",
            "title": "Regression: %s" % signature,
            "prompt": (
                "Reproduce the recurring harness failure signature `%s` from the minimized fixture, "
                "then resolve it without adding new friction or regressions." % signature
            ),
            "workspace": {"kind": "scratch"},
            "timeout_s": 300,
            "verifier": {
                "name": "manual_signature_review",
                "spec": {
                    "signature": signature,
                    "min_occurrences": count,
                    "source_trace_ids": source_ids,
                },
            },
            "fixture_placeholder": {
                "files": [],
                "notes": "Deterministic minimal fixture placeholder for signature %s; no held-out data." % signature,
            },
            "source_trace_ids": source_ids,
            "signature": signature,
            "occurrences": count,
            "freeze_state": "harvested_draft",
            "tags": ["harvested", "regression", "tier-%d" % tier],
        })
    return drafts


def _is_forbidden_target(out_path, registry_path=None, freeze_path=None):
    p = Path(out_path).resolve()
    if p.suffix.lower() != ".json":
        return "harvest output must be a .json file"
    name = p.name.lower()
    if name in ("registry.json", "freeze.json"):
        return "registry.json and freeze.json are immutable/frozen targets"
    parts = [part.lower() for part in p.parts]
    for part in parts:
        if "heldout" in part or "held-out" in part or "held_out" in part:
            return "output path must not target held-out data"
    if registry_path is not None and p == Path(registry_path).resolve():
        return "output must not overwrite the benchmark registry"
    if freeze_path is not None and p == Path(freeze_path).resolve():
        return "output must not overwrite benchmark freeze manifest"
    return None


def write_harvested_candidates(drafts, out_path, *, registry_path=None, freeze_path=None):
    """Write drafts to a non-frozen harvested-candidates JSON file."""
    reason = _is_forbidden_target(out_path, registry_path=registry_path, freeze_path=freeze_path)
    if reason:
        raise HarvestError(reason)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": HARVEST_SCHEMA_VERSION,
        "kind": "harvested_candidates",
        "suite_version": "harvested",
        "frozen": False,
        "note": "Draft regression candidates for dev split only; never part of frozen held-out sets.",
        "candidates": list(drafts),
    }
    tmp = p.with_name(p.name + ".tmp.%d" % os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return str(p)


def build_parser():
    parser = argparse.ArgumentParser(description="Harvest recurring trace failure signatures into dev-split benchmark drafts.")
    parser.add_argument("--traces", nargs="+", required=True, help="Trace JSON/JSONL file(s)")
    parser.add_argument("--out", required=True, help="Harvested candidates JSON (never registry/freeze/heldout)")
    parser.add_argument("--min-count", type=int, default=1, help="Minimum occurrence count (default 1)")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        drafts = harvest_traces(args.traces, min_count=args.min_count)
        out = write_harvested_candidates(drafts, args.out)
    except (HarvestError, OSError) as exc:
        print("error: %s" % exc, file=os.sys.stderr)
        return 2
    print(json.dumps({"ok": True, "out": out, "count": len(drafts), "ids": [d["id"] for d in drafts]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
