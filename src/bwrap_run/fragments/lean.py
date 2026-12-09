"""Lean toolchain cache."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    source = ctx.host_real_home_path() / ".elan"
    target = ctx.sandbox_home_path() / ".elan"
    ctx.bind("rw", source, target, optional=True)
