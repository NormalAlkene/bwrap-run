"""Shared agent configuration directory."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    source = ctx.host_real_home_path() / ".agents"
    target = ctx.sandbox_home_path() / ".agents"
    ctx.bind("ro", source, target, optional=True)
