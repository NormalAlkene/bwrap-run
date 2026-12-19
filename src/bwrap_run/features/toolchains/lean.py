"""Lean (elan) toolchain feature."""

from __future__ import annotations

from dataclasses import dataclass

from ...context import Context
from ...types import BindMode


@dataclass(frozen=True, slots=True)
class Lean:
    """Mount ``~/.elan`` (default ``ro`` to prevent host binary poisoning) and expose ``bin``."""

    mode: BindMode = "ro"
    name: str = "lean"

    def apply(self, ctx: Context) -> None:
        host_elan = ctx.host.home / ".elan"
        target_elan = ctx.home.sandbox_path / ".elan"
        ctx.bind(host_elan, target_elan, mode=self.mode, optional=True)
        if (host_elan / "bin").is_dir():
            ctx.env.prepend("PATH", str(target_elan / "bin"), sep=":")
