"""Shared type aliases and path/string validation helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

type StrPath = str | os.PathLike[str]
type BindMode = Literal["ro", "rw"]
type ForbidMode = Literal["all", "rw"]


def check_no_nul(value: str, *, field: str) -> str:
    """Validate that ``value`` is a ``str`` containing no NUL bytes."""
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a str, got {type(value).__name__}")
    if "\x00" in value:
        from .errors import ConfigurationError

        raise ConfigurationError(f"{field} must not contain NUL")
    return value


def normalize_absolute_path(value: StrPath, *, field: str) -> Path:
    """Expand ``~``, normalize ``.``/``..``, and require an absolute ``str`` path."""
    from .errors import ConfigurationError

    raw = os.fspath(value)
    if not isinstance(raw, str):
        raise ConfigurationError(f"{field} must be a str path, not {type(raw).__name__}")
    check_no_nul(raw, field=field)
    expanded = os.path.expanduser(raw)
    normalized = os.path.normpath(expanded)
    path = Path(normalized)
    if not path.is_absolute():
        raise ConfigurationError(f"{field} must be absolute: {raw!r}")
    return path


def check_bind_mode(mode: str, *, field: str = "bind mode") -> BindMode:
    """Validate that ``mode`` is ``'ro'`` or ``'rw'``."""
    from .errors import ConfigurationError

    if mode == "ro":
        return "ro"
    if mode == "rw":
        return "rw"
    raise ConfigurationError(f"{field} must be 'ro' or 'rw', got {mode!r}")


def check_forbid_mode(mode: str, *, field: str = "forbid mode") -> ForbidMode:
    """Validate that ``mode`` is ``'all'`` or ``'rw'``."""
    from .errors import ConfigurationError

    if mode == "all":
        return "all"
    if mode == "rw":
        return "rw"
    raise ConfigurationError(f"{field} must be 'all' or 'rw', got {mode!r}")
