"""Append-only JSONL experimental ledger with SHA-256 hash chain.

Each line is one JSON object. ``seq`` starts at 1 and increments by exactly 1;
``prev_sha256`` equals the previous line's ``sha256`` (genesis is 64 zeros);
``sha256`` is the SHA-256 of the canonical JSON of the entry without its
``sha256`` field (sorted keys, compact separators). Lines are only ever
appended; existing bytes are never rewritten. Duplicate/out-of-order seqs,
wrong prev links, malformed JSON, schema violations and conservative
secret-like values are rejected before anything is written.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re

GENESIS_SHA = "0" * 64

# Conservative secret-like patterns applied to string values before ledger
# writes. Keep matches non-reversible: errors name the pattern only.
SECRET_PATTERNS = [
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    (
        "assigned_secret",
        re.compile(
            r"(?i)\b(?:api[_-]?key|access[_-]?token|secret[_-]?key|auth[_-]?token|"
            r"private[_-]?key|password|passwd)\s*[:=]\s*['\"]?[A-Za-z0-9_\-./+]{12,}"
        ),
    ),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{20,}")),
    ("sk_token", re.compile(r"\b(?:sk|rk)-[A-Za-z0-9_-]{16,}\b")),
]

REQUIRED_FIELDS = (
    "iteration",
    "hypothesis",
    "target_files",
    "diff_sha256",
    "base_ref",
    "candidate_ref",
    "trials",
    "tier0",
    "tier1",
    "verdict",
    "reason",
    "commit_sha",
    "mission_ids",
)


class LedgerError(ValueError):
    """Raised for invalid, out-of-order, tampered or secret-like ledger data."""


def _utc_now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def find_secret_patterns(text):
    """Return names of conservative secret patterns found in *text*."""
    if not isinstance(text, str):
        text = str(text)
    return [name for name, pattern in SECRET_PATTERNS if pattern.search(text)]


def _walk_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            for s in _walk_strings(item):
                yield s
    elif isinstance(value, (list, tuple)):
        for item in value:
            for s in _walk_strings(item):
                yield s


def contains_secret(value):
    """Return secret pattern names found anywhere in nested values."""
    found = []
    for text in _walk_strings(value):
        for name in find_secret_patterns(text):
            if name not in found:
                found.append(name)
    return found


def _canonical_bytes(entry):
    body = {k: v for k, v in entry.items() if k != "sha256"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _entry_sha256(entry):
    return hashlib.sha256(_canonical_bytes(entry)).hexdigest()


def _validate_schema(entry):
    for field in REQUIRED_FIELDS:
        if field not in entry:
            raise LedgerError("missing required ledger field: %s" % field)
    if not isinstance(entry.get("phase"), str) and not isinstance(entry.get("act"), str):
        raise LedgerError("ledger entry requires phase or act")
    verdict = entry.get("verdict")
    if verdict not in ("keep", "revert"):
        raise LedgerError("verdict must be 'keep' or 'revert'")
    if not isinstance(entry.get("iteration"), int) or isinstance(entry.get("iteration"), bool):
        raise LedgerError("iteration must be an integer")
    if not isinstance(entry.get("target_files"), list):
        raise LedgerError("target_files must be a list")
    if not isinstance(entry.get("mission_ids"), list):
        raise LedgerError("mission_ids must be a list")
    if not isinstance(entry.get("tier0"), list):
        raise LedgerError("tier0 must be a list")
    if not isinstance(entry.get("trials"), dict):
        raise LedgerError("trials must be a dict")
    if not isinstance(entry.get("reason"), str):
        raise LedgerError("reason must be a string")
    if not isinstance(entry.get("hypothesis"), str):
        raise LedgerError("hypothesis must be a string")
    if not isinstance(entry.get("diff_sha256"), str) or not re.fullmatch(r"[0-9a-fA-F]{64}", entry["diff_sha256"]):
        raise LedgerError("diff_sha256 must be a 64-character hex sha256")
    for field in ("base_ref", "candidate_ref", "commit_sha"):
        if not isinstance(entry.get(field), str):
            raise LedgerError("%s must be a string" % field)
    secrets = contains_secret(entry)
    if secrets:
        raise LedgerError("secret-like value rejected in ledger entry: %s" % ", ".join(secrets))


def _read_last_entry(path):
    """Return the last entry in an existing ledger, or None if absent/empty."""
    if not os.path.exists(path):
        return None
    with open(path, "rb") as handle:
        data = handle.read()
    if not data.strip():
        return None
    if not data.endswith(b"\n"):
        raise LedgerError("ledger does not end with a newline; refusing append")
    lines = data.splitlines()
    last = lines[-1]
    try:
        entry = json.loads(last.decode("utf-8"))
    except Exception as exc:
        raise LedgerError("malformed last ledger entry: %s" % exc)
    if not isinstance(entry, dict) or "seq" not in entry or "sha256" not in entry:
        raise LedgerError("last ledger entry missing seq/sha256")
    return entry


def append_entry(path, entry):
    """Append *entry* to the hash-chained ledger; return {seq, sha256}."""
    path = os.fspath(path)
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    if not isinstance(entry, dict):
        raise LedgerError("ledger entry must be a dict")
    last = _read_last_entry(path)
    if last is not None:
        prev_sha = str(last.get("sha256", ""))
        expected_seq = int(last.get("seq", 0)) + 1
    else:
        prev_sha = GENESIS_SHA
        expected_seq = 1
    if "seq" in entry:
        if not isinstance(entry["seq"], int) or isinstance(entry["seq"], bool):
            raise LedgerError("seq must be an integer")
        if entry["seq"] != expected_seq:
            raise LedgerError(
                "out-of-order or duplicate seq: got %s, expected %s" % (entry["seq"], expected_seq)
            )
    if "prev_sha256" in entry:
        if entry["prev_sha256"] != prev_sha:
            raise LedgerError("prev_sha256 does not match ledger tail")
    record = dict(entry)
    record["seq"] = expected_seq
    record["prev_sha256"] = prev_sha
    record.setdefault("ts", _utc_now())
    record.pop("sha256", None)
    _validate_schema(record)
    try:
        json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise LedgerError("entry is not canonical JSON: %s" % exc)
    digest = _entry_sha256(record)
    record["sha256"] = digest
    line = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    data = line.encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, data)
        try:
            os.fsync(fd)
        except OSError:
            pass
    finally:
        os.close(fd)
    return {"seq": expected_seq, "sha256": digest}


def read_ledger(path):
    """Read entries in order. Missing file returns []; malformed raises."""
    path = os.fspath(path)
    if not os.path.exists(path):
        return []
    entries = []
    with open(path, "r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except Exception as exc:
                raise LedgerError("line %d: malformed JSON: %s" % (lineno, exc))
            if not isinstance(entry, dict):
                raise LedgerError("line %d: entry is not an object" % lineno)
            entries.append(entry)
    return entries


def verify_ledger(path):
    """Verify sequence, hash chain and schema. Return {ok,count,errors,...}."""
    path = os.fspath(path)
    errors = []
    if not os.path.exists(path):
        return {"ok": False, "count": 0, "errors": ["ledger file not found"], "last_sha256": None}
    entries = []
    with open(path, "r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except Exception as exc:
                errors.append("line %d: malformed JSON: %s" % (lineno, exc))
                continue
            if not isinstance(entry, dict):
                errors.append("line %d: entry is not an object" % lineno)
                continue
            entries.append((lineno, entry))
    prev = GENESIS_SHA
    last_sha = None
    expected_seq = 1
    for lineno, entry in entries:
        seq = entry.get("seq")
        if seq != expected_seq:
            errors.append("line %d: seq %r != expected %d" % (lineno, seq, expected_seq))
        if entry.get("prev_sha256") != prev:
            errors.append("line %d: prev_sha256 mismatch" % lineno)
        recomputed = _entry_sha256(entry)
        if entry.get("sha256") != recomputed:
            errors.append("line %d: sha256 mismatch (tampered or malformed)" % lineno)
        try:
            _validate_schema(entry)
        except LedgerError as exc:
            errors.append("line %d: %s" % (lineno, exc))
        prev = str(entry.get("sha256", ""))
        last_sha = prev
        expected_seq = (seq + 1) if isinstance(seq, int) and not isinstance(seq, bool) else expected_seq + 1
    return {
        "ok": not errors,
        "count": len(entries),
        "errors": errors,
        "last_sha256": last_sha,
    }
