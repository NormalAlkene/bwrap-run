"""pip cache and configuration."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    host_home = ctx.host_real_home_path()
    sandbox_home = ctx.sandbox_home_path()

    source_config = host_home / ".config" / "pip" / "pip.conf"
    target_config = sandbox_home / ".config" / "pip" / "pip.conf"
    source_legacy = host_home / ".pip" / "pip.conf"
    target_legacy = sandbox_home / ".pip" / "pip.conf"
    source_cache = host_home / ".cache" / "pip"
    target_cache = sandbox_home / ".cache" / "pip"

    ctx.bind("ro", source_config, target_config, optional=True)
    ctx.bind("ro", source_legacy, target_legacy, optional=True)
    ctx.bind("rw", source_cache, target_cache, optional=True)
