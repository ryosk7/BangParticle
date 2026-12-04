"""Identify the exact code and inputs that produced a runtime record.

Owned by the product package so runtime evidence (for example `bangparticle.probe`) does not
depend on the acceptance tooling in `tools/`. `tools.verify` keeps its own copy on purpose:
acceptance evidence must not be computed by candidate-controlled code.
"""

from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parents[1]
HASHED_INPUTS = ("pyproject.toml", "uv.lock", ".python-version")


class Provenance(TypedDict):
    commit: str | None
    dirty: bool | None
    python: str
    platform: str
    inputs_sha256: dict[str, str | None]


def _git(*args: str) -> str | None:
    try:
        completed = subprocess.run(
            ("git", *args), cwd=ROOT, capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def _sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def provenance() -> Provenance:
    """Unknown values are recorded as None rather than guessed."""
    status = _git("status", "--porcelain")
    return {
        "commit": _git("rev-parse", "HEAD"),
        "dirty": None if status is None else bool(status),
        "python": sys.version,
        "platform": platform.platform(),
        "inputs_sha256": {name: _sha256(ROOT / name) for name in HASHED_INPUTS},
    }
