"""Host user-local binaries and libraries."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    host_home = ctx.host_real_home_path()
    sandbox_home = ctx.sandbox_home_path()

    source_bin = host_home / ".local" / "bin"
    target_bin = sandbox_home / ".local" / "bin"
    if source_bin.is_dir():
        ctx.bind("ro", source_bin, target_bin)
        ctx.env.prepend("PATH", str(target_bin), sep=":")

    source_lib = host_home / ".local" / "lib"
    target_lib = sandbox_home / ".local" / "lib"
    if source_lib.is_dir():
        ctx.bind("ro", source_lib, target_lib)
