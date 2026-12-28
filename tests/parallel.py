#!/usr/bin/env python3
"""Runs the Fire suite in parallel: one process per `test_*.py` module.

Usage, from any folder: python3 tests/parallel.py [-j N] [--dir FOLDER]

Each unit runs `python3 -m unittest discover -s <folder> -p <module>.py` at the repository root. The output of
each process is kept: it only appears at the end, in full, for the units that failed. The summary carries module, tests,
time, result and the total. Exits with 0 if every unit passed with at least one test and with 1 if any failed.

Skipped tests appear in the summary and in the total, but do not fail the unit (the serial suite also exits with 0).

Stdlib only."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
# The slowest go first, so the longest is not the last to start; the rest runs in alphabetical order.
SLOW = ("test_multiharness", "test_rounds", "test_step", "test_request")
RAN = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)
SKIPPED = re.compile(r"skipped=(\d+)")


@dataclass
class Unit:
    name: str
    command: list[str]
    tests: int = 0
    skipped: int = 0
    seconds: float = 0.0
    code: int | None = None
    output: str = ""

    @property
    def passed(self) -> bool:
        return self.code == 0 and self.tests > 0

    @property
    def outcome(self) -> str:
        if self.passed:
            return "OK" + (f" ({self.skipped} skipped)" if self.skipped else "")
        return "NO TESTS" if self.code == 0 else f"FAILED (rc {self.code})"


def plan(folder: Path) -> list[Unit]:
    units = [Unit(file.stem, [sys.executable, "-m", "unittest", "discover", "-s", str(folder),
                                       "-p", file.name]) for file in sorted(folder.glob("test_*.py"))]
    units.sort(key=lambda u: (SLOW.index(u.name) if u.name in SLOW else len(SLOW), u.name))
    return units


def execute(unit: Unit, processes: set, lock: threading.Lock, stop: threading.Event) -> Unit:
    start = time.monotonic()
    with lock:
        if stop.is_set():  # Ctrl-C in progress: `main` already killed the group and a new child would not receive the signal
            return unit
        process = subprocess.Popen(unit.command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, errors="replace")
        processes.add(process)
    unit.output = process.communicate()[0]
    unit.code = process.returncode
    unit.seconds = time.monotonic() - start
    found_counts = RAN.findall(unit.output)
    unit.tests = int(found_counts[-1]) if found_counts else 0
    unit.skipped = sum(int(n) for n in SKIPPED.findall(unit.output.rstrip().rsplit("\n", 1)[-1]))
    print(f"  {unit.outcome:<12} {unit.name} ({unit.tests} tests, {unit.seconds:.1f}s)",
          file=sys.stderr, flush=True)
    return unit


def summary(units: list[Unit], clock: float) -> str:
    width = max(len(u.name) for u in units)
    lines = [f"{'unit':<{width}}  {'tests':>6}  {'time':>8}  result"]
    for u in sorted(units, key=lambda u: u.name):
        lines.append(f"{u.name:<{width}}  {u.tests:>6}  {u.seconds:>7.1f}s  {u.outcome}")
    failures = [u for u in units if not u.passed]
    lines.append(f"\ntotal: {sum(u.tests for u in units)} tests in {len(units)} processes; "
                  f"{len(failures)} units failed; {sum(u.skipped for u in units)} tests skipped; "
                  f"clock {clock:.1f}s (sum of the processes {sum(u.seconds for u in units):.1f}s)")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Runs the Fire suite in parallel, one process per unit.")
    parser.add_argument("-j", type=int, default=8, help="simultaneous processes (default 8)")
    parser.add_argument("--dir", type=Path, default=TESTS_DIR, help="folder with the test_*.py files (default: this suite's)")
    args = parser.parse_args(argv)
    if args.j < 1:
        parser.error("-j must be at least 1")
    units = plan(args.dir.resolve())
    if not units:
        print(f"no test_*.py in {args.dir}", file=sys.stderr)
        return 1
    print(f"{len(units)} units, {args.j} in parallel", file=sys.stderr, flush=True)
    processes: set = set()
    lock = threading.Lock()
    stop = threading.Event()
    start = time.monotonic()
    pool = ThreadPoolExecutor(args.j)
    try:
        done_ones = list(pool.map(lambda u: execute(u, processes, lock, stop), units))
    except KeyboardInterrupt:
        with lock:
            stop.set()
            for process in processes:
                process.kill()
        pool.shutdown(wait=False, cancel_futures=True)
        return 130
    pool.shutdown()
    for unit in sorted(done_ones, key=lambda u: u.name):
        if not unit.passed:
            print(f"\n===== {unit.name}: {unit.outcome} =====\n{unit.output}")
    print(summary(done_ones, time.monotonic() - start))
    return 0 if all(u.passed for u in done_ones) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
