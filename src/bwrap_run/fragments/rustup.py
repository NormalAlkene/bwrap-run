"""Rust toolchain and cargo caches."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    host_home = ctx.host_real_home_path()
    sandbox_home = ctx.sandbox_home_path()

    ctx.bind(
        "ro",
        host_home / ".rustup",
        sandbox_home / ".rustup",
        optional=True,
    )
    ctx.bind(
        "rw",
        host_home / ".cargo" / "registry",
        sandbox_home / ".cargo" / "registry",
        optional=True,
    )
    ctx.bind(
        "rw",
        host_home / ".cargo" / "git",
        sandbox_home / ".cargo" / "git",
        optional=True,
    )
    ctx.env.pass_from_host("RUSTUP_UPDATE_ROOT", "RUSTUP_DIST_SERVER")
