"""Desktop integration features (fonts, Wayland, direct X11)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..context import Context
from ..types import BindMode

_DISPLAY_RE = re.compile(r"^(?:[^:]*)?:(\d+)(?:\.\d+)?$")


@dataclass(frozen=True, slots=True)
class Fonts:
    """Fontconfig configuration and cache."""

    cache: BindMode = "ro"
    name: str = "fonts"

    def apply(self, ctx: Context) -> None:
        host_home = ctx.host.home
        sandbox_home = ctx.home.sandbox_path

        ctx.bind(
            host_home / ".cache" / "fontconfig",
            sandbox_home / ".cache" / "fontconfig",
            mode=self.cache,
            optional=True,
        )
        ctx.bind(
            host_home / ".config" / "fontconfig",
            sandbox_home / ".config" / "fontconfig",
            mode="ro",
            optional=True,
        )
        ctx.bind("/etc/fonts", mode="ro", optional=True)


@dataclass(frozen=True, slots=True)
class Wayland:
    """Pass through the active Wayland compositor socket."""

    name: str = "wayland"

    def apply(self, ctx: Context) -> None:
        runtime_raw = ctx.host.environ.get("XDG_RUNTIME_DIR")
        display = ctx.host.environ.get("WAYLAND_DISPLAY")
        if not runtime_raw or not display:
            return
        socket = Path(runtime_raw) / display
        if not socket.exists():
            return
        ctx.bind(socket, mode="rw")
        ctx.env.default("XDG_RUNTIME_DIR", runtime_raw)
        ctx.env.set("WAYLAND_DISPLAY", display)


@dataclass(frozen=True, slots=True)
class X11:
    """Pass through only the active X11 display socket and XAUTHORITY snapshot."""

    name: str = "x11"

    def apply(self, ctx: Context) -> None:
        display = ctx.host.environ.get("DISPLAY")
        if not display:
            return
        match = _DISPLAY_RE.match(display)
        if match is None:
            return
        display_num = match.group(1)
        socket = Path(f"/tmp/.X11-unix/X{display_num}")
        if not socket.exists():
            return
        ctx.bind(socket, mode="rw")
        ctx.env.set("DISPLAY", display)

        xauth_raw = ctx.host.environ.get("XAUTHORITY")
        xauth_path = Path(xauth_raw) if xauth_raw else ctx.host.home / ".Xauthority"
        if xauth_path.is_file():
            target = ctx.home.sandbox_path / ".Xauthority"
            ctx.bind_data(xauth_path.read_bytes(), target, mode="ro")
            ctx.env.set("XAUTHORITY", str(target))
