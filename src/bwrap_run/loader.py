"""Profile discovery, trust auditing, and isolated module loading.

Responsibilities are cleanly separated into:
- :class:`ProfileResolver` — searching and listing profiles.
- :class:`TrustPolicy` — owner and permission auditing (755/644, skipping
  ``__pycache__`` and ``.git``, rejecting symlinked directories).
- :class:`ProfileLoader` — registering ``bwrap_run.user`` for shared user
  features and loading profile modules without mutating ``sys.path``.
"""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import os
import re
import stat
import sys
import types
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .errors import ProfileError
from .host import HostEnv

PROFILE_NAME_RE = re.compile(r"[a-z][a-z0-9_-]*\Z")
SYSTEM_PROFILES_DIR = Path("/usr/share/bwrap-run/profiles")
SYSTEM_FEATURES_DIR = Path("/usr/share/bwrap-run/features")
BUILTIN_PROFILES_DIR = Path(__file__).resolve().parent / "builtin_profiles"

_MODULE_PREFIX = "bwrap_run_profile_"
_USER_NS_NAME = "bwrap_run.user"
_SKIP_DIRS = frozenset({"__pycache__", ".git"})


@dataclass(frozen=True, slots=True)
class ResolvedProfile:
    """A resolved profile entry point together with its trust root."""

    name: str
    entry: Path
    package_dir: Path | None
    root: Path
    raw_path: Path | None = None


@dataclass(frozen=True, slots=True)
class ProfileListing:
    """One profile visible through the search path."""

    name: str
    path: Path
    root: Path
    shadowed: bool


def default_profile_roots(host: HostEnv, extra: Sequence[Path] = ()) -> list[Path]:
    """Return profile search roots in precedence order."""
    candidates = [Path(p).expanduser() for p in extra]
    candidates.append(host.config_dir / "profiles")
    candidates.append(SYSTEM_PROFILES_DIR)
    candidates.append(BUILTIN_PROFILES_DIR)
    return _dedupe_roots(candidates)


def default_feature_roots(host: HostEnv, extra: Sequence[Path] = ()) -> list[Path]:
    """Return shared user feature search roots in precedence order."""
    candidates = [Path(p).expanduser() for p in extra]
    candidates.append(host.config_dir / "features")
    candidates.append(SYSTEM_FEATURES_DIR)
    return _dedupe_roots(candidates)


def _dedupe_roots(candidates: Sequence[Path]) -> list[Path]:
    roots: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        root = candidate.resolve()
        if root not in seen:
            seen.add(root)
            roots.append(root)
    return roots


class ProfileResolver:
    """Discovers profiles by name or explicit path."""

    @staticmethod
    def resolve(name: str, roots: Sequence[Path]) -> ResolvedProfile:
        if not PROFILE_NAME_RE.fullmatch(name):
            raise ProfileError(
                f"invalid profile name {name!r}; expected [a-z][a-z0-9_-]*"
            )

        searched: list[Path] = []
        for raw_root in roots:
            root = Path(raw_root).expanduser().resolve()
            searched.append(root)
            if not root.is_dir():
                continue

            raw_package = root / name
            raw_single = root / f"{name}.py"

            if raw_package.is_symlink() and raw_package.is_dir():
                raise ProfileError(f"profile directory must not be a symlink: {raw_package}")

            package = raw_package.resolve()
            single = raw_single.resolve()

            if package.is_dir():
                if single.is_file():
                    raise ProfileError(
                        f"profile {name!r} is ambiguous in {root}: "
                        f"both {name}/ and {name}.py exist"
                    )
                entry = package / "__init__.py"
                if not entry.is_file():
                    raise ProfileError(f"profile directory {package} is missing __init__.py")
                if not entry.resolve().is_relative_to(root):
                    raise ProfileError(f"profile {name!r} resolves outside {root}: {entry}")
                return ResolvedProfile(name, entry, package, root, raw_path=raw_package)

            if raw_single.exists() or single.is_file():
                if not single.is_file():
                    raise ProfileError(f"profile file does not exist: {raw_single}")
                if not single.is_relative_to(root):
                    raise ProfileError(f"profile {name!r} resolves outside {root}: {single}")
                return ResolvedProfile(name, single, None, root, raw_path=raw_single)

        locations = ", ".join(str(path) for path in searched)
        raise ProfileError(f"profile {name!r} not found; searched: {locations}")

    @staticmethod
    def resolve_path(raw_path: str | os.PathLike[str]) -> ResolvedProfile:
        expanded = Path(raw_path).expanduser()
        if expanded.is_symlink() and expanded.is_dir():
            raise ProfileError(f"profile directory must not be a symlink: {expanded}")

        path = expanded.resolve()
        if path.is_dir():
            entry = path / "__init__.py"
            if not entry.is_file():
                raise ProfileError(f"profile directory {path} is missing __init__.py")
            return ResolvedProfile(path.name, entry, path, path.parent, raw_path=expanded)

        if not path.is_file():
            raise ProfileError(f"profile path does not exist: {path}")
        if path.suffix != ".py":
            raise ProfileError(f"profile file must end in .py: {path}")
        return ResolvedProfile(path.stem, path, None, path.parent, raw_path=expanded)

    @staticmethod
    def list_profiles(roots: Sequence[Path]) -> list[ProfileListing]:
        listings: list[ProfileListing] = []
        seen: set[str] = set()

        for raw_root in roots:
            root = Path(raw_root).expanduser().resolve()
            if not root.is_dir():
                continue
            for entry in sorted(root.iterdir(), key=lambda p: p.name):
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    name = entry.name
                    if not (entry / "__init__.py").is_file():
                        continue
                elif entry.is_file() and entry.suffix == ".py":
                    name = entry.stem
                else:
                    continue
                if not PROFILE_NAME_RE.fullmatch(name):
                    continue
                listings.append(ProfileListing(name, entry, root, name in seen))
                seen.add(name)

        return listings


