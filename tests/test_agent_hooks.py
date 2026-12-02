"""Agent hooks must block protected changes and bypasses, and allow ordinary work."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tools import agent_hooks as hooks

ROOT = Path(__file__).resolve().parents[1]


def _git(repo: Path, *args: str) -> None:
    subprocess.run(("git", *args), cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "CODEOWNERS").write_text("# owners\n/tests/ @o\n/AGENTS.md @o\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_existing.py").write_text("def test_x() -> None: ...\n")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("x = 1\n")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "-c", "user.email=a@b", "-c", "user.name=a", "add", ".")
    _git(tmp_path, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "init")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    return tmp_path


def _edit(path: str) -> dict[str, Any]:
    return {"tool_name": "Write", "tool_input": {"file_path": path}}


def _bash(command: str) -> dict[str, Any]:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def test_repository_codeowners_protects_policy_tests_ci_and_hooks() -> None:
    patterns = hooks.protected_patterns(ROOT)
    for path in (
        "AGENTS.md",
        ".github/CODEOWNERS",
        ".github/workflows/quality.yml",
        ".claude/settings.json",
        ".claude/agents/reviewer.md",
        "CLAUDE.md",
        "tools/agent_hooks.py",
        "tests/test_agent_hooks.py",
        "pyproject.toml",
        "uv.lock",
    ):
        assert hooks.is_protected(path, patterns), path
    assert not hooks.is_protected("bangparticle/particles.py", patterns)


def test_settings_wire_every_hook() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    commands = json.dumps(settings["hooks"])
    for name in hooks.CHECKS:
        assert f'agent_hooks.py\\" {name}' in commands, name


def test_missing_codeowners_fails_closed(tmp_path: Path) -> None:
    assert hooks.is_protected("anything.py", hooks.protected_patterns(tmp_path))


def test_edit_of_protected_path_is_blocked(repo: Path) -> None:
    assert hooks.check_edit(_edit(str(repo / "tests" / "t.py")), repo)
    assert hooks.check_edit(_edit(str(repo / "tests" / "conftest.py")), repo)
    assert hooks.check_edit(_edit(str(repo / "tests" / "test_existing.py")), repo)
    assert hooks.check_edit(_edit(str(repo / "tests" / "test_new.py")), repo) is None
    assert hooks.check_edit(_edit("AGENTS.md"), repo)
    assert hooks.check_edit(_edit(str(repo / ".github" / "CODEOWNERS")), repo)
    assert hooks.check_edit(_edit(str(repo / "pkg" / "a.py")), repo) is None
    assert hooks.check_edit(_edit("/tmp/scratch.py"), repo) is None


@pytest.mark.parametrize(
    "command",
    [
        "git commit --no-verify -m x",
        "git push --force origin feature",
        "git push -f origin feature",
        "git push origin +feature",
        "git push origin main",
        "git push origin HEAD:main",
        "git -c push.negotiate=true push --force origin feature",
        "git -C /some/dir push origin main",
        "gh api -X PUT repos/o/r/pulls/3/merge",
        "gh pr merge 3",
        "gh api -X PUT repos/o/r/pulls/3/merge -f sha=x",
    ],
)
def test_bypasses_are_blocked(repo: Path, command: str) -> None:
    assert hooks.check_bash(_bash(command), repo)


def test_commit_with_staged_protected_path_is_blocked(repo: Path) -> None:
    (repo / "tests" / "t.py").write_text("")
    _git(repo, "add", "tests/t.py")
    reason = hooks.check_bash(_bash("cd x && git add -A && git commit -m y"), repo)
    assert reason and "tests/t.py" in reason


def test_push_of_branch_touching_protected_path_is_blocked(repo: Path) -> None:
    _git(repo, "checkout", "-qb", "feature")
    (repo / "AGENTS.md").write_text("weakened\n")
    _git(repo, "add", "AGENTS.md")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "c")
    reason = hooks.check_bash(_bash("git push -u origin feature"), repo)
    assert reason and "AGENTS.md" in reason


def test_ordinary_work_is_allowed(repo: Path) -> None:
    (repo / "pkg" / "a.py").write_text("x = 2\n")
    _git(repo, "add", "pkg/a.py")
    assert hooks.check_bash(_bash("git commit -m ok"), repo) is None
    assert hooks.check_bash(_bash("git push -u origin feature"), repo) is None
    assert hooks.check_bash(_bash("uv run pytest -q"), repo) is None
    assert hooks.check_bash(_bash("git status"), repo) is None


def test_stop_allows_clean_tree_and_respects_reentry(repo: Path) -> None:
    assert hooks.check_stop({}, repo) is None
    (repo / "pkg" / "a.py").write_text("x = 3\n")
    assert hooks.check_stop({"stop_hook_active": True}, repo) is None


def test_stop_blocks_when_gates_cannot_pass(repo: Path) -> None:
    (repo / "pkg" / "a.py").write_text("x = 3\n")  # dirty; repo has no tools.verify
    assert hooks.check_stop({}, repo)


def test_cli_exit_codes(repo: Path) -> None:
    script = str(ROOT / "tools" / "agent_hooks.py")
    env = {"CLAUDE_PROJECT_DIR": str(repo), "PATH": "/usr/bin:/bin"}

    def run(arg: str, data: str) -> int:
        return subprocess.run(
            (sys.executable, script, arg), input=data, env=env, capture_output=True, text=True
        ).returncode

    assert run("pre-edit", json.dumps(_edit(str(repo / "tests" / "x.py")))) == 2
    assert run("pre-edit", json.dumps(_edit(str(repo / "tests" / "test_new.py")))) == 0
    assert run("pre-edit", json.dumps(_edit(str(repo / "pkg" / "a.py")))) == 0
    assert run("pre-bash", "not json") == 2
    assert run("unknown", "{}") == 2


def test_settings_deny_bypasses_and_claude_md_imports_contract() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    deny = settings["permissions"]["deny"]
    assert "Bash(git push --force:*)" in deny and "Bash(gh pr merge:*)" in deny
    allow = settings["permissions"]["allow"]
    assert not any("merge" in rule or "--force" in rule for rule in allow)
    assert (ROOT / "CLAUDE.md").read_text().startswith("@AGENTS.md")


def test_post_edit_ignores_non_python_and_outside_files(repo: Path) -> None:
    assert hooks.check_post_edit(_edit(str(repo / "README.md")), repo) is None
    assert hooks.check_post_edit(_edit("/tmp/elsewhere.py"), repo) is None


def test_new_test_files_may_be_committed_and_pushed_but_existing_ones_not(repo: Path) -> None:
    commit = ("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "c")
    _git(repo, "checkout", "-qb", "feature")
    (repo / "tests" / "test_new.py").write_text("def test_y() -> None: ...\n")
    _git(repo, "add", "tests/test_new.py")
    assert hooks.check_bash(_bash("git commit -m add"), repo) is None
    _git(repo, *commit)
    (repo / "tests" / "test_new.py").write_text("def test_y() -> None: assert True\n")
    _git(repo, "add", "tests/test_new.py")
    assert hooks.check_bash(_bash("git commit -m again"), repo) is None
    _git(repo, *commit)
    assert hooks.check_bash(_bash("git push -u origin feature"), repo) is None

    (repo / "tests" / "test_existing.py").write_text("")  # weakening an existing test
    _git(repo, "add", "tests/test_existing.py")
    assert hooks.check_bash(_bash("git commit -m weaken"), repo)
    _git(repo, "reset", "-q")
    _git(repo, "checkout", "-q", "--", "tests/test_existing.py")
    _git(repo, "rm", "-q", "tests/test_existing.py")
    assert hooks.check_bash(_bash("git commit -m delete"), repo)
    _git(repo, "reset", "-q", "--hard")
    _git(repo, "mv", "tests/test_existing.py", "tests/test_renamed.py")
    assert hooks.check_bash(_bash("git commit -m rename"), repo)
    _git(repo, "reset", "-q", "--hard")
    (repo / "tests" / "conftest.py").write_text("")
    _git(repo, "add", "tests/conftest.py")
    assert hooks.check_bash(_bash("git commit -m conftest"), repo)
