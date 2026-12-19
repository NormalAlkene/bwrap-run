"""Network proxy configuration features."""

from __future__ import annotations

from dataclasses import dataclass

from ..context import Context

_PROXY_VARS: tuple[str, ...] = (
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
)

_NO_PROXY_VARS: tuple[str, ...] = ("no_proxy", "NO_PROXY")


@dataclass(frozen=True, slots=True)
class ProxyFromHost:
    """Pass proxy environment variables through from ``ctx.host.environ``."""

    default_no_proxy: str = "localhost,127.0.0.1"
    name: str = "proxy_from_host"

    def apply(self, ctx: Context) -> None:
        ctx.env.pass_from_host(*_PROXY_VARS, *_NO_PROXY_VARS)
        for var in _NO_PROXY_VARS:
            ctx.env.default(var, self.default_no_proxy)


@dataclass(frozen=True, slots=True)
class FixedProxy:
    """Set all HTTP/HTTPS/ALL proxy environment variables to a fixed URL."""

    url: str
    no_proxy: str = "localhost,127.0.0.1"
    name: str = "fixed_proxy"

    def apply(self, ctx: Context) -> None:
        for var in _PROXY_VARS:
            ctx.env.set(var, self.url)
        for var in _NO_PROXY_VARS:
            ctx.env.default(var, self.no_proxy)
