"""Check the verifier itself, including negative cases."""

import re
import sys

from tools.verify import (
    CHECKS,
    HASHED_INPUTS,
    ROOT,
    TOOL_DISTRIBUTIONS,
    Result,
    accepted,
    environment,
    run_check,
)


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


def test_environment_records_exact_inputs_and_toolchain() -> None:
    env = environment()
    commit = env["commit"]
    assert commit is not None and re.fullmatch(r"[0-9a-f]{40}", commit)
    assert set(env["tools"]) == set(TOOL_DISTRIBUTIONS)
    assert all(version is not None for version in env["tools"].values())
    assert set(env["inputs_sha256"]) == set(HASHED_INPUTS)
    for digest in env["inputs_sha256"].values():
        assert digest is not None and re.fullmatch(r"[0-9a-f]{64}", digest)


def test_workflow_actions_are_pinned_to_commit_sha() -> None:
    workflows = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
    assert workflows
    for workflow in workflows:
        for line in workflow.read_text(encoding="utf-8").splitlines():
            match = re.match(r"\s*-?\s*uses:\s*(\S+)", line)
            if match and not match.group(1).startswith("./"):
                assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", match.group(1)), (
                    f"{workflow.name}: {match.group(1)} must be pinned to a full commit SHA"
                )
