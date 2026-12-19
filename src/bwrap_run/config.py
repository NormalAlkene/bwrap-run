"""Static TOML manifest loader for apps.toml ([shims] and [security])."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from .errors import ConfigurationError
from .host import HostEnv
from .types import normalize_absolute_path

SYSTEM_APPS_TOML = Path("/usr/share/bwrap-run/apps.toml")


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Parsed contents of ``apps.toml``."""

    shims: Mapping[str, str]
    forbid_all: tuple[Path, ...]
    forbid_rw: tuple[Path, ...]
    source: Path | None = None

    @classmethod
    def empty(cls) -> AppConfig:
        return cls(
            shims=MappingProxyType({}),
            forbid_all=(),
            forbid_rw=(),
            source=None,
        )


def _parse_shims(raw: object, source: Path) -> Mapping[str, str]:
    if raw is None:
        return MappingProxyType({})
    if not isinstance(raw, dict):
        raise ConfigurationError(f"{source}: [shims] must be a table")
    parsed: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not key or "/" in key:
            raise ConfigurationError(f"{source}: invalid shim name {key!r}")
        if not isinstance(value, str) or not value:
            raise ConfigurationError(
                f"{source}: [shims].{key} must be a non-empty profile name string"
            )
        parsed[key] = value
    return MappingProxyType(parsed)


def _parse_path_list(
    section: dict[str, object],
    key: str,
    host: HostEnv,
    source: Path,
) -> tuple[Path, ...]:
    raw = section.get(key)
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ConfigurationError(f"{source}: [security].{key} must be a list of strings")
    result: list[Path] = []
    for item in raw:
        expanded = str(host.home / item[2:]) if item.startswith("~/") else item
        if item == "~":
            expanded = str(host.home)
        result.append(normalize_absolute_path(expanded, field=f"[security].{key}"))
    return tuple(result)


def load_app_config(host: HostEnv, *, path: Path | None = None) -> AppConfig:
    """Load ``apps.toml`` from an explicit path, user config dir, or system dir."""
    candidates = [path] if path is not None else [host.config_dir / "apps.toml", SYSTEM_APPS_TOML]
    chosen: Path | None = None
    for candidate in candidates:
        if candidate is not None and candidate.is_file():
            chosen = candidate
            break
    if chosen is None:
        return AppConfig.empty()

    try:
        with chosen.open("rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigurationError(f"failed to parse {chosen}: {exc}") from exc

    shims = _parse_shims(data.get("shims"), chosen)

    raw_security = data.get("security")
    if raw_security is None:
        forbid_all: tuple[Path, ...] = ()
        forbid_rw: tuple[Path, ...] = ()
    elif isinstance(raw_security, dict):
        forbid_all = _parse_path_list(raw_security, "forbid_all", host, chosen)
        forbid_rw = _parse_path_list(raw_security, "forbid_rw", host, chosen)
    else:
        raise ConfigurationError(f"{chosen}: [security] must be a table")

    return AppConfig(
        shims=shims,
        forbid_all=forbid_all,
        forbid_rw=forbid_rw,
        source=chosen,
    )
