"""Proxy variables passed through from the launcher environment."""

from bwrap_run.api import Context

PROXY_NAMES = (
    "http_proxy",
    "https_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "no_proxy",
    "NO_PROXY",
)


def configure(ctx: Context) -> None:
    ctx.env.pass_from_host(*PROXY_NAMES)
    ctx.env.default("no_proxy", "localhost,127.0.0.1,.example.com")
    ctx.env.default("NO_PROXY", "localhost,127.0.0.1,.example.com")
