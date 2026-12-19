"""Materialize a LaunchPlan into kernel resources and execute bwrap."""

from __future__ import annotations

import os
import stat
from contextlib import ExitStack
from pathlib import Path
from typing import NoReturn, assert_never

from .errors import ConfigurationError, LaunchError
from .ops import (
    BindOp,
    DataBindOp,
    DevBindOp,
    DevOp,
    DirOp,
    ExtraArgsOp,
    ProcOp,
    RemountRoOp,
    SymlinkOp,
    TmpfsOp,
)
from .plan import LaunchPlan


def validate_host_home_dir(path: Path, *, create: bool) -> Path:
    """Validate ownership and permissions of a bind-mounted host HOME directory."""
    if path.is_symlink():
        raise ConfigurationError(f"host home path must not be a symlink: {path}")
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.mkdir(mode=0o700)
            os.chmod(path, 0o700)
    resolved = path.resolve()
    if not resolved.is_dir():
        raise ConfigurationError(f"host home path is not a directory: {resolved}")
    info = resolved.stat()
    if info.st_uid != os.geteuid():
        raise ConfigurationError(
            f"host home path must be owned by uid {os.geteuid()}: {resolved}"
        )
    if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ConfigurationError(
            f"host home path must not be writable by group or others: {resolved}"
        )
    return resolved


def _create_memfd(data: bytes, stack: ExitStack) -> int:
    fd = os.memfd_create("bwrap-run-data", flags=0)
    stack.callback(os.close, fd)
    offset = 0
    while offset < len(data):
        offset += os.write(fd, data[offset:])
    os.lseek(fd, 0, os.SEEK_SET)
    os.set_inheritable(fd, True)
    return fd


def materialize_argv(plan: LaunchPlan, stack: ExitStack) -> tuple[str, ...]:
    """Convert ``plan`` into an executable ``bwrap`` argv using ``stack`` for fd cleanup."""
    if plan.home.kind == "bind":
        assert plan.home.host_path is not None
        validate_host_home_dir(plan.home.host_path, create=plan.create_default_home)

    argv: list[str] = ["bwrap", *plan.flag_args()]

    for op in plan.ops:
        match op:
            case BindOp(mode=mode, source=source, destination=dest, optional=optional):
                if mode == "ro":
                    flag = "--ro-bind-try" if optional else "--ro-bind"
                else:
                    flag = "--bind-try" if optional else "--bind"
                argv.extend((flag, str(source), str(dest)))
            case DataBindOp(mode=mode, destination=dest, data=data):
                fd = _create_memfd(data, stack)
                flag = "--ro-bind-data" if mode == "ro" else "--bind-data"
                argv.extend((flag, str(fd), str(dest)))
            case DevBindOp(source=source, destination=dest, optional=optional):
                flag = "--dev-bind-try" if optional else "--dev-bind"
                argv.extend((flag, str(source), str(dest)))
            case TmpfsOp(destination=dest, size=size):
                if size is not None:
                    argv.extend(("--size", str(size)))
                argv.extend(("--tmpfs", str(dest)))
            case DirOp(destination=dest):
                argv.extend(("--dir", str(dest)))
            case SymlinkOp(target=target, destination=dest):
                argv.extend(("--symlink", target, str(dest)))
            case ProcOp(destination=dest):
                argv.extend(("--proc", str(dest)))
            case DevOp(destination=dest):
                argv.extend(("--dev", str(dest)))
            case RemountRoOp(destination=dest):
                argv.extend(("--remount-ro", str(dest)))
            case ExtraArgsOp(args=args):
                argv.extend(args)
            case _:
                assert_never(op)

    for name, value in plan.env:
        argv.extend(("--setenv", name, value))

    argv.extend(("--chdir", str(plan.chdir), "--", *plan.command))
    return tuple(argv)


def execute(plan: LaunchPlan) -> NoReturn:
    """Materialize kernel resources and replace the current process with ``bwrap``."""
    with ExitStack() as stack:
        argv = materialize_argv(plan, stack)
        try:
            os.execvp(argv[0], argv)
        except OSError as exc:
            raise LaunchError(f"cannot execute {argv[0]}: {exc}") from exc
    raise AssertionError("os.execvp returned unexpectedly")
