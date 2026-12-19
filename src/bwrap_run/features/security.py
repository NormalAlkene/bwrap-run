"""Security-oriented helper features."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..context import Context
from ..types import StrPath


@dataclass(frozen=True, slots=True)
class ReadOnlyPaths:
    """Remount selected paths (relative to ``ctx.host.cwd``) read-only."""

    paths: tuple[StrPath, ...]
    optional: bool = True
    name: str = "read_only_paths"

    def apply(self, ctx: Context) -> None:
        for raw in self.paths:
            candidate = Path(raw)
            resolved = candidate if candidate.is_absolute() else ctx.host.cwd / candidate
            if self.optional and not resolved.exists():
                continue
            ctx.remount_ro(resolved)
