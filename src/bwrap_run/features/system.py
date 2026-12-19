"""Core operating system and user-base features."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..context import Context
from ..types import BindMode

_SYSTEM_RO_DIRS: tuple[str, ...] = ("/usr", "/bin", "/lib", "/lib64")

_SAFE_ETC_PATHS: tuple[str, ...] = (
    "/etc/hosts",
    "/etc/ssl/certs",
    "/etc/ssl/openssl.cnf",
    "/etc/ca-certificates",
    "/etc/localtime",
    "/etc/timezone",
    "/etc/nsswitch.conf",
    "/etc/ld.so.cache",
    "/etc/alternatives",
)

_ENV_BASE_NAMES: tuple[str, ...] = (
    "TERM",
    "LANG",
    "LC_ALL",
    "LANGUAGE",
    "TZ",
    "EDITOR",
    "VISUAL",
    "PAGER",
    "COLORTERM",
)


@dataclass(frozen=True, slots=True)
class SystemDirs:
    """Read-only system library/binary directories and standard PATH."""

    include_opt: bool = True
    name: str = "system_dirs"

    def apply(self, ctx: Context) -> None:
        for path in _SYSTEM_RO_DIRS:
            ctx.bind(path, mode="ro", optional=True)
        if self.include_opt:
            ctx.bind("/opt", mode="ro", optional=True)
        ctx.env.append("PATH", "/usr/local/bin:/usr/bin:/bin", sep=":")


@dataclass(frozen=True, slots=True)
class RuntimeMounts:
    """Mount ``/proc`` and minimal ``/dev``."""

    name: str = "runtime_mounts"

    def apply(self, ctx: Context) -> None:
        ctx.proc("/proc")
        ctx.dev("/dev")


@dataclass(frozen=True, slots=True)
class TmpDirs:
    """Ephemeral ``/tmp`` and ``/var/tmp`` tmpfs mounts and ``TMPDIR``."""

    size: int | None = None
    name: str = "tmp_dirs"

    def apply(self, ctx: Context) -> None:
        ctx.tmpfs("/tmp", size=self.size)
        ctx.tmpfs("/var/tmp", size=self.size)
        ctx.env.default("TMPDIR", "/tmp")


@dataclass(frozen=True, slots=True)
class SafeEtc:
    """Minimal read-only ``/etc`` subset with a snapshot of ``resolv.conf``."""

    name: str = "safe_etc"

    def apply(self, ctx: Context) -> None:
        ctx.dir("/etc")
        for path in _SAFE_ETC_PATHS:
            ctx.bind(path, mode="ro", optional=True)
        resolv = Path("/etc/resolv.conf")
        if resolv.is_file():
            ctx.bind_data(resolv.read_bytes(), "/etc/resolv.conf", mode="ro")


@dataclass(frozen=True, slots=True)
class Accounts:
    """Synthesized ``/etc/passwd`` and ``/etc/group`` for the sandbox user."""

    name: str = "accounts"

    def apply(self, ctx: Context) -> None:
        host = ctx.host
        sandbox_home = str(ctx.home.sandbox_path)

        passwd_lines: list[str] = []
        if host.uid != 0:
            passwd_lines.append("root:x:0:0:root:/root:/bin/sh")
        passwd_lines.append(
            f"{host.user}:x:{host.uid}:{host.gid}::{sandbox_home}:{host.shell}"
        )
        if host.uid != 65534:
            passwd_lines.append("nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin")

        group_lines: list[str] = []
        if host.gid != 0:
            group_lines.append("root:x:0:")
        group_lines.append(f"{host.group}:x:{host.gid}:")
        if host.gid != 65534:
            group_lines.append("nogroup:x:65534:")

        ctx.bind_data("\n".join(passwd_lines) + "\n", "/etc/passwd", mode="ro")
        ctx.bind_data("\n".join(group_lines) + "\n", "/etc/group", mode="ro")


@dataclass(frozen=True, slots=True)
class HomeLocal:
    """Read-only host ``~/.local/bin`` and ``~/.local/lib`` (never mounts shims)."""

    name: str = "home_local"

    def apply(self, ctx: Context) -> None:
        host_home = ctx.host.home
        sandbox_home = ctx.home.sandbox_path

        local_bin = host_home / ".local" / "bin"
        if local_bin.is_dir():
            target_bin = sandbox_home / ".local" / "bin"
            ctx.bind(local_bin, target_bin, mode="ro")
            ctx.env.prepend("PATH", str(target_bin), sep=":")

        local_lib = host_home / ".local" / "lib"
        if local_lib.is_dir():
            ctx.bind(local_lib, sandbox_home / ".local" / "lib", mode="ro")


@dataclass(frozen=True, slots=True)
class Workdir:
    """Mount the current working directory and ``chdir`` into it.

    When ``readonly="auto"``, honors ``CWD_IS_READONLY=1`` from ``ctx.host.environ``.
    """

    readonly: bool | Literal["auto"] = "auto"
    name: str = "workdir"

    def apply(self, ctx: Context) -> None:
        is_ro = (
            ctx.host.environ.get("CWD_IS_READONLY") == "1"
            if self.readonly == "auto"
            else self.readonly
        )
        mode: BindMode = "ro" if is_ro else "rw"
        ctx.guard.check_workdir(ctx.host.cwd, mode)
        ctx.bind(ctx.host.cwd, mode=mode)
        ctx.chdir(ctx.host.cwd)


@dataclass(frozen=True, slots=True)
class EnvBase:
    """Pass through basic terminal, locale, timezone, and editor variables."""

    name: str = "env_base"

    def apply(self, ctx: Context) -> None:
        ctx.env.pass_from_host(*_ENV_BASE_NAMES)


@dataclass(frozen=True, slots=True)
class UserInfo:
    """Set ``USER``, ``LOGNAME``, and ``SHELL`` from ``ctx.host``."""

    name: str = "user_info"

    def apply(self, ctx: Context) -> None:
        ctx.env.set("USER", ctx.host.user)
        ctx.env.set("LOGNAME", ctx.host.user)
        ctx.env.set("SHELL", ctx.host.shell)
