"""Security-oriented helper features."""

from __future__ import annotations

from pathlib import Path

from ..context import Context
from ..types import StrPath


class ReadOnlyPaths:
    """Remount selected paths (relative to ``ctx.host.cwd``) read-only."""

    __slots__ = ("name", "optional", "paths")

    def __init__(
        self,
        *paths: StrPath,
        optional: bool = True,
        name: str = "read_only_paths",
    ) -> None:
        self.paths: tuple[StrPath, ...] = paths
        self.optional: bool = optional
        self.name: str = name

    def apply(self, ctx: Context) -> None:
        for raw in self.paths:
            candidate = Path(raw)
            resolved = candidate if candidate.is_absolute() else ctx.host.cwd / candidate
            if self.optional and not resolved.exists():
                continue
            ctx.remount_ro(resolved)
