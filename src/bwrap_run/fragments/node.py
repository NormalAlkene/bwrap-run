"""npm cache and filtered npm configuration."""

import re

from bwrap_run.api import Context

_REGISTRY_LINE = re.compile(r"^[ \t]*(@[^:=\s]+:)?registry[ \t]*=")
_SECRET = re.compile(r"(_auth|token|password|://[^/\s]*@)", re.IGNORECASE)


def _filtered_npmrc(text: str) -> str:
    kept: list[str] = []
    for line in text.splitlines(keepends=True):
        if _REGISTRY_LINE.search(line) and not _SECRET.search(line):
            kept.append(line)
    return "".join(kept)


def configure(ctx: Context) -> None:
    host_home = ctx.host_real_home_path()
    sandbox_home = ctx.sandbox_home_path()

    source_cache = host_home / ".npm" / "_cacache"
    target_cache = sandbox_home / ".npm" / "_cacache"
    ctx.bind("rw", source_cache, target_cache, optional=True)

    source = host_home / ".npmrc"
    text = source.read_text(encoding="utf-8") if source.is_file() else ""
    ctx.bind_data(
        _filtered_npmrc(text).encode("utf-8"),
        sandbox_home / ".npmrc",
        mode="ro",
    )
