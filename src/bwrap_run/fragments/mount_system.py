"""Standard system directories and the system PATH."""

from pathlib import Path

from bwrap_run.api import Context

RO_BIND_TRY = (
    "/usr",
    "/bin",
    "/lib",
    "/lib64",
    "/opt",
    "/etc/hosts",
    "/etc/ssl/certs",
    "/etc/ca-certificates",
    "/etc/localtime",
    "/etc/timezone",
    "/etc/nsswitch.conf",
    "/etc/ld.so.cache",
    "/etc/alternatives",
)

RESOLV_CONF = Path("/etc/resolv.conf")


def configure(ctx: Context) -> None:
    ctx.bwrap("--dir", "/etc")
    for path in RO_BIND_TRY:
        ctx.bind("ro", path, path, optional=True)

    if RESOLV_CONF.is_file():
        ctx.bind_data(RESOLV_CONF.read_bytes(), "/etc/resolv.conf", mode="ro")

    ctx.env.set("PATH", "/usr/local/bin:/usr/bin:/bin")
