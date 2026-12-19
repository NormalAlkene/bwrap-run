"""Sandbox environment table with deterministic owner tracking."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from types import MappingProxyType

from .errors import ConfigurationError
from .types import check_no_nul

_ENV_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _validate_env_name(name: str) -> None:
    if not isinstance(name, str) or not _ENV_NAME_RE.fullmatch(name):
        raise ConfigurationError(f"invalid environment variable name: {name!r}")


def _validate_env_value(value: str) -> None:
    if not isinstance(value, str):
        raise ConfigurationError(
            f"environment variable value must be a str, got {type(value).__name__}"
        )
    check_no_nul(value, field="environment variable value")


class Env:
    """Environment variables to pass into the sandbox, tracked by owner."""

    def __init__(self, host_environ: Mapping[str, str] | None = None) -> None:
        self._host_environ: Mapping[str, str] = (
            MappingProxyType(dict(host_environ)) if host_environ is not None else MappingProxyType({})
        )
        self._values: dict[str, str] = {}
        self._owners: dict[str, str] = {}
        self._active_owner: str = "profile"

    @contextmanager
    def as_owner(self, owner: str) -> Iterator[None]:
        """Temporarily attribute writes to ``owner``."""
        previous = self._active_owner
        self._active_owner = owner
        try:
            yield
        finally:
            self._active_owner = previous

    def set(self, name: str, value: str) -> None:
        """Define ``name`` (write-once). Raises on duplicate with both owners."""
        _validate_env_name(name)
        _validate_env_value(value)
        if name in self._values:
            existing_owner = self._owners.get(name, "unknown")
            raise ConfigurationError(
                f"environment variable {name!r} is already defined by {existing_owner!r}, "
                f"conflicts with {self._active_owner!r}; use override() to replace it"
            )
        self._values[name] = value
        self._owners[name] = self._active_owner

    def default(self, name: str, value: str) -> None:
        """Define ``name`` only when absent (additive)."""
        _validate_env_name(name)
        _validate_env_value(value)
        if name not in self._values:
            self._values[name] = value
            self._owners[name] = self._active_owner

    def override(self, name: str, value: str) -> None:
        """Define or replace ``name`` unconditionally (additive)."""
        _validate_env_name(name)
        _validate_env_value(value)
        self._values[name] = value
        self._owners[name] = self._active_owner

    def prepend(self, name: str, value: str, sep: str = "") -> None:
        """Prepend ``value`` and ``sep`` to ``name`` (empty existing treated as absent)."""
        _validate_env_name(name)
        _validate_env_value(value)
        if not isinstance(sep, str):
            raise ConfigurationError(f"separator must be a str, got {type(sep).__name__}")
        old = self._values.get(name)
        self._values[name] = f"{value}{sep}{old}" if old else value
        self._owners.setdefault(name, self._active_owner)

    def append(self, name: str, value: str, sep: str = "") -> None:
        """Append ``sep`` and ``value`` to ``name`` (empty existing treated as absent)."""
        _validate_env_name(name)
        _validate_env_value(value)
        if not isinstance(sep, str):
            raise ConfigurationError(f"separator must be a str, got {type(sep).__name__}")
        old = self._values.get(name)
        self._values[name] = f"{old}{sep}{value}" if old else value
        self._owners.setdefault(name, self._active_owner)

    def pass_from_host(self, *names: str) -> None:
        """Copy named variables from ``HostEnv.environ`` when present (write-once)."""
        for name in names:
            _validate_env_name(name)
            if name in self._host_environ:
                self.set(name, self._host_environ[name])

    def unset(self, name: str) -> None:
        """Remove ``name`` if present."""
        _validate_env_name(name)
        self._values.pop(name, None)
        self._owners.pop(name, None)

    def get(self, name: str) -> str | None:
        """Return the current value of ``name``, or ``None`` if absent."""
        _validate_env_name(name)
        return self._values.get(name)

    def owner_of(self, name: str) -> str | None:
        """Return the owner name that defined ``name``, or ``None`` if absent."""
        _validate_env_name(name)
        return self._owners.get(name)

    def items(self) -> tuple[tuple[str, str], ...]:
        """Return all entries sorted by variable name for deterministic output."""
        return tuple(sorted(self._values.items()))

    def owners(self) -> Mapping[str, str]:
        """Return an immutable snapshot of variable owners."""
        return MappingProxyType(dict(self._owners))
