"""Disable nested user namespaces inside the sandbox."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    ctx.bwrap("--disable-userns", "--assert-userns-disabled")
