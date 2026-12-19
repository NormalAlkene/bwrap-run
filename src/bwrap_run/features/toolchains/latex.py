"""TeX Live user trees and system configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ...context import Context
from ...types import BindMode


@dataclass(frozen=True, slots=True)
class Latex:
    """TeX Live caches, user trees, and ``/etc/texmf``."""

    cache: BindMode = "ro"
    name: str = "latex"

    def apply(self, ctx: Context) -> None:
        host_home = ctx.host.home
        sandbox_home = ctx.home.sandbox_path

        texmf_raw = ctx.host.environ.get("TEXMFHOME")
        source_texmf = Path(texmf_raw).expanduser() if texmf_raw else host_home / "texmf"
        target_texmf = sandbox_home / "texmf"

        ctx.bind(
            host_home / ".texlive",
            sandbox_home / ".texlive",
            mode=self.cache,
            optional=True,
        )
        ctx.bind(source_texmf, target_texmf, mode=self.cache, optional=True)
        ctx.bind(
            host_home / ".config" / "latexmk",
            sandbox_home / ".config" / "latexmk",
            mode="ro",
            optional=True,
        )
        for path in ("/etc/texmf", "/etc/papersize", "/etc/paperspecs", "/var/lib/texmf"):
            ctx.bind(path, mode="ro", optional=True)
        ctx.env.set("TEXMFHOME", str(target_texmf))
