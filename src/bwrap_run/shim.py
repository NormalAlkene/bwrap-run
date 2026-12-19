"""Symlink shim management and recursion-safe executable resolution."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .config import AppConfig
from .errors import LaunchError


@dataclass(frozen=True, slots=True)
class ShimSyncResult:
    """Summary of changes performed by :func:`sync_shims`."""

    created: tuple[str, ...]
    updated: tuple[str, ...]
    removed: tuple[str, ...]
    unchanged: tuple[str, ...]


def resolve_real_executable(
    name: str,
    *,
    shims_dir: Path,
    path_env: str,
    self_executable: Path | None = None,
) -> Path:
    """Find the real executable for ``name`` in ``path_env``, skipping ``shims_dir``."""
    shims_resolved = shims_dir.resolve() if shims_dir.exists() else shims_dir
    self_resolved = (
        self_executable.resolve()
        if self_executable is not None and self_executable.exists()
        else None
    )

    for entry in path_env.split(os.pathsep):
        if not entry:
            continue
        directory = Path(entry)
        try:
            dir_resolved = directory.resolve()
        except OSError:
            continue
        if dir_resolved == shims_resolved:
            continue
        candidate = directory / name
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            continue
        if self_resolved is not None:
            try:
                if candidate.resolve() == self_resolved:
                    continue
            except OSError:
                continue
        return candidate

    raise LaunchError(
        f"cannot find real executable {name!r} on PATH (excluding {shims_dir})"
    )


def sync_shims(
    config: AppConfig,
    *,
    shims_dir: Path,
    target_executable: Path,
) -> ShimSyncResult:
    """Synchronize symlinks in ``shims_dir`` to match ``config.shims``."""
    target = target_executable.resolve()
    shims_dir.mkdir(parents=True, exist_ok=True)

    created: list[str] = []
    updated: list[str] = []
    removed: list[str] = []
    unchanged: list[str] = []

    desired = set(config.shims.keys())

    for name in sorted(desired):
        link = shims_dir / name
        if link.is_symlink():
            try:
                current = link.resolve()
            except OSError:
                current = None
            if current == target:
                unchanged.append(name)
                continue
            link.unlink()
            link.symlink_to(target)
            updated.append(name)
        elif link.exists():
            # Never clobber a non-symlink file placed manually by the user.
            continue
        else:
            link.symlink_to(target)
            created.append(name)

    for entry in sorted(shims_dir.iterdir(), key=lambda p: p.name):
        if entry.name in desired or not entry.is_symlink():
            continue
        try:
            points_to_us = entry.resolve() == target
        except OSError:
            points_to_us = False
        if points_to_us:
            entry.unlink()
            removed.append(entry.name)

    return ShimSyncResult(
        created=tuple(created),
        updated=tuple(updated),
        removed=tuple(removed),
        unchanged=tuple(unchanged),
    )


def list_shims(shims_dir: Path) -> tuple[tuple[str, Path], ...]:
    """Return installed symlinks in ``shims_dir`` as ``(name, target)`` pairs."""
    if not shims_dir.is_dir():
        return ()
    entries: list[tuple[str, Path]] = []
    for entry in sorted(shims_dir.iterdir(), key=lambda p: p.name):
        if entry.is_symlink():
            entries.append((entry.name, Path(os.readlink(entry))))
    return tuple(entries)
