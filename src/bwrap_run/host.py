"""Immutable snapshot of host-side facts injected into Context."""

from __future__ import annotations

import grp
import os
import pwd
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from .errors import ConfigurationError
from .types import StrPath, normalize_absolute_path

APP_DIR_NAME = "bwrap-run"


def _xdg_dir(environ: Mapping[str, str], var: str, fallback: Path) -> Path:
    raw = environ.get(var, "")
    if raw:
        candidate = Path(raw)
        if candidate.is_absolute():
            return Path(os.path.normpath(str(candidate)))
    return fallback


@dataclass(frozen=True, slots=True)
class HostEnv:
    """Immutable view of the launching host environment."""

    home: Path
    cwd: Path
    uid: int
    gid: int
    user: str
    group: str
    shell: str
    environ: Mapping[str, str]
    config_dir: Path
    data_dir: Path

    @classmethod
    def from_system(
        cls,
        *,
        cwd: StrPath | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> HostEnv:
        """Capture host facts from the current process."""
        env = dict(os.environ if environ is None else environ)
        uid = os.getuid()
        gid = os.getgid()

        try:
            pw = pwd.getpwuid(uid)
        except KeyError as exc:
            raise ConfigurationError(f"cannot find uid {uid} in the account database") from exc
        try:
            gr = grp.getgrgid(gid)
        except KeyError as exc:
            raise ConfigurationError(f"cannot find gid {gid} in the account database") from exc

        home_raw = env.get("HOME") or pw.pw_dir
        home = normalize_absolute_path(home_raw, field="host HOME")
        workdir = (
            normalize_absolute_path(cwd, field="cwd")
            if cwd is not None
            else Path(os.path.normpath(str(Path.cwd().resolve())))
        )
        config_base = _xdg_dir(env, "XDG_CONFIG_HOME", home / ".config")
        data_base = _xdg_dir(env, "XDG_DATA_HOME", home / ".local" / "share")

        return cls(
            home=home,
            cwd=workdir,
            uid=uid,
            gid=gid,
            user=pw.pw_name,
            group=gr.gr_name,
            shell=pw.pw_shell,
            environ=MappingProxyType(env),
            config_dir=config_base / APP_DIR_NAME,
            data_dir=data_base / APP_DIR_NAME,
        )
