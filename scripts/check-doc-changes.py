#!/usr/bin/env python3
# Living Doc Change Proposal Check
# Usage: check-doc-changes.py [--dry-run] [base-ref]
#
# This script checks if documentation needs updating when behavior-changing
# code is modified. It prevents broad automated rewrites of unrelated docs.
import subprocess
import sys

BEHAVIOR_PATTERNS = ("src/*.ts", "commands/*.md", "skills/*/*.md")


def glob_match(path: str, pattern: str) -> bool:
    """Shell-style glob where * stays inside one path segment."""
    path_parts = path.split("/")
    pattern_parts = pattern.split("/")
    if len(path_parts) != len(pattern_parts):
        return False
    for part, pat in zip(path_parts, pattern_parts):
        if pat == "*":
            continue
        if "*" in pat:
            prefix, suffix = pat.split("*", 1)
            if not (part.startswith(prefix) and part.endswith(suffix)):
                return False
        elif part != pat:
            return False
    return True


def is_behavior_file(path: str) -> bool:
    return any(glob_match(path, pattern) for pattern in BEHAVIOR_PATTERNS)


def is_doc_update(path: str) -> bool:
    return (
        path == "README.md"
        or path == "INSTALL.md"
        or path.startswith("wiki/")
        or path.startswith("docs/")
    )


def main() -> int:
    dry_run = False
    base_ref = "HEAD~1"
    args = sys.argv[1:]
    if args and args[0] == "--dry-run":
        dry_run = True
        args = args[1:]
    if args:
        base_ref = args[0]

    print(f"Checking documentation changes against {base_ref}...")
    print("")

    try:
        result = subprocess.run(
            ["git", "diff", "--name-only", base_ref, "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        changed_files = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    except Exception:
        changed_files = []

    if not changed_files:
        print("No files changed.")
        return 0

    behavior_files = [path for path in changed_files if is_behavior_file(path)]

    if not behavior_files:
        print("No behavior-changing files modified. Documentation checks not required.")
        return 0

    print("Behavior-changing files modified:")
    for path in behavior_files:
        print(f"  - {path}")
    print("")

    doc_updates = any(is_doc_update(path) for path in changed_files)
    missing_docs = []
    if not doc_updates:
        for path in behavior_files:
            missing_docs.append(f"README.md, wiki/, docs/ or INSTALL.md (for {path} changes)")

    print("Documentation status:")
    if missing_docs:
        print("  MISSING updates for:")
        for doc in missing_docs:
            print(f"    - {doc}")
        print("")
        if dry_run:
            print("[DRY-RUN] Would fail CI - documentation updates required")
            return 0
        print("FAIL: Documentation updates required for behavior changes")
        return 1

    print("  All required documentation updates present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
