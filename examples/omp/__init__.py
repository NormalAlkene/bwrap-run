"""Example OMP agent profile using the bwrap-run v2 API."""

from __future__ import annotations

from bwrap_run import Context, Home, features, presets

from .omp import OmpApp
from .prompt import OmpPrompt


def configure(ctx: Context) -> None:
    ctx.set_home(Home.tmpfs("/home/anonymous"))
    ctx.disable_userns()
    ctx.use(
        presets.agent_base(),
        features.desktop.Fonts(),
        features.devices.Gpu(),
        features.toolchains.Go(),
        features.toolchains.Latex(),
        features.toolchains.Lean(),
        features.toolchains.Node(),
        features.toolchains.Pip(),
        features.toolchains.Uv(),
        features.toolchains.Rust(),
        OmpApp(),
        OmpPrompt(),
    )
