"""Profile discovery, trust checks, and module loading.

Profiles are loaded from explicit file paths.  The loader never modifies
``sys.path``; package profiles receive a package specification so relative
imports and ``__file__``-relative resources work normally.  Modules are
registered in ``sys.modules`` before their top-level code runs, which is
required by dataclasses, forward references, and pickle.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Sequence

from .errors import ProfileError

PROFILE_NAME_RE = re.compile(r"[a-z][a-z0-9_]*\Z")

_MODULE_PREFIX = "bwrap_run_profile_"


@dataclass(frozen=True)
class ResolvedProfile:
    """A profile entry point together with the directory trusted for it."""

    name: str
    entry: Path
    package_dir: Path | None
    root: Path


@dataclass(frozen=True)
class ProfileListing:
    """One profile visible through the search path."""

    name: str
    path: Path
    root: Path
    shadowed: bool


def default_profile_roots(extra: Sequence[Path] = ()) -> list[Path]:
    """Return profile search roots in priority order.

    Explicit ``--profiles`` directories come first, then the user XDG config
    directory, then the system directory.
    """
    xdg = os.environ.get("XDG_CONFIG_HOME", "")
    config_home = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".config"

    candidates = [Path(path).expanduser() for path in extra]
    candidates.append(config_home / "bwrap-run" / "profiles")
    candidates.append(Path("/usr/share/bwrap-run/profiles"))

    roots: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        root = candidate.resolve()
        if root not in seen:
            seen.add(root)
            roots.append(root)
    return roots


def resolve_profile(name: str, roots: Sequence[Path]) -> ResolvedProfile:
    """Resolve ``name`` against ``roots`` using the documented precedence."""
    if not PROFILE_NAME_RE.fullmatch(name):
        raise ProfileError(
            f"invalid profile name {name!r}; expected [a-z][a-z0-9_]*"
        )

    searched: list[Path] = []
    for raw_root in roots:
        root = Path(raw_root).expanduser().resolve()
        searched.append(root)
        if not root.is_dir():
            continue

        package = (root / name).resolve()
        single = (root / f"{name}.py").resolve()

        if package.is_dir():
            if single.is_file():
                raise ProfileError(
                    f"profile {name!r} is ambiguous in {root}: "
                    f"both {name}/ and {name}.py exist"
                )
            entry = package / "__init__.py"
            if not entry.is_file():
                raise ProfileError(
                    f"profile directory {package} is missing __init__.py"
                )
            if not entry.resolve().is_relative_to(root):
                raise ProfileError(
                    f"profile {name!r} resolves outside {root}: {entry}"
                )
            return ResolvedProfile(name, entry, package, root)

        if single.is_file():
            if not single.is_relative_to(root):
                raise ProfileError(
                    f"profile {name!r} resolves outside {root}: {single}"
                )
            return ResolvedProfile(name, single, None, root)

    locations = ", ".join(str(path) for path in searched)
    raise ProfileError(f"profile {name!r} not found; searched: {locations}")


def resolve_profile_path(raw_path: str | os.PathLike[str]) -> ResolvedProfile:
    """Resolve a profile from an explicit file or package path."""
    path = Path(raw_path).expanduser().resolve()

    if path.is_dir():
        entry = path / "__init__.py"
        if not entry.is_file():
            raise ProfileError(f"profile directory {path} is missing __init__.py")
        return ResolvedProfile(path.name, entry, path, path.parent)

    if not path.is_file():
        raise ProfileError(f"profile path does not exist: {path}")
    if path.suffix != ".py":
        raise ProfileError(f"profile file must end in .py: {path}")
    return ResolvedProfile(path.stem, path, None, path.parent)


def list_profiles(roots: Sequence[Path]) -> list[ProfileListing]:
    """List resolvable profiles in search order."""
    listings: list[ProfileListing] = []
    seen: set[str] = set()

    for raw_root in roots:
        root = Path(raw_root).expanduser().resolve()
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir(), key=lambda path: path.name):
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                name = entry.name
                path = entry
                if not (entry / "__init__.py").is_file():
                    continue
            elif entry.is_file() and entry.suffix == ".py":
                name = entry.stem
                path = entry
            else:
                continue
            if not PROFILE_NAME_RE.fullmatch(name):
                continue
            shadowed = name in seen
            listings.append(ProfileListing(name, path, root, shadowed))
            seen.add(name)

    return listings


def _check_path_permissions(path: Path) -> None:
    info = path.stat()
    if info.st_uid not in (os.geteuid(), 0):
        raise ProfileError(
            f"{path} is owned by uid {info.st_uid}, not the current user or root"
        )
    if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ProfileError(f"{path} is writable by group or others")


def _check_chain(path: Path, stop: Path) -> None:
    if not path.is_relative_to(stop):
        raise ProfileError(f"{path} is outside {stop}")
    current = path
    while True:
        _check_path_permissions(current)
        if current == stop:
            return
        current = current.parent


def _check_trust(profile: ResolvedProfile) -> None:
    root = profile.root.resolve()
    entry = profile.entry.resolve()

    if not entry.is_relative_to(root):
        raise ProfileError(f"profile entry {entry} is outside {root}")
    _check_chain(entry, root)

    if profile.package_dir is None:
        return

    package = profile.package_dir.resolve()
    if not package.is_relative_to(root):
        raise ProfileError(f"profile package {package} is outside {root}")

    for dirpath, dirnames, filenames in os.walk(package, followlinks=False):
        base = Path(dirpath)
        for name in dirnames + filenames:
            path = base / name
            if path.is_symlink():
                target = path.resolve()
                if not target.is_file():
                    raise ProfileError(
                        f"profile symlink {path} must point to a regular file"
                    )
                if target.is_relative_to(root):
                    _check_chain(target, root)
                else:
                    _check_chain(target, Path("/"))
                continue

            resolved = path.resolve()
            if not resolved.is_relative_to(root):
                raise ProfileError(f"profile file {resolved} is outside {root}")
            _check_path_permissions(resolved)


def _module_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")
    return slug or "profile"


def load_profile(profile: ResolvedProfile) -> ModuleType:
    """Load a resolved profile and return the imported module."""
    _check_trust(profile)

    digest = hashlib.sha256(str(profile.entry).encode("utf-8")).hexdigest()[:12]
    module_name = f"{_MODULE_PREFIX}{_module_slug(profile.name)}_{digest}"
    if module_name in sys.modules:
        raise ProfileError(f"profile module is already loaded: {module_name}")

    spec = importlib.util.spec_from_file_location(
        module_name,
        profile.entry,
        submodule_search_locations=(
            [str(profile.package_dir)] if profile.package_dir is not None else None
        ),
    )
    if spec is None or spec.loader is None:
        raise ProfileError(f"cannot create an import specification for {profile.entry}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module

    # Keep profile directories clean and read-only-friendly.
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)

    if not callable(getattr(module, "configure", None)):
        raise ProfileError(f"{profile.entry} does not define configure(ctx)")
    return module
