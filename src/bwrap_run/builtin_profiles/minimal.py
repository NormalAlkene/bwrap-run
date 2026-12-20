"""Built-in offline minimal sandbox profile."""

from __future__ import annotations

from bwrap_run import Context, Home, features, presets


def configure(ctx: Context) -> None:
    ctx.set_home(Home.tmpfs("/home/anonymous"))
    ctx.disable_userns()
    ctx.isolate_net()
    ctx.use(
        presets.standard(),
        presets.safe_etc(),
        features.system.EnvBase(),
    )
