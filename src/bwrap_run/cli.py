"""Command-line interface for bwrap-run."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .api import Context
from .errors import BwrapRunError, ConfigurationError
from .loader import (
    ProfileListing,
    default_profile_roots,
    list_profiles,
    load_profile,
    resolve_profile,
    resolve_profile_path,
)
from .runner import build_launch, close_data_fds, execute


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bwrap-run",
        description=(
            "Run a command inside a bubblewrap sandbox defined by a Python profile."
        ),
    )
    parser.add_argument(
        "--profile",
        metavar="NAME",
        help=(
            "profile name to resolve through --profiles directories, the user "
            "config directory, /usr/share, and bundled profiles"
        ),
    )
    parser.add_argument(
        "--profiles",
        metavar="DIR",
        action="append",
        default=[],
        type=Path,
        help="additional profile search directory; may be repeated",
    )
    parser.add_argument(
        "--profile-path",
        metavar="PATH",
        type=Path,
        help="load a profile directly from a .py file or package directory",
    )
    parser.add_argument(
        "--list-profiles",
        action="store_true",
        help="list profiles visible through the search path and exit",
    )
    parser.add_argument(
        "--home",
        choices=("tmpfs", "bind"),
        help="HOME provider: tmpfs or bind; required when running a command",
    )
    parser.add_argument(
        "--sandbox-home-path",
        metavar="PATH",
        type=Path,
        help="absolute HOME path inside the sandbox; required when running a command",
    )
    parser.add_argument(
        "--host-home-path",
        metavar="PATH",
        type=Path,
        help="host directory bound as HOME for --home bind",
    )
    parser.add_argument(
        "--print-args",
        action="store_true",
        help="print the generated bwrap argument vector as JSON and exit",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        metavar="COMMAND",
        help="command to run inside the sandbox, usually after --",
    )
    return parser


def _normalized_absolute(raw: Path, field: str) -> Path:
    path = Path(raw).expanduser()
    if "\x00" in str(path):
        raise ConfigurationError(f"{field} must not contain NUL")
    path = Path(os.path.normpath(str(path)))
    if not path.is_absolute():
        raise ConfigurationError(f"{field} must be absolute: {str(raw)!r}")
    return path


def _sandbox_home_path(raw: Path) -> Path:
    path = _normalized_absolute(raw, "--sandbox-home-path")
    if path == Path("/"):
        raise ConfigurationError("--sandbox-home-path cannot be /")
    forbidden = (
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
    for parent in forbidden:
        if path == parent or path.is_relative_to(parent):
            raise ConfigurationError(
                f"--sandbox-home-path must not be inside {parent}"
            )
    return path


def _validate_host_home(path: Path, *, create: bool) -> Path:
    if path.is_symlink():
        raise ConfigurationError(f"host home path must not be a symlink: {path}")
    resolved = path.resolve()
    if create and not resolved.exists():
        resolved.mkdir(mode=0o700)
        os.chmod(resolved, 0o700)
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


def _default_host_home(profile_name: str) -> Path:
    xdg = os.environ.get("XDG_DATA_HOME", "")
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local" / "share"
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", profile_name).strip("._-") or "profile"
    path = base / "bwrap-run" / "homes" / safe_name
    path.parent.mkdir(parents=True, exist_ok=True)
    return _validate_host_home(path, create=True)


def _print_listings(listings: Sequence[ProfileListing]) -> None:
    if not listings:
        return
    width = max(len(item.name) for item in listings)
    for item in listings:
        suffix = " (shadowed)" if item.shadowed else ""
        print(f"{item.name:<{width}}  {item.path}{suffix}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    command = list(args.command)
    if command and command[0] == "--":
        command.pop(0)

    try:
        if args.list_profiles:
            if args.profile is not None or args.profile_path is not None:
                parser.error(
                    "--list-profiles cannot be combined with --profile or --profile-path"
                )
            _print_listings(list_profiles(default_profile_roots(args.profiles)))
            return 0

        if (args.profile is None) == (args.profile_path is None):
            parser.error("exactly one of --profile or --profile-path is required")
        if not command:
            parser.error("no command specified")

        if args.profile_path is not None:
            resolved = resolve_profile_path(args.profile_path)
        else:
            resolved = resolve_profile(args.profile, default_profile_roots(args.profiles))

        if args.home is None:
            parser.error("--home is required")
        if args.sandbox_home_path is None:
            parser.error("--sandbox-home-path is required")

        sandbox_home = _sandbox_home_path(args.sandbox_home_path)
        if args.home == "tmpfs":
            if args.host_home_path is not None:
                parser.error("--host-home-path is only valid with --home bind")
            host_bind_home = None
        else:
            if args.host_home_path is None:
                host_bind_home = _default_host_home(resolved.name)
            else:
                host_home = _normalized_absolute(
                    args.host_home_path, "--host-home-path"
                )
                host_bind_home = _validate_host_home(host_home, create=False)

        module = load_profile(resolved)
        ctx = Context(
            sandbox_home_path=sandbox_home,
            host_bind_home_path=host_bind_home,
            host_real_home_path=Path.home(),
        )
        module.configure(ctx)
        launch = build_launch(ctx, command)

        if args.print_args:
            try:
                print(json.dumps(list(launch.argv), indent=2, ensure_ascii=False))
            finally:
                close_data_fds(launch)
            return 0

        sys.stdout.flush()
        sys.stderr.flush()
        execute(launch)
    except BwrapRunError as exc:
        print(f"bwrap-run: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"bwrap-run: {exc}", file=sys.stderr)
        return 1
