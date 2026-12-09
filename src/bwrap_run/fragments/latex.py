"""TeX Live user trees and configuration."""

import os
from pathlib import Path

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    host_home = ctx.host_real_home_path()
    sandbox_home = ctx.sandbox_home_path()

    source_texmf = Path(
        os.environ.get("TEXMFHOME") or str(host_home / "texmf")
    ).expanduser()
    target_texmf = sandbox_home / "texmf"

    ctx.bind(
        "rw",
        host_home / ".texlive",
        sandbox_home / ".texlive",
        optional=True,
    )
    ctx.bind("rw", source_texmf, target_texmf, optional=True)
    ctx.bind(
        "ro",
        host_home / ".config" / "latexmk",
        sandbox_home / ".config" / "latexmk",
        optional=True,
    )
    ctx.bind("ro", "/etc/texmf", "/etc/texmf", optional=True)
    ctx.bind("ro", "/etc/papersize", "/etc/papersize", optional=True)
    ctx.bind("ro", "/etc/paperspecs", "/etc/paperspecs", optional=True)
    ctx.bind("ro", "/var/lib/texmf", "/var/lib/texmf", optional=True)
    ctx.env.set("TEXMFHOME", str(target_texmf))
