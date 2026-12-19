"""Python packaging caches and configuration (pip and uv)."""

from __future__ import annotations

from dataclasses import dataclass

from ...context import Context
from ...types import BindMode


@dataclass(frozen=True, slots=True)
class Pip:
    """pip configuration (ro) and cache."""

    cache: BindMode = "ro"
    name: str = "pip"

    def apply(self, ctx: Context) -> None:
        host_home = ctx.host.home
        sandbox_home = ctx.home.sandbox_path

        ctx.bind(
            host_home / ".config" / "pip" / "pip.conf",
            sandbox_home / ".config" / "pip" / "pip.conf",
            mode="ro",
            optional=True,
        )
        ctx.bind(
            host_home / ".pip" / "pip.conf",
            sandbox_home / ".pip" / "pip.conf",
            mode="ro",
            optional=True,
        )
        ctx.bind(
            host_home / ".cache" / "pip",
            sandbox_home / ".cache" / "pip",
            mode=self.cache,
            optional=True,
        )


@dataclass(frozen=True, slots=True)
class Uv:
    """uv configuration (ro) and cache."""

    cache: BindMode = "ro"
    name: str = "uv"

    def apply(self, ctx: Context) -> None:
        host_home = ctx.host.home
        sandbox_home = ctx.home.sandbox_path

        ctx.bind(
            host_home / ".config" / "uv",
            sandbox_home / ".config" / "uv",
            mode="ro",
            optional=True,
        )
        ctx.bind(
            host_home / ".cache" / "uv",
            sandbox_home / ".cache" / "uv",
            mode=self.cache,
            optional=True,
        )
