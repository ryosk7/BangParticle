"""Run the initial mandatory checks and record reproducible timing evidence."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("lint", ("ruff", "check", ".")),
    ("format", ("ruff", "format", "--check", ".")),
    ("types", ("pyright",)),
    ("tests", (sys.executable, "-m", "pytest", "-q")),
)


@dataclass(frozen=True)
class Result:
    name: str
    command: tuple[str, ...]
    status: str
    seconds: float
    output: str


def run_check(name: str, command: tuple[str, ...], timeout: float = 300) -> Result:
    start = time.monotonic()
    try:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
        status = "PASS" if completed.returncode == 0 else "FAIL"
        output = completed.stdout + completed.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        status = "FAIL"
        output = str(exc)
    return Result(name, command, status, time.monotonic() - start, output)


def run_all(jobs: int) -> tuple[Result, ...]:
    if jobs < 1:
        raise ValueError("jobs must be positive")
    with ThreadPoolExecutor(max_workers=min(jobs, len(CHECKS))) as pool:
        futures = [pool.submit(run_check, name, command) for name, command in CHECKS]
        return tuple(future.result() for future in futures)


def accepted(results: tuple[Result, ...]) -> bool:
    expected = {name for name, _ in CHECKS}
    return (
        len(results) == len(expected)
        and {result.name for result in results} == expected
        and all(result.status == "PASS" for result in results)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    start = time.monotonic()
    results = run_all(args.jobs)
    passed = accepted(results)
    evidence = {
        "schema_version": 1,
        "commit": os.environ.get("GITHUB_SHA"),
        "jobs": args.jobs,
        "wall_seconds": time.monotonic() - start,
        "checks": [asdict(result) for result in results],
        "accepted": passed,
    }
    directory = ROOT / ".verification"
    directory.mkdir(exist_ok=True)
    temporary = directory / "results.tmp"
    temporary.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    temporary.replace(directory / "results.json")
    for result in results:
        print(f"{result.name}: {result.status} ({result.seconds:.3f}s)")
        if result.output:
            print(result.output)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
