"""Proc and device filesystems."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    ctx.bwrap("--proc", "/proc", "--dev", "/dev")
