"""Temporary directories."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    ctx.bwrap("--tmpfs", "/tmp", "--tmpfs", "/var/tmp")
    ctx.env.set("TMPDIR", "/tmp")
