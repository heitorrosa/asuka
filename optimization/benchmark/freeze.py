#!/usr/bin/env python3
"""Freeze manifest for the benchmark registry (Tiers 1-4) and drift checks.

Usage:
    python3 optimization/benchmark/freeze.py --freeze-tiers 1-4
    python3 optimization/benchmark/freeze.py --verify

The manifest hashes only tasks whose tier is listed in frozen_tiers, plus the
fixture source, verifier source, frozen task definitions and prompt content.
Tier 5 task definitions remain draft and may change without breaking
``--verify`` until an Act II freeze includes them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
REGISTRY_PATH = BASE_DIR / "registry.json"
FIXTURES_PATH = BASE_DIR / "fixtures.py"
VERIFIER_PATH = BASE_DIR / "verifiers.py"
FREEZE_PATH = BASE_DIR / "freeze.json"
DEFAULT_FROZEN_TIERS = (1, 2, 3, 4)
HASH_FIELDS = ("task_sha256", "verifier_sha256", "fixtures_sha256", "prompt_sha256")


def canonical_bytes(obj) -> bytes:
    text = json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return text.encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_tiers(value) -> list[int]:
    """Parse '1-4', ['1-4'], '1,2,3,4' or [1, 2, 3, 4] into sorted ints."""
    if value is None:
        return list(DEFAULT_FROZEN_TIERS)
    tokens: list[str] = []
    if isinstance(value, (list, tuple)):
        for item in value:
            tokens.extend(str(item).split(","))
    else:
        tokens = str(value).split(",")
    out: set[int] = set()
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if "-" in token:
            lo_s, hi_s = token.split("-", 1)
            lo, hi = int(lo_s), int(hi_s)
            if lo > hi:
                raise ValueError(f"invalid tier range: {token!r}")
            out.update(range(lo, hi + 1))
        else:
            out.add(int(token))
    if not out:
        raise ValueError("no frozen tiers parsed")
    return sorted(out)


def load_registry(registry_path: str | Path = REGISTRY_PATH) -> dict:
    path = Path(registry_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise ValueError(f"invalid registry at {path}")
    if data.get("schema_version") != 1:
        raise ValueError(f"unsupported registry schema_version at {path}")
    return data


def prompt_parts(task: dict) -> list[str]:
    if isinstance(task.get("prompt"), str):
        return [task["prompt"]]
    parts: list[str] = []
    turns = task.get("turns")
    if isinstance(turns, list):
        for turn in turns:
            if isinstance(turn, dict) and isinstance(turn.get("prompt"), str):
                parts.append(turn["prompt"])
    return parts


def compute_hashes(
    frozen_tiers,
    *,
    registry_path: str | Path = REGISTRY_PATH,
    fixtures_path: str | Path = FIXTURES_PATH,
    verifier_path: str | Path = VERIFIER_PATH,
) -> dict:
    tiers = parse_tiers(frozen_tiers) if not isinstance(frozen_tiers, (list, tuple)) else sorted(int(t) for t in frozen_tiers)
    registry = load_registry(registry_path)
    frozen_tasks = sorted(
        (t for t in registry["tasks"] if isinstance(t, dict) and int(t.get("tier", -1)) in tiers),
        key=lambda t: str(t.get("id")),
    )
    prompts = [
        {"id": str(t.get("id")), "prompts": prompt_parts(t)} for t in frozen_tasks
    ]
    return {
        "task_sha256": sha256_hex(canonical_bytes(frozen_tasks)),
        "prompt_sha256": sha256_hex(canonical_bytes(prompts)),
        "fixtures_sha256": sha256_hex(Path(fixtures_path).read_bytes()),
        "verifier_sha256": sha256_hex(Path(verifier_path).read_bytes()),
    }


def write_freeze(
    frozen_tiers=DEFAULT_FROZEN_TIERS,
    *,
    registry_path: str | Path = REGISTRY_PATH,
    fixtures_path: str | Path = FIXTURES_PATH,
    verifier_path: str | Path = VERIFIER_PATH,
    freeze_path: str | Path = FREEZE_PATH,
    frozen_at: str | None = None,
) -> dict:
    tiers = parse_tiers(frozen_tiers) if not isinstance(frozen_tiers, (list, tuple)) else sorted(int(t) for t in frozen_tiers)
    registry = load_registry(registry_path)
    hashes = compute_hashes(
        tiers,
        registry_path=registry_path,
        fixtures_path=fixtures_path,
        verifier_path=verifier_path,
    )
    manifest = {
        "frozen_tiers": tiers,
        "suite_version": registry.get("suite_version", "v1"),
        "frozen_at": frozen_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    for key in HASH_FIELDS:
        manifest[key] = hashes[key]
    out = Path(freeze_path)
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def verify_freeze(
    *,
    registry_path: str | Path = REGISTRY_PATH,
    fixtures_path: str | Path = FIXTURES_PATH,
    verifier_path: str | Path = VERIFIER_PATH,
    freeze_path: str | Path = FREEZE_PATH,
) -> dict:
    """Return a report; report['ok'] is False on any drift in frozen tiers."""
    report: dict = {"ok": False, "errors": [], "frozen_tiers": [], "expected": {}, "actual": {}}
    path = Path(freeze_path)
    if not path.is_file():
        report["errors"].append(f"missing freeze manifest: {path}")
        return report
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        report["errors"].append(f"cannot parse freeze manifest: {type(exc).__name__}: {exc}")
        return report
    if not isinstance(manifest, dict):
        report["errors"].append("freeze manifest is not a JSON object")
        return report
    try:
        tiers = parse_tiers(manifest.get("frozen_tiers"))
    except Exception as exc:  # noqa: BLE001
        report["errors"].append(f"invalid frozen_tiers: {type(exc).__name__}: {exc}")
        return report
    report["frozen_tiers"] = tiers
    try:
        registry = load_registry(registry_path)
        actual = compute_hashes(
            tiers,
            registry_path=registry_path,
            fixtures_path=fixtures_path,
            verifier_path=verifier_path,
        )
    except Exception as exc:  # noqa: BLE001
        report["errors"].append(f"cannot compute hashes: {type(exc).__name__}: {exc}")
        return report
    report["actual"] = actual
    expected = {key: manifest.get(key) for key in HASH_FIELDS}
    report["expected"] = expected
    for key in HASH_FIELDS:
        if not isinstance(expected.get(key), str) or not expected.get(key):
            report["errors"].append(f"manifest missing {key}")
        elif expected[key] != actual[key]:
            report["errors"].append(
                f"{key} mismatch expected={expected[key]} actual={actual[key]}"
            )
    if manifest.get("suite_version") != registry.get("suite_version"):
        report["errors"].append(
            f"suite_version mismatch expected={manifest.get('suite_version')!r} "
            f"actual={registry.get('suite_version')!r}"
        )
    for task in registry.get("tasks", []):
        if not isinstance(task, dict):
            continue
        if int(task.get("tier", -1)) in tiers and task.get("freeze_state") != "frozen":
            report["errors"].append(
                f"task {task.get('id')} in frozen tier {task.get('tier')} has "
                f"freeze_state={task.get('freeze_state')!r}"
            )
    report["ok"] = not report["errors"]
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Freeze or verify benchmark registry tiers and source hashes."
    )
    parser.add_argument("--freeze-tiers", nargs="+", default=None,
                        help="tiers to freeze, e.g. 1-4 or 1 2 3 4")
    parser.add_argument("--verify", action="store_true",
                        help="verify existing freeze.json against registry/source")
    parser.add_argument("--registry", default=str(REGISTRY_PATH))
    parser.add_argument("--fixtures", default=str(FIXTURES_PATH))
    parser.add_argument("--verifier", default=str(VERIFIER_PATH))
    parser.add_argument("--freeze", default=str(FREEZE_PATH))
    parser.add_argument("--frozen-at", default=None, help="override UTC timestamp (tests)")
    args = parser.parse_args(argv)
    if args.verify and args.freeze_tiers:
        parser.error("use either --verify or --freeze-tiers, not both")
    if args.verify:
        report = verify_freeze(
            registry_path=args.registry,
            fixtures_path=args.fixtures,
            verifier_path=args.verifier,
            freeze_path=args.freeze,
        )
        if report["ok"]:
            print(
                "FREEZE OK tiers="
                + ",".join(str(t) for t in report["frozen_tiers"])
                + f" task_sha256={report['actual']['task_sha256']}"
            )
            return 0
        print("FREEZE DRIFT " + "; ".join(report["errors"]))
        return 1
    try:
        tiers = parse_tiers(args.freeze_tiers or list(DEFAULT_FROZEN_TIERS))
        if any(t > 4 for t in tiers):
            raise ValueError("only tiers 1-4 may be frozen now; tier 5 is draft until Act II")
        manifest = write_freeze(
            tiers,
            registry_path=args.registry,
            fixtures_path=args.fixtures,
            verifier_path=args.verifier,
            freeze_path=args.freeze,
            frozen_at=args.frozen_at,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"freeze failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
