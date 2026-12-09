"""Sandbox invariant construction and execution.

The engine owns only the arguments that define the sandbox guarantee itself:
clearing the environment, namespace isolation, parent-death handling, a new
session, and dropping capabilities.

Every filesystem mount, environment variable, working-directory binding, and
additional namespace flag is profile policy.  Profiles receive the Context and
fill it in; the engine only turns that Context into a bwrap invocation.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn, Sequence

from .api import Context, _Bind, _DataBind
from .errors import ConfigurationError, LaunchError

BASE_ARGS: tuple[str, ...] = (
    "--clearenv",
    "--unshare-user",
    "--unshare-ipc",
    "--unshare-pid",
    "--unshare-uts",
    "--unshare-cgroup",
    "--unshare-all",
    "--die-with-parent",
    "--new-session",
    "--cap-drop",
    "ALL",
)


@dataclass(frozen=True)
class Launch:
    """A fully constructed bwrap invocation."""

    argv: tuple[str, ...]
    data_fds: tuple[int, ...]


def _write_data(data: bytes) -> int:
    fd = os.memfd_create("bwrap-run-data", flags=0)
    offset = 0
    while offset < len(data):
        offset += os.write(fd, data[offset:])
    os.lseek(fd, 0, os.SEEK_SET)
    os.set_inheritable(fd, True)
    return fd


def _bind_args(mount: _Bind) -> tuple[str, ...]:
    if mount.mode == "ro":
        flag = "--ro-bind-try" if mount.optional else "--ro-bind"
    else:
        flag = "--bind-try" if mount.optional else "--bind"
    return (flag, str(mount.source), str(mount.destination))


def build_launch(
    ctx: Context,
    command: Sequence[str],
    *,
    cwd: Path | str | None = None,
) -> Launch:
    """Build the complete bwrap invocation for ``command``.

    The current working directory is used for ``--chdir``.  It is the profile's
    responsibility to mount that path, or another path, into the sandbox.
    """
    if not command:
        raise ConfigurationError("no command specified")
    command_args = tuple(command)
    for arg in command_args:
        if not isinstance(arg, str):
            raise ConfigurationError(
                f"command arguments must be strings, got {type(arg).__name__}"
            )
        if "\x00" in arg:
            raise ConfigurationError("command arguments must not contain NUL")

    workdir = (Path(cwd) if cwd is not None else Path.cwd()).resolve()

    argv: list[str] = ["bwrap", *BASE_ARGS]

    host_bind_home = ctx.host_bind_home_path()
    if host_bind_home is None:
        argv.extend(("--tmpfs", str(ctx.sandbox_home_path())))
    else:
        argv.extend(
            ("--bind", str(host_bind_home), str(ctx.sandbox_home_path()))
        )

    argv.extend(ctx._extra_args)

    data_fds: list[int] = []
    for mount in ctx._mounts:
        if isinstance(mount, _Bind):
            argv.extend(_bind_args(mount))
            continue

        if not isinstance(mount, _DataBind):
            raise ConfigurationError(f"unknown mount type: {type(mount).__name__}")
        fd = _write_data(mount.data)
        data_fds.append(fd)
        flag = "--ro-bind-data" if mount.mode == "ro" else "--bind-data"
        argv.extend((flag, str(fd), str(mount.destination)))

    for name, value in ctx.env.items():
        argv.extend(("--setenv", name, value))

    argv.extend(("--chdir", str(workdir), "--", *command_args))
    return Launch(tuple(argv), tuple(data_fds))


def close_data_fds(launch: Launch) -> None:
    """Close descriptors created for ``--print-args``-style inspection."""
    for fd in launch.data_fds:
        os.close(fd)


def execute(launch: Launch) -> NoReturn:
    """Replace the current process with bwrap."""
    try:
        os.execvp(launch.argv[0], launch.argv)
    except OSError as exc:
        raise LaunchError(f"cannot execute {launch.argv[0]}: {exc}") from exc
    raise AssertionError("os.execvp returned unexpectedly")
