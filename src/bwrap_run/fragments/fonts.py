"""Fontconfig cache and configuration."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    host_home = ctx.host_real_home_path()
    sandbox_home = ctx.sandbox_home_path()

    source_cache = host_home / ".cache" / "fontconfig"
    target_cache = sandbox_home / ".cache" / "fontconfig"
    ctx.bind("rw", source_cache, target_cache, optional=True)

    source_config = host_home / ".config" / "fontconfig"
    target_config = sandbox_home / ".config" / "fontconfig"
    ctx.bind("ro", source_config, target_config, optional=True)

    ctx.bind("ro", "/etc/fonts", "/etc/fonts", optional=True)
