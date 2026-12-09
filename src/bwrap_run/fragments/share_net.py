"""Share the host network namespace with the sandbox."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    ctx.bwrap("--share-net")
