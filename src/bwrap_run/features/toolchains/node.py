"""Node.js / npm cache and secret-filtered .npmrc."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ...context import Context
from ...types import BindMode

_REGISTRY_LINE = re.compile(r"^[ \t]*(@[^:=\s]+:)?registry[ \t]*=")
_SECRET = re.compile(r"(_auth|token|password|://[^/\s]*@)", re.IGNORECASE)


def _filter_npmrc(text: str) -> str:
    kept: list[str] = []
    for line in text.splitlines(keepends=True):
        if _REGISTRY_LINE.search(line) and not _SECRET.search(line):
            kept.append(line)
    return "".join(kept)


@dataclass(frozen=True, slots=True)
class Node:
    """npm cache and optional secret-filtered ``.npmrc``."""

    cache: BindMode = "ro"
    name: str = "node"

    def apply(self, ctx: Context) -> None:
        host_home = ctx.host.home
        sandbox_home = ctx.home.sandbox_path

        ctx.bind(
            host_home / ".npm" / "_cacache",
            sandbox_home / ".npm" / "_cacache",
            mode=self.cache,
            optional=True,
        )

        npmrc = host_home / ".npmrc"
        if npmrc.is_file():
            filtered = _filter_npmrc(npmrc.read_text(encoding="utf-8"))
            if filtered:
                ctx.bind_data(filtered, sandbox_home / ".npmrc", mode="ro")