class TrustPolicy:
    """Validates ownership and permissions (755/644) for profiles and user features."""

    @staticmethod
    def check_permissions(path: Path) -> None:
        info = path.stat()
        if info.st_uid not in (os.geteuid(), 0):
            raise ProfileError(
                f"{path} is owned by uid {info.st_uid}, not the current user or root"
            )
        if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise ProfileError(f"{path} is writable by group or others")

    @classmethod
    def check_chain(cls, path: Path, stop: Path) -> None:
        if not path.is_relative_to(stop):
            raise ProfileError(f"{path} is outside {stop}")
        current = path
        while True:
            cls.check_permissions(current)
            if current == stop:
                return
            current = current.parent

    @classmethod
    def check_tree(cls, root: Path, directory: Path) -> None:
        """Recursively verify a directory tree, skipping ``__pycache__`` and ``.git``."""
        root_resolved = root.resolve()
        dir_resolved = directory.resolve()
        if not dir_resolved.is_relative_to(root_resolved):
            raise ProfileError(f"directory {dir_resolved} is outside {root_resolved}")
        cls.check_chain(dir_resolved, root_resolved)

        for dirpath, dirnames, filenames in os.walk(dir_resolved, followlinks=False):
            # Prune non-code metadata directories in place.
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            base = Path(dirpath)
            for name in dirnames + filenames:
                path = base / name
                if path.is_symlink():
                    target = path.resolve()
                    if not target.is_file():
                        raise ProfileError(
                            f"symlink {path} must point to a regular file, not a directory"
                        )
                    stop = root_resolved if target.is_relative_to(root_resolved) else Path("/")
                    cls.check_chain(target, stop)
                    continue
                resolved = path.resolve()
                if not resolved.is_relative_to(root_resolved):
                    raise ProfileError(f"path {resolved} is outside {root_resolved}")
                cls.check_permissions(resolved)

    @classmethod
    def check_profile(cls, profile: ResolvedProfile) -> None:
        if profile.raw_path is not None and profile.raw_path.is_symlink():
            if profile.raw_path.is_dir():
                raise ProfileError(f"profile directory must not be a symlink: {profile.raw_path}")
        root = profile.root.resolve()
        entry = profile.entry.resolve()
        if not entry.is_relative_to(root):
            raise ProfileError(f"profile entry {entry} is outside {root}")
        cls.check_chain(entry, root)
        if profile.package_dir is not None:
            cls.check_tree(root, profile.package_dir)


class ProfileLoader:
    """Loads profiles and registers trusted ``bwrap_run.user`` feature directories."""

    @staticmethod
    def _configure_user_namespace(feature_roots: Sequence[Path]) -> None:
        trusted_paths: list[str] = []
        for raw_root in feature_roots:
            root = Path(raw_root).expanduser().resolve()
            if not root.is_dir():
                continue
            TrustPolicy.check_tree(root, root)
            trusted_paths.append(str(root))

        if not trusted_paths:
            sys.modules.pop(_USER_NS_NAME, None)
            return

        ns_module = types.ModuleType(_USER_NS_NAME)
        ns_module.__package__ = _USER_NS_NAME
        ns_module.__path__ = trusted_paths
        spec = importlib.machinery.ModuleSpec(_USER_NS_NAME, loader=None, is_package=True)
        spec.submodule_search_locations = trusted_paths
        ns_module.__spec__ = spec
        sys.modules[_USER_NS_NAME] = ns_module

    @staticmethod
    def _module_slug(name: str) -> str:
        slug = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")
        return slug or "profile"

    @classmethod
    def load(
        cls,
        profile: ResolvedProfile,
        *,
        feature_roots: Sequence[Path] = (),
        allow_reload: bool = False,
    ) -> types.ModuleType:
        TrustPolicy.check_profile(profile)
        cls._configure_user_namespace(feature_roots)

        digest = hashlib.sha256(str(profile.entry).encode("utf-8")).hexdigest()[:12]
        module_name = f"{_MODULE_PREFIX}{cls._module_slug(profile.name)}_{digest}"
        if module_name in sys.modules:
            if not allow_reload:
                raise ProfileError(f"profile module is already loaded: {module_name}")
            del sys.modules[module_name]

        spec = importlib.util.spec_from_file_location(
            module_name,
            profile.entry,
            submodule_search_locations=(
                [str(profile.package_dir)] if profile.package_dir is not None else None
            ),
        )
        if spec is None or spec.loader is None:
            raise ProfileError(f"cannot create import specification for {profile.entry}")

        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module

        old_dont_write = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(module_name, None)
            raise
        finally:
            sys.dont_write_bytecode = old_dont_write

        if not callable(getattr(module, "configure", None)):
            sys.modules.pop(module_name, None)
            raise ProfileError(f"{profile.entry} does not define configure(ctx)")
        return module
