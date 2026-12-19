"""Shared agent configuration features."""

from __future__ import annotations

from dataclasses import dataclass

from ..context import Context


@dataclass(frozen=True, slots=True)
class SharedAgents:
    """Read-only host ``~/.agents`` directory."""

    name: str = "shared_agents"

    def apply(self, ctx: Context) -> None:
        ctx.bind(
            ctx.host.home / ".agents",
            ctx.home.sandbox_path / ".agents",
            mode="ro",
            optional=True,
        )
