"""Immutable HOME specification value object."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .errors import ConfigurationError
from .types import StrPath, normalize_absolute_path

type HomeKind = Literal["tmpfs", "bind"]

_FORBIDDEN_SANDBOX_HOME_PREFIXES: tuple[Path, ...] = (
    Path("/tmp"),
    Path("/var/tmp"),
    Path("/proc"),
    Path("/dev"),
    Path("/sys"),
    Path("/usr"),
    Path("/bin"),
    Path("/lib"),
    Path("/lib64"),
    Path("/opt"),
)


def _validate_sandbox_home(raw: StrPath) -> Path:
    path = normalize_absolute_path(raw, field="sandbox home path")
    if path == Path("/"):
        raise ConfigurationError("sandbox home path cannot be /")
    for prefix in _FORBIDDEN_SANDBOX_HOME_PREFIXES:
        if path == prefix or path.is_relative_to(prefix):
            raise ConfigurationError(f"sandbox home path must not be inside {prefix}: {path}")
    return path


@dataclass(frozen=True, slots=True)
class HomeSpec:
    """Validated sandbox HOME contract."""

    kind: HomeKind
    sandbox_path: Path
    host_path: Path | None = None
    size: int | None = None

    def __post_init__(self) -> None:
        if self.kind == "tmpfs":
            if self.host_path is not None:
                raise ConfigurationError("tmpfs HOME must not specify host_path")
            if self.size is not None and (isinstance(self.size, bool) or self.size <= 0):
                raise ConfigurationError("tmpfs HOME size must be a positive integer")
        elif self.kind == "bind":
            if self.size is not None:
                raise ConfigurationError("bind HOME must not specify tmpfs size")
            if self.host_path is not None and self.host_path == Path("/"):
                raise ConfigurationError("bind HOME host_path cannot be /")
        else:
            raise ConfigurationError(f"unsupported HOME kind: {self.kind!r}")


class Home:
    """Factory namespace for constructing :class:`HomeSpec` instances."""

    @staticmethod
    def tmpfs(sandbox_path: StrPath, *, size: int | None = None) -> HomeSpec:
        """Create an ephemeral tmpfs HOME mounted at ``sandbox_path``."""
        return HomeSpec(
            kind="tmpfs",
            sandbox_path=_validate_sandbox_home(sandbox_path),
            size=size,
        )

    @staticmethod
    def bind(sandbox_path: StrPath, *, host_path: StrPath | None = None) -> HomeSpec:
        """Create a persistent bind-mounted HOME at ``sandbox_path``.

        When ``host_path`` is omitted, ``Context.set_home`` resolves it to
        ``ctx.profile.default_home_dir``.
        """
        resolved_host: Path | None = None
        if host_path is not None:
            resolved_host = normalize_absolute_path(host_path, field="bind HOME host_path")
            if resolved_host == Path("/"):
                raise ConfigurationError("bind HOME host_path cannot be /")
        return HomeSpec(
            kind="bind",
            sandbox_path=_validate_sandbox_home(sandbox_path),
            host_path=resolved_host,
        )
