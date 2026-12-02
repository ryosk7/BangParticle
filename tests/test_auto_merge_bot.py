"""auto_merge accepts a clean Claude GitHub App review on the head, and nothing weaker (#22)."""

from __future__ import annotations

from typing import Any

import pytest

from tools.auto_merge import bot_review_passes, evaluate

HEAD = "c" * 40
STARTED = "2026-12-02T15:18:13Z"
COMPLETED = "2026-12-02T15:20:02Z"
HEAD_DATE = "2026-12-02T15:00:00Z"


def _checks(review: str = "success") -> dict[str, Any]:
    return {
        "check_runs": [
            {"name": "verify", "conclusion": "success"},
            {
                "name": "review",
                "conclusion": review,
                "started_at": STARTED,
                "completed_at": COMPLETED,
            },
        ]
    }


def _bot(
    body: str = "## Code review\n\nNo issues found. Checked for bugs and CLAUDE.md compliance.",
    at: str = "2026-12-02T15:19:52Z",
    login: str = "claude[bot]",
    kind: str = "Bot",
    app: str | None = "claude",
) -> dict[str, Any]:
    return {
        "body": body,
        "created_at": at,
        "user": {"login": login, "type": kind},
        "performed_via_github_app": {"slug": app} if app else None,
    }


def _pr() -> dict[str, Any]:
    return {
        "state": "open",
        "draft": False,
        "mergeable": True,
        "base": {"ref": "main"},
        "head": {"sha": HEAD},
    }


FILES = [{"filename": "bangparticle/x.py", "status": "modified"}]


def test_clean_bot_review_on_head_run_is_accepted() -> None:
    assert bot_review_passes([_bot()], _checks())
    assert evaluate(_pr(), FILES, _checks(), [_bot()], HEAD_DATE) == []


@pytest.mark.parametrize(
    ("comments", "checks"),
    [
        ([], _checks()),
        ([_bot(body="## Code review\n\nFound 2 issues: ...")], _checks()),
        ([_bot(), _bot(body="## Code review\n\nFound 1 issue")], _checks()),
        ([_bot(at="2026-12-02T15:00:00Z")], _checks()),
        ([_bot(at="2026-12-02T16:00:00Z")], _checks()),
        ([_bot()], _checks(review="failure")),
        ([_bot()], {"check_runs": [{"name": "verify", "conclusion": "success"}]}),
        ([_bot(login="ryosk7", kind="User")], _checks()),
        ([_bot(login="other[bot]")], _checks()),
        ([_bot(kind="User")], _checks()),
        ([_bot(app=None)], _checks()),
        ([_bot(body="No issues found")], _checks()),
    ],
    ids=[
        "no-review",
        "issues-found",
        "clean-then-issues",
        "stale-before-run",
        "after-run",
        "review-check-failed",
        "review-check-missing",
        "author-account",
        "other-bot-login",
        "non-bot-type",
        "no-app-attribution",
        "no-review-header",
    ],
)
def test_anything_weaker_is_rejected(
    comments: list[dict[str, Any]], checks: dict[str, Any]
) -> None:
    assert not bot_review_passes(comments, checks)
    assert evaluate(_pr(), FILES, checks, comments, HEAD_DATE)


def test_bot_review_does_not_override_protected_paths() -> None:
    files = [*FILES, {"filename": "tools/auto_merge.py", "status": "modified"}]
    assert evaluate(_pr(), files, _checks(), [_bot()], HEAD_DATE)
