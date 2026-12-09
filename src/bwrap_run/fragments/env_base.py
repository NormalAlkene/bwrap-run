"""Terminal, locale, and editor environment variables."""

from bwrap_run.api import Context

ENV_NAMES = (
    "TERM",
    "LANG",
    "LC_ALL",
    "LANGUAGE",
    "TZ",
    "EDITOR",
    "VISUAL",
    "PAGER",
    "COLORTERM",
)


def configure(ctx: Context) -> None:
    ctx.env.pass_from_host(*ENV_NAMES)
