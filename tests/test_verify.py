"""Check the verifier itself, including negative cases."""

import sys

from tools.verify import CHECKS, Result, accepted, run_check


def test_command_success() -> None:
    assert run_check("example", (sys.executable, "-c", "pass")).status == "PASS"


def test_command_failure() -> None:
    assert run_check("example", (sys.executable, "-c", "raise SystemExit(7)")).status == "FAIL"


def test_command_missing() -> None:
    assert run_check("example", ("bangparticle-nonexistent-command-unique",)).status == "FAIL"


def test_timeout() -> None:
    result = run_check("example", (sys.executable, "-c", "import time; time.sleep(2)"), 0.05)
    assert result.status == "FAIL"


def test_gate_rejects_missing_duplicate_and_failed_results() -> None:
    results = tuple(Result(name, command, "PASS", 0.0, "") for name, command in CHECKS)
    assert accepted(results)
    assert not accepted(())
    assert not accepted(results[:-1])
    assert not accepted(results[:-1] + (results[0],))
    failed = Result(results[0].name, results[0].command, "FAIL", 0.0, "")
    assert not accepted((failed,) + results[1:])
