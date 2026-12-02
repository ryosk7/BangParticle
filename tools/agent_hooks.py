"""Claude Code hooks that enforce AGENTS.md mechanically (stdlib only).

Wired in .claude/settings.json. Each subcommand reads the hook JSON on stdin and exits 0
(allow) or 2 (block; stderr is shown to the agent). These are local guard rails for the
agent; CI and repository rules remain the authoritative enforcement.

  pre-edit   Block Edit/Write/NotebookEdit to protected paths (.github/CODEOWNERS), except
             new test files: tests/test_*.py absent from origin/main may be added (owner
             decision 2026-12-02); existing tests are never modified or deleted.
  pre-bash   Block git commit/push that includes protected paths, check bypasses
             (--no-verify), force pushes, direct pushes to main, and PR merges via API.
  post-edit  Format an edited Python file with ruff and report remaining lint errors at once,
             so failures surface per edit instead of at the final gate.
  stop       Refuse to finish while the change is unverified: run tools.verify and block
             on any non-PASS result.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[1])
CODEOWNERS = ".github/CODEOWNERS"
DEFAULT_BRANCH = "main"
BLOCK = 2


def protected_patterns(root: Path = ROOT) -> list[str]:
    """CODEOWNERS paths (leading '/' stripped). Missing file protects everything."""
    try:
        text = (root / CODEOWNERS).read_text()
    except OSError:
        return [""]
    patterns = [CODEOWNERS]
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            patterns.append(line.split()[0].lstrip("/"))
    return patterns


def is_protected(path: str, patterns: Sequence[str]) -> bool:
    rel = path.replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    for pattern in patterns:
        if pattern == "":
            return True
        if pattern.endswith("/"):
            if rel.startswith(pattern) or rel == pattern.rstrip("/"):
                return True
        elif rel == pattern:
            return True
    return False


def _relative(file_path: str, root: Path = ROOT) -> str | None:
    """Repository-relative path, or None when outside the repository."""
    path = Path(file_path)
    if not path.is_absolute():
        path = root / path
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def _git(*args: str, root: Path = ROOT) -> list[str] | None:
    try:
        done = subprocess.run(
            ("git", *args), cwd=root, capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return [line for line in done.stdout.splitlines() if line]


_NEW_TEST = re.compile(r"^tests/test_[A-Za-z0-9_]+\.py$")


def _on_default_branch(rel: str, root: Path) -> bool | None:
    """True if the path exists on origin/main; None if git cannot tell (treated as True)."""
    try:
        done = subprocess.run(
            ("git", "cat-file", "-e", f"origin/{DEFAULT_BRANCH}:{rel}"),
            cwd=root,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode == 0:
        return True
    verify = _git("rev-parse", "--verify", "--quiet", f"origin/{DEFAULT_BRANCH}", root=root)
    return None if verify is None else False


def blocked(rel: str, patterns: Sequence[str], root: Path = ROOT) -> bool:
    """Protected, unless it is a new test file that does not exist on origin/main."""
    if not is_protected(rel, patterns):
        return False
    if _NEW_TEST.match(rel):
        return _on_default_branch(rel, root) is not False
    return True


def check_edit(payload: dict[str, Any], root: Path = ROOT) -> str | None:
    tool_input: dict[str, Any] = payload.get("tool_input") or {}
    target = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(target, str):
        return None
    rel = _relative(target, root)
    if rel is not None and blocked(rel, protected_patterns(root), root):
        return (
            f"BLOCKED: {rel} is a protected path ({CODEOWNERS}). Agents never change "
            "acceptance policy, existing tests, CI or tooling (new tests/test_*.py files are "
            "allowed). Open or update a `needs-human` issue instead (AGENTS.md)."
        )
    return None


_MERGE_API = re.compile(r"/pulls/\d+/merge\b|/ccr/auto_merge\b")


def _segments(command: str) -> list[list[str]]:
    parts: list[list[str]] = []
    for chunk in re.split(r"&&|\|\||;|\||\n", command):
        try:
            words = shlex.split(chunk)
        except ValueError:
            words = chunk.split()
        if words:
            parts.append(words)
    return parts


_GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}


def _subcommand(args: Sequence[str]) -> str | None:
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in _GIT_VALUE_OPTIONS:
            skip = True
        elif not arg.startswith("-"):
            return arg
    return None


def check_bash(payload: dict[str, Any], root: Path = ROOT) -> str | None:
    tool_input: dict[str, Any] = payload.get("tool_input") or {}
    command = tool_input.get("command")
    if not isinstance(command, str):
        return None
    if "--no-verify" in command:
        return "BLOCKED: --no-verify bypasses checks (AGENTS.md: never bypass checks)."
    if _MERGE_API.search(command) or re.search(r"\bgh\s+pr\s+merge\b", command):
        return (
            "BLOCKED: do not merge directly. Use `python -m tools.auto_merge <pr>`, which "
            "merges only when CI, independent review and protected-path checks all pass."
        )
    patterns = protected_patterns(root)
    for words in _segments(command):
        if "git" not in words:
            continue
        rest = words[words.index("git") + 1 :]
        sub = _subcommand(rest)
        if sub == "push":
            args = rest[rest.index("push") + 1 :]
            if any(a in ("-f", "--force", "--force-with-lease") or a.startswith("+") for a in args):
                return "BLOCKED: force push rewrites shared history."
            targets = [a.split(":")[-1] for a in args if not a.startswith("-")][1:]
            if any(t in (DEFAULT_BRANCH, f"refs/heads/{DEFAULT_BRANCH}") for t in targets):
                return f"BLOCKED: direct push to {DEFAULT_BRANCH}; use a pull request."
            changed = _git(
                "diff", "--name-only", "--no-renames", f"origin/{DEFAULT_BRANCH}...HEAD", root=root
            )
        elif sub == "commit":
            staged = _git("diff", "--name-only", "--no-renames", "--cached", root=root) or []
            changed = staged
            if "-a" in rest or "--all" in rest:
                changed = staged + (_git("diff", "--name-only", "--no-renames", root=root) or [])
        else:
            continue
        if changed is None:
            return f"BLOCKED: cannot determine changed files for git {sub}; refusing."
        hits = sorted({p for p in changed if blocked(p, patterns, root)})
        if hits:
            return (
                f"BLOCKED: git {sub} includes protected paths: {', '.join(hits)}. "
                "Open a `needs-human` issue instead."
            )
    return None


def check_stop(payload: dict[str, Any], root: Path = ROOT) -> str | None:
    if payload.get("stop_hook_active"):
        return None  # already blocked once; let the agent report FAIL honestly
    dirty = _git("status", "--porcelain", root=root)
    ahead = _git("rev-list", f"origin/{DEFAULT_BRANCH}..HEAD", root=root)
    if dirty == [] and ahead == []:
        return None
    try:
        done = subprocess.run(
            ("uv", "run", "--locked", "python", "-m", "tools.verify"),
            cwd=root,
            capture_output=True,
            text=True,
            timeout=900,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"BLOCKED: mandatory gates NOT RUN ({exc}). Run tools.verify before finishing."
    if done.returncode != 0:
        tail = (done.stdout + done.stderr)[-3000:]
        return (
            "BLOCKED: mandatory gates did not all PASS. Fix the cause (never weaken tests or "
            f"tolerances), or report the change as Failed.\n{tail}"
        )
    return None


def check_post_edit(payload: dict[str, Any], root: Path = ROOT) -> str | None:
    tool_input: dict[str, Any] = payload.get("tool_input") or {}
    target = tool_input.get("file_path")
    if not isinstance(target, str) or not target.endswith(".py"):
        return None
    rel = _relative(target, root)
    if rel is None:
        return None
    try:
        subprocess.run(
            ("uv", "run", "--locked", "ruff", "format", "--quiet", rel),
            cwd=root,
            capture_output=True,
            timeout=60,
            check=False,
        )
        lint = subprocess.run(
            ("uv", "run", "--locked", "ruff", "check", "--fix", "--quiet", rel),
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"ruff NOT RUN on {rel}: {exc}"
    if lint.returncode != 0:
        return f"ruff found problems in {rel}; fix now:\n{(lint.stdout + lint.stderr)[-2000:]}"
    return None


CHECKS = {
    "pre-edit": check_edit,
    "pre-bash": check_bash,
    "post-edit": check_post_edit,
    "stop": check_stop,
}


def main(argv: Sequence[str] = sys.argv[1:]) -> int:
    if len(argv) != 1 or argv[0] not in CHECKS:
        print(f"usage: agent_hooks.py {{{'|'.join(CHECKS)}}}", file=sys.stderr)
        return BLOCK
    try:
        payload: dict[str, Any] = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        print("BLOCKED: unreadable hook input; failing closed.", file=sys.stderr)
        return BLOCK
    reason = CHECKS[argv[0]](payload)
    if reason:
        print(reason, file=sys.stderr)
        return BLOCK
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
