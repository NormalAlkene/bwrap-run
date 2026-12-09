"""Public profile API.

Profiles receive a :class:`Context` instance from the launcher and use it to
describe the sandbox.  The types in this module are deliberately small and
stable: profile code should not need to import anything else from
``bwrap_run``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypeAlias, cast

from .errors import ConfigurationError

StrPath: TypeAlias = str | os.PathLike[str]
BindMode: TypeAlias = Literal["ro", "rw"]

_ENV_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _assert_env_not_set(name: str) -> None:
    if not isinstance(name, str) or not _ENV_NAME_RE.fullmatch(name):
        raise ConfigurationError(f"invalid environment variable name: {name!r}")


def _check_env_value(value: str) -> None:
    if not isinstance(value, str):
        raise ConfigurationError(f"environment variable value must be a str, got {type(value).__name__}")
    if "\x00" in value:
        raise ConfigurationError("environment variable value must not contain NUL")


def _absolute_path(value: StrPath, *, field: str) -> Path:
    raw = os.fspath(value)
    if not isinstance(raw, str):
        raise ConfigurationError(f"{field} must be a str path, not bytes")
    if "\x00" in raw:
        raise ConfigurationError(f"{field} must not contain NUL")
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ConfigurationError(f"{field} must be absolute: {raw!r}")
    return path


def _check_mode(mode: str) -> BindMode:
    if mode not in ("ro", "rw"):
        raise ConfigurationError(f"bind mode must be 'ro' or 'rw', got {mode!r}")
    return cast(BindMode, mode)


@dataclass(frozen=True)
class _Bind:
    mode: BindMode
    source: Path
    destination: Path
    optional: bool


@dataclass(frozen=True)
class _DataBind:
    mode: BindMode
    destination: Path
    data: bytes


class Env:
    """The environment that will be passed to the sandbox."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def set(self, name: str, value: str) -> None:
        """Define ``name``.  A duplicate definition is an error."""
        _assert_env_not_set(name)
        _check_env_value(value)
        if name in self._values:
            raise ConfigurationError(
                f"environment variable {name} is already defined; use override() to replace it"
            )
        self._values[name] = value

    def default(self, name: str, value: str) -> None:
        """Define ``name`` only when it is not present yet."""
        _assert_env_not_set(name)
        _check_env_value(value)
        if name not in self._values:
            self._values[name] = value

    def override(self, name: str, value: str) -> None:
        """Define or replace ``name`` unconditionally."""
        _assert_env_not_set(name)
        _check_env_value(value)
        self._values[name] = value

    def append(self, name: str, value: str, sep: str = "") -> None:
        """Append ``sep`` and ``value`` to an existing value.

        An absent or empty existing value is treated as absent, so the result
        never starts with ``sep``.
        """
        _assert_env_not_set(name)
        _check_env_value(value)
        if not isinstance(sep, str):
            raise ConfigurationError(f"separator must be a str, got {type(sep).__name__}")
        old = self._values.get(name)
        self._values[name] = f"{old}{sep}{value}" if old else value

    def prepend(self, name: str, value: str, sep: str = "") -> None:
        """Prepend ``value`` and ``sep`` to an existing value.

        An absent or empty existing value is treated as absent, so the result
        never ends with ``sep``.
        """
        _assert_env_not_set(name)
        _check_env_value(value)
        if not isinstance(sep, str):
            raise ConfigurationError(f"separator must be a str, got {type(sep).__name__}")
        old = self._values.get(name)
        self._values[name] = f"{value}{sep}{old}" if old else value

    def pass_from_host(self, *names: str) -> None:
        """Copy the named variables from the launcher environment when present.

        The copy uses :meth:`set`, so passing a variable that the profile has
        already defined is an error.
        """
        for name in names:
            _assert_env_not_set(name)
            if name in os.environ:
                self.set(name, os.environ[name])

    def get(self, name: str) -> str | None:
        """Return the current value of ``name``, if any."""
        _assert_env_not_set(name)
        return self._values.get(name)

    def items(self) -> tuple[tuple[str, str], ...]:
        """Return all entries sorted by name for deterministic argv output."""
        return tuple(sorted(self._values.items()))


class Context:
    """The sandbox description passed to a profile's ``configure`` function."""

    def __init__(
        self,
        *,
        sandbox_home_path: StrPath,
        host_bind_home_path: StrPath | None,
        host_real_home_path: StrPath,
    ) -> None:
        sandbox_home = _absolute_path(sandbox_home_path, field="sandbox home path")
        if sandbox_home == Path("/"):
            raise ConfigurationError("sandbox home path cannot be /")
        host_bind_home = (
            None
            if host_bind_home_path is None
            else _absolute_path(host_bind_home_path, field="host bind home path")
        )
        if host_bind_home == Path("/"):
            raise ConfigurationError("host bind home path cannot be /")
        host_real_home = _absolute_path(host_real_home_path, field="host real home path")

        self._sandbox_home_path = sandbox_home
        self._host_bind_home_path = host_bind_home
        self._host_real_home_path = host_real_home
        self.env = Env()
        self.env.set("HOME", str(sandbox_home))
        self._mounts: list[_Bind | _DataBind] = []
        self._destinations: dict[Path, str] = {}
        self._extra_args: list[str] = []

    def sandbox_home_path(self) -> Path:
        """Return the HOME path inside the sandbox."""
        return self._sandbox_home_path

    def host_bind_home_path(self) -> Path | None:
        """Return the host path bound as HOME, or None for a tmpfs HOME."""
        return self._host_bind_home_path

    def host_real_home_path(self) -> Path:
        """Return the real host user's home path used for host-side sources."""
        return self._host_real_home_path

    def _claim_destination(self, destination: Path, kind: str) -> None:
        previous = self._destinations.get(destination)
        if previous is not None:
            raise ConfigurationError(
                f"destination {destination} is already used by a {previous} mount"
            )
        self._destinations[destination] = kind

    def bind(
        self,
        mode: BindMode,
        source: StrPath,
        destination: StrPath,
        *,
        optional: bool = False,
    ) -> None:
        """Bind-mount an existing host path into the sandbox."""
        source_path = _absolute_path(source, field="bind source")
        destination_path = _absolute_path(destination, field="bind destination")
        self._claim_destination(destination_path, "bind")
        self._mounts.append(_Bind(_check_mode(mode), source_path, destination_path, optional))

    def bind_data(
        self,
        data: bytes | bytearray | memoryview,
        destination: StrPath,
        *,
        mode: BindMode = "ro",
    ) -> None:
        """Create a regular file in the sandbox from bytes held by the launcher."""
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise ConfigurationError(
                f"bind_data payload must be bytes-like, got {type(data).__name__}"
            )
        destination_path = _absolute_path(destination, field="bind_data destination")
        self._claim_destination(destination_path, "data")
        self._mounts.append(
            _DataBind(_check_mode(mode), destination_path, bytes(data))
        )

    def bwrap(self, *args: str) -> None:
        """Append raw arguments to the generated bwrap command line."""
        for arg in args:
            if not isinstance(arg, str):
                raise ConfigurationError(
                    f"bwrap arguments must be strings, got {type(arg).__name__}"
                )
            if "\x00" in arg:
                raise ConfigurationError("bwrap arguments must not contain NUL")
        self._extra_args.extend(args)
