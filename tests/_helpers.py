"""Shared helpers for the unittest suite."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from bwrap_run.api import Context

EXAMPLES_ROOT = Path(__file__).resolve().parents[1] / "examples"


def make_context(
    *,
    sandbox_home: str = "/sandbox/home",
    host_bind_home: str | None = None,
    host_real_home: str = "/host/home",
) -> Context:
    return Context(
        sandbox_home_path=sandbox_home,
        host_bind_home_path=host_bind_home,
        host_real_home_path=host_real_home,
    )


def make_root(test: unittest.TestCase) -> Path:
    root = Path(tempfile.mkdtemp(prefix="bwrap-run-test-"))
    test.addCleanup(shutil.rmtree, root, ignore_errors=True)
    return root


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
