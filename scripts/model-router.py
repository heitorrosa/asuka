#!/usr/bin/env python3
# Autoresearch model router
# Usage: model-router.py [configPath] [taskType] [complexity]
import json
import os
import sys


def main() -> int:
    config_path = sys.argv[1] if len(sys.argv) > 1 else "config/model-routing.json"
    task_type = sys.argv[2] if len(sys.argv) > 2 else "research"
    complexity = sys.argv[3] if len(sys.argv) > 3 else "simple"

    if not os.path.isfile(config_path):
        print("opencode-zen/big-pickle")
        return 0

    try:
        with open(config_path, encoding="utf-8") as config_file:
            config = json.load(config_file)
        routing = config.get("routing", {}).get(task_type, {})
        tiers = routing.get("tiers", {})

        if complexity in ("complex", "hard", "critical"):
            tier_order = ["paid", "free", "fallback"]
        else:
            tier_order = ["free", "paid", "fallback"]

        for tier_name in tier_order:
            tier = tiers.get(tier_name, [])
            if tier:
                print(tier[0])
                return 0

        print("kimi-k2.6")
    except Exception:
        print("kimi-k2.6")
    return 0


if __name__ == "__main__":
    sys.exit(main())
