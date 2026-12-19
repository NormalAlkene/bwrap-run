"""Rust toolchain and cargo caches."""

from __future__ import annotations

from dataclasses import dataclass

from ...context import Context
from ...types import BindMode


@dataclass(frozen=True, slots=True)
class Rust:
    """Rustup toolchain, cargo binaries/config (ro), and cargo caches."""

    cache: BindMode = "ro"
    name: str = "rust"

    def apply(self, ctx: Context) -> None:
        host_home = ctx.host.home
        sandbox_home = ctx.home.sandbox_path

        ctx.bind(host_home / ".rustup", sandbox_home / ".rustup", mode="ro", optional=True)

        cargo_bin = host_home / ".cargo" / "bin"
        if cargo_bin.is_dir():
            target_bin = sandbox_home / ".cargo" / "bin"
            ctx.bind(cargo_bin, target_bin, mode="ro")
            ctx.env.prepend("PATH", str(target_bin), sep=":")

        ctx.bind(
            host_home / ".cargo" / "config.toml",
            sandbox_home / ".cargo" / "config.toml",
            mode="ro",
            optional=True,
        )
        ctx.bind(
            host_home / ".cargo" / "registry",
            sandbox_home / ".cargo" / "registry",
            mode=self.cache,
            optional=True,
        )
        ctx.bind(
            host_home / ".cargo" / "git",
            sandbox_home / ".cargo" / "git",
            mode=self.cache,
            optional=True,
        )
        ctx.env.pass_from_host("RUSTUP_UPDATE_ROOT", "RUSTUP_DIST_SERVER")
