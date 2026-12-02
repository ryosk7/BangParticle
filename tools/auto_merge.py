"""The only merge path for agents: merge a PR iff every AGENTS.md condition holds.

Usage: python -m tools.auto_merge <pr-number> [--dry-run]

Conditions (all checked against GitHub for the current head commit):
1. PR is open, not draft, base is main, mergeable.
2. Check run `verify` concluded success on the head SHA.
3. Independent review PASS for the head, either:
   a. the Claude GitHub App (``claude[bot]``, type Bot, via app ``claude``) posted a
      ``## Code review`` comment saying "No issues found" during the ``review`` check run
      that succeeded on the head SHA (owner approval 2026-12-03, #22), or
   b. the latest comment starting with REVIEW_MARKER contains "VERDICT: PASS", was posted
      after the head commit, and names the head SHA.
4. No changed file is blocked by tools.agent_hooks.blocked (new tests/test_*.py allowed).
Agents cannot edit this file (tools/ is protected). Path 3a is posted by a separate GitHub
App identity; path 3b uses the author's account, so it proves process, not identity.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from typing import Any

from tools.agent_hooks import ROOT, is_protected, protected_patterns

REPO = "repos/ryosk7/BangParticle"
REVIEW_MARKER = "Independent agent review"
BOT_LOGIN = "claude[bot]"
BOT_APP = "claude"
BOT_HEADER = "## Code review"
BOT_CLEAN = "No issues found"
REVIEW_CHECK = "review"
_NEW_TEST = re.compile(r"^tests/test_[A-Za-z0-9_]+\.py$")


def gh(*args: str) -> Any:
    done = subprocess.run(("gh", "api", *args), capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"gh api {' '.join(args)} failed: {done.stderr.strip()}")
    return json.loads(done.stdout) if done.stdout.strip() else None


def file_blocked(entry: dict[str, Any], patterns: Sequence[str]) -> bool:
    name = str(entry.get("filename", ""))
    previous = entry.get("previous_filename")
    if isinstance(previous, str) and is_protected(previous, patterns):
        return True
    if not is_protected(name, patterns):
        return False
    return not (entry.get("status") == "added" and _NEW_TEST.match(name))


def review_passes(comments: Sequence[dict[str, Any]], head_sha: str, head_date: str) -> bool:
    reviews = [c for c in comments if str(c.get("body", "")).startswith(REVIEW_MARKER)]
    if not reviews:
        return False
    latest = reviews[-1]
    body = str(latest.get("body", ""))
    return (
        "VERDICT: PASS" in body
        and "VERDICT: FAIL" not in body
        and head_sha in body
        and str(latest.get("created_at", "")) >= head_date
    )


def _field(obj: dict[str, Any], key: str) -> dict[str, Any]:
    value = obj.get(key)
    return value if isinstance(value, dict) else {}  # type: ignore[return-value]


def bot_review_passes(comments: Sequence[dict[str, Any]], checks: dict[str, Any]) -> bool:
    """Claude GitHub App review posted during the successful head ``review`` check run."""
    runs = [r for r in checks.get("check_runs", []) if r.get("name") == REVIEW_CHECK]
    if len(runs) != 1 or runs[0].get("conclusion") != "success":
        return False
    started = str(runs[0].get("started_at") or "")
    completed = str(runs[0].get("completed_at") or "")
    if not started or not completed:
        return False
    bot = [
        c
        for c in comments
        if _field(c, "user").get("login") == BOT_LOGIN
        and _field(c, "user").get("type") == "Bot"
        and _field(c, "performed_via_github_app").get("slug") == BOT_APP
        and str(c.get("body", "")).startswith(BOT_HEADER)
    ]
    during = [c for c in bot if started <= str(c.get("created_at", "")) <= completed]
    return bool(during) and all(BOT_CLEAN in str(c.get("body", "")) for c in during)


def evaluate(
    pr: dict[str, Any],
    files: Sequence[dict[str, Any]],
    checks: dict[str, Any],
    comments: Sequence[dict[str, Any]],
    head_date: str,
) -> list[str]:
    problems: list[str] = []
    head = str(pr["head"]["sha"])
    if pr.get("state") != "open" or pr.get("draft"):
        problems.append("PR is not open and ready")
    if pr["base"]["ref"] != "main":
        problems.append("base is not main")
    if pr.get("mergeable") is not True:
        problems.append(f"not mergeable ({pr.get('mergeable_state')})")
    runs = [r for r in checks.get("check_runs", []) if r.get("name") == "verify"]
    if not runs or any(r.get("conclusion") != "success" for r in runs):
        problems.append("check `verify` is not success on head")
    if not (bot_review_passes(comments, checks) or review_passes(comments, head, head_date)):
        problems.append(f"no independent review PASS (claude[bot] or agent) for head {head[:12]}")
    patterns = protected_patterns(ROOT)
    blocked_files = [str(f["filename"]) for f in files if file_blocked(f, patterns)]
    if blocked_files:
        problems.append(f"protected paths changed: {', '.join(blocked_files)}")
    if len(files) >= 3000:
        problems.append("file list may be truncated")
    return problems


def main(argv: Sequence[str] = sys.argv[1:]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    pr: dict[str, Any] = gh(f"{REPO}/pulls/{args.pr}")
    head = str(pr["head"]["sha"])
    files: list[dict[str, Any]] = gh("--paginate", f"{REPO}/pulls/{args.pr}/files?per_page=100")
    checks: dict[str, Any] = gh(f"{REPO}/commits/{head}/check-runs")
    comments: list[dict[str, Any]] = gh(
        "--paginate", f"{REPO}/issues/{args.pr}/comments?per_page=100"
    )
    head_date = str(gh(f"{REPO}/commits/{head}")["commit"]["committer"]["date"])
    problems = evaluate(pr, files, checks, comments, head_date)
    if problems:
        print("NOT MERGED:\n- " + "\n- ".join(problems))
        return 1
    if args.dry_run:
        print(f"ELIGIBLE: PR #{args.pr} at {head[:12]}")
        return 0
    result = gh(
        "-X",
        "PUT",
        f"{REPO}/pulls/{args.pr}/merge",
        "-f",
        "merge_method=merge",
        "-f",
        f"sha={head}",
    )
    print(f"MERGED: PR #{args.pr} -> {result.get('sha')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
