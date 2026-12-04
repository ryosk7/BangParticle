"""Structural module boundaries."""

from __future__ import annotations

import ast
from pathlib import Path

from bangparticle import provenance

PACKAGE = Path(__file__).resolve().parents[1] / "bangparticle"


def _imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_product_package_does_not_import_tooling() -> None:
    # Product code must run without the acceptance/dev tooling and must not reach into it.
    offenders = sorted(
        str(path.relative_to(PACKAGE.parent))
        for path in PACKAGE.rglob("*.py")
        if {"tools", "tests"} & _imported_roots(path)
    )
    assert offenders == []


def test_provenance_records_checkout() -> None:
    record = provenance.provenance()
    assert set(record) == {"commit", "dirty", "python", "platform", "inputs_sha256"}
    assert set(record["inputs_sha256"]) == set(provenance.HASHED_INPUTS)
    assert all(digest is not None for digest in record["inputs_sha256"].values())
