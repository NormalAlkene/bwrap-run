"""Shared helpers for the unittest suite (umask-independent)."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from bwrap_run import Context, Home, HomeSpec, HostEnv, ProfileInfo

EXAMPLES_ROOT = Path(__file__).resolve().parents[1] / "examples"


def make_root(test: unittest.TestCase) -> Path:
    """Create a temporary root directory with mode 0755."""
    root = Path(tempfile.mkdtemp(prefix="bwrap-run-test-"))
    os.chmod(root, 0o755)
    test.addCleanup(shutil.rmtree, root, ignore_errors=True)
    return root


def make_dir(path: Path, mode: int = 0o755) -> Path:
    """Create ``path`` and all missing parents with explicit permissions."""
    missing: list[Path] = []
    current = path
    while not current.exists():
        missing.append(current)
        current = current.parent
    for directory in reversed(missing):
        directory.mkdir(exist_ok=True)
        os.chmod(directory, mode)
    return path


def write_text(path: Path, text: str, mode: int = 0o644) -> Path:
    """Write UTF-8 text to ``path`` with explicit 0755 parents and 0644 file mode."""
    make_dir(path.parent, mode=0o755)
    path.write_text(text, encoding="utf-8")
    os.chmod(path, mode)
    return path


def make_host(
    *,
    home: Path | str = "/host/home",
    cwd: Path | str = "/host/home/projects/demo",
    environ: Mapping[str, str] | None = None,
    config_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
) -> HostEnv:
    """Construct a deterministic :class:`HostEnv` for unit tests."""
    home_path = Path(home)
    return HostEnv(
        home=home_path,
        cwd=Path(cwd),
        uid=os.getuid(),
        gid=os.getgid(),
        user="alice",
        group="alice",
        shell="/bin/bash",
        environ=MappingProxyType(dict(environ) if environ is not None else {}),
        config_dir=Path(config_dir) if config_dir is not None else home_path / ".config" / "bwrap-run",
        data_dir=Path(data_dir) if data_dir is not None else home_path / ".local" / "share" / "bwrap-run",
    )


def make_profile(
    *,
    name: str = "demo",
    root: Path | str = "/host/home/.config/bwrap-run/profiles",
    default_home_dir: Path | str = "/host/home/.local/share/bwrap-run/homes/demo",
    invoked_as: str = "bwrap-run",
    command: tuple[str, ...] = ("/usr/bin/true",),
) -> ProfileInfo:
    return ProfileInfo(
        name=name,
        root=Path(root),
        default_home_dir=Path(default_home_dir),
        invoked_as=invoked_as,
        command=command,
    )


def make_context(
    *,
    host: HostEnv | None = None,
    profile: ProfileInfo | None = None,
    home: HomeSpec | None = None,
    pinned_home: HomeSpec | None = None,
) -> Context:
    resolved_host = host if host is not None else make_host()
    resolved_profile = profile if profile is not None else make_profile()
    ctx = Context(host=resolved_host, profile=resolved_profile, pinned_home=pinned_home)
    if home is not None and pinned_home is None:
        ctx.set_home(home)
    elif pinned_home is None:
        ctx.set_home(Home.tmpfs("/sandbox/home"))
    return ctx
