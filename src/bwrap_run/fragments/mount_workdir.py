"""Bind the current working directory, optionally read-only."""

import os
from pathlib import Path

from bwrap_run.api import Context
from bwrap_run.errors import ConfigurationError


def configure(ctx: Context) -> None:
    workdir = Path.cwd().resolve()
    if workdir == Path("/"):
        raise ConfigurationError(
            "refusing to bind / into the sandbox; run from a project directory"
        )
    if os.environ.get("CWD_IS_READONLY") == "1":
        ctx.bind("ro", workdir, workdir)
    else:
        ctx.bind("rw", workdir, workdir)
