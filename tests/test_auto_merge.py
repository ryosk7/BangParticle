"""tools.auto_merge must merge only when every AGENTS.md condition holds."""

from __future__ import annotations

from typing import Any

import pytest

from tools.agent_hooks import ROOT, protected_patterns
from tools.auto_merge import REVIEW_MARKER, evaluate, file_blocked

HEAD = "a" * 40
HEAD_DATE = "2026-12-02T10:00:00Z"


def _pr(**overrides: Any) -> dict[str, Any]:
    pr: dict[str, Any] = {
        "state": "open",
        "draft": False,
        "mergeable": True,
        "mergeable_state": "clean",
        "base": {"ref": "main"},
        "head": {"sha": HEAD},
    }
    pr.update(overrides)
    return pr


def _checks(conclusion: str = "success") -> dict[str, Any]:
    return {"check_runs": [{"name": "verify", "conclusion": conclusion}]}


def _review(
    verdict: str = "PASS", sha: str = HEAD, at: str = "2026-12-02T11:00:00Z"
) -> dict[str, Any]:
    return {"body": f"{REVIEW_MARKER} for {sha}\nVERDICT: {verdict}", "created_at": at}


FILES = [{"filename": "bangparticle/x.py", "status": "modified"}]


def test_all_conditions_met_is_eligible() -> None:
    assert evaluate(_pr(), FILES, _checks(), [_review()], HEAD_DATE) == []


@pytest.mark.parametrize(
    ("pr", "checks", "comments"),
    [
        (_pr(draft=True), _checks(), [_review()]),
        (_pr(state="closed"), _checks(), [_review()]),
        (_pr(base={"ref": "dev"}), _checks(), [_review()]),
        (_pr(mergeable=None), _checks(), [_review()]),
        (_pr(), _checks("failure"), [_review()]),
        (_pr(), {"check_runs": []}, [_review()]),
        (_pr(), _checks(), []),
        (_pr(), _checks(), [_review("FAIL")]),
        (_pr(), _checks(), [_review(sha="b" * 40)]),
        (_pr(), _checks(), [_review(at="2026-12-02T09:00:00Z")]),
        (_pr(), _checks(), [_review(), _review("FAIL")]),
    ],
)
def test_any_missing_condition_blocks(
    pr: dict[str, Any], checks: dict[str, Any], comments: list[dict[str, Any]]
) -> None:
    assert evaluate(pr, FILES, checks, comments, HEAD_DATE)


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ({"filename": "bangparticle/x.py", "status": "modified"}, False),
        ({"filename": "tests/test_new.py", "status": "added"}, False),
        ({"filename": "tests/test_old.py", "status": "modified"}, True),
        ({"filename": "tests/test_old.py", "status": "removed"}, True),
        ({"filename": "tests/conftest.py", "status": "added"}, True),
        ({"filename": "tools/auto_merge.py", "status": "modified"}, True),
        ({"filename": "AGENTS.md", "status": "modified"}, True),
        ({"filename": "x.py", "status": "renamed", "previous_filename": "tests/test_a.py"}, True),
    ],
)
def test_protected_files_block_merge(entry: dict[str, Any], expected: bool) -> None:
    assert file_blocked(entry, protected_patterns(ROOT)) is expected


def test_protected_file_in_pr_blocks_merge() -> None:
    files = [*FILES, {"filename": ".github/workflows/quality.yml", "status": "modified"}]
    assert evaluate(_pr(), files, _checks(), [_review()], HEAD_DATE)
