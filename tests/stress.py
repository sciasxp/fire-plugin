#!/usr/bin/env python3
"""Offline CLI to run and compare Fire multiharness scenarios."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from .harness.metrics import compare, compute, render
    from .harness.runner import run
except ImportError:  # direct execution through `python tests/stress.py`
    from harness.metrics import compare, compute, render
    from harness.runner import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    execute = sub.add_parser("run", help="runs a JSON scenario with the deterministic adapter")
    execute.add_argument("scenario", type=Path)
    execute.add_argument("--out", type=Path, required=True)
    execute.add_argument("--adapter", choices=("fake",), default="fake")
    compare_cmd = sub.add_parser("compare", help="compares JSON metrics with a baseline")
    compare_cmd.add_argument("current", type=Path)
    compare_cmd.add_argument("baseline", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        scenario = json.loads(args.scenario.read_text())
        result = run(scenario, args.out, adapter=args.adapter)
        metrics = compute([result])
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
        (args.out / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1))
        (args.out / "report.md").write_text(render(metrics))
        print(json.dumps(result, ensure_ascii=False))
        return 1 if result.get("findings") else 0
    current = json.loads(args.current.read_text())
    baseline = json.loads(args.baseline.read_text())
    outcome = compare(current, baseline)
    print(json.dumps(outcome, ensure_ascii=False, indent=1))
    return 0 if outcome["same"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
