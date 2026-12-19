"""Command-line interface and argv[0] shim auto-dispatcher for bwrap-run."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .config import AppConfig, load_app_config
from .context import Context
from .errors import BwrapRunError, ConfigurationError
from .guard import PathGuard
from .home import Home, HomeSpec
from .host import HostEnv
from .inspect_fmt import format_inspect
from .loader import (
    ProfileListing,
    ProfileLoader,
    ProfileResolver,
    ResolvedProfile,
    default_feature_roots,
    default_profile_roots,
)
from .plan import LaunchPlan, ProfileInfo
from .runner import execute
from .shim import list_shims, resolve_real_executable, sync_shims

_LAUNCHER_NAMES = frozenset({"bwrap-run", "__main__.py", "-c", ""})


def _safe_home_slug(profile_name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", profile_name).strip("._-") or "profile"


def _split_command(raw_argv: Sequence[str]) -> tuple[list[str], list[str]]:
    """Split CLI arguments on the first ``--`` separator."""
    args_list = list(raw_argv)
    if "--" in args_list:
        idx = args_list.index("--")
        return args_list[:idx], args_list[idx + 1 :]
    return args_list, []


def _build_main_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bwrap-run",
        description="Run a command inside a bubblewrap sandbox defined by a Python profile.",
    )
    parser.add_argument("--profile", metavar="NAME", help="profile name to resolve")
    parser.add_argument(
        "--profiles",
        metavar="DIR",
        action="append",
        default=[],
        type=Path,
        help="additional profile search directory (repeatable)",
    )
    parser.add_argument(
        "--features",
        metavar="DIR",
        action="append",
        default=[],
        type=Path,
        help="additional shared user features directory for bwrap_run.user (repeatable)",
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
        help="override the profile's HOME strategy",
    )
    parser.add_argument(
        "--sandbox-home-path",
        metavar="PATH",
        type=Path,
        help="override sandbox HOME path (used with --home)",
    )
    parser.add_argument(
        "--host-home-path",
        metavar="PATH",
        type=Path,
        help="override host directory bound as HOME (used with --home bind)",
    )
    parser.add_argument(
        "--home-size",
        metavar="BYTES",
        type=int,
        help="override tmpfs HOME size in bytes (used with --home tmpfs)",
    )
    parser.add_argument(
        "--inspect",
        action="store_true",
        help="print a diagnostic report of the LaunchPlan and exit without executing",
    )
    parser.add_argument(
        "--show-secrets",
        action="store_true",
        help="do not redact secret-looking environment variables in --inspect output",
    )
    parser.add_argument(
        "--show-data",
        action="store_true",
        help="include previews of bind_data payloads in --inspect output",
    )
    parser.add_argument(
        "--print-args",
        action="store_true",
        help="print the preview bwrap argument vector as JSON and exit",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _parse_home_override(
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
) -> HomeSpec | None:
    has_any = any(
        value is not None
        for value in (args.home, args.sandbox_home_path, args.host_home_path, args.home_size)
    )
    if not has_any:
        return None
    if args.home is None:
        parser.error("--home is required when overriding HOME options")
    if args.sandbox_home_path is None:
        parser.error("--sandbox-home-path is required when using --home")
    if args.home == "tmpfs":
        if args.host_home_path is not None:
            parser.error("--host-home-path is only valid with --home bind")
        return Home.tmpfs(args.sandbox_home_path, size=args.home_size)
    if args.home_size is not None:
        parser.error("--home-size is only valid with --home tmpfs")
    return Home.bind(args.sandbox_home_path, host_path=args.host_home_path)


def _print_listings(listings: Sequence[ProfileListing]) -> None:
    if not listings:
        return
    width = max(len(item.name) for item in listings)
    for item in listings:
        suffix = " (shadowed)" if item.shadowed else ""
        print(f"{item.name:<{width}}  {item.path}{suffix}")


def _build_plan(
    *,
    host: HostEnv,
    config: AppConfig,
    resolved: ResolvedProfile,
    feature_roots: Sequence[Path],
    command: Sequence[str],
    invoked_as: str,
    pinned_home: HomeSpec | None,
) -> LaunchPlan:
    module = ProfileLoader.load(resolved, feature_roots=feature_roots, allow_reload=True)
    profile_info = ProfileInfo(
        name=resolved.name,
        root=resolved.root,
        default_home_dir=host.data_dir / "homes" / _safe_home_slug(resolved.name),
        invoked_as=invoked_as,
        command=tuple(command),
    )
    guard = PathGuard.default_for(
        host,
        resolved.root,
        extra_forbid_all=config.forbid_all,
        extra_forbid_rw=config.forbid_rw,
    )
    ctx = Context(
        host=host,
        profile=profile_info,
        guard=guard,
        pinned_home=pinned_home,
    )
    module.configure(ctx)
    return ctx.build()


def _run_plan(
    plan: LaunchPlan,
    *,
    inspect: bool,
    print_args: bool,
    show_secrets: bool = False,
    show_data: bool = False,
) -> int:
    if inspect:
        print(format_inspect(plan, show_secrets=show_secrets, show_data=show_data))
        return 0
    if print_args:
        print(json.dumps(list(plan.preview_argv()), indent=2, ensure_ascii=False))
        return 0
    sys.stdout.flush()
    sys.stderr.flush()
    execute(plan)


def _run_shim_subcommand(args: Sequence[str], host: HostEnv, config: AppConfig) -> int:
    parser = argparse.ArgumentParser(prog="bwrap-run shim")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("sync", help="synchronize symlinks in shims/ from apps.toml")
    sub.add_parser("list", help="list installed shim symlinks")
    parsed = parser.parse_args(list(args))

    shims_dir = host.data_dir / "shims"
    if parsed.action == "list":
        entries = list_shims(shims_dir)
        if not entries:
            return 0
        width = max(len(name) for name, _ in entries)
        for name, target in entries:
            profile = config.shims.get(name, name)
            print(f"{name:<{width}}  -> {target}  (profile: {profile})")
        return 0

    found = shutil.which("bwrap-run")
    target = Path(found) if found is not None else Path(sys.argv[0])
    result = sync_shims(config, shims_dir=shims_dir, target_executable=target)
    if result.created:
        print(f"created: {', '.join(result.created)}")
    if result.updated:
        print(f"updated: {', '.join(result.updated)}")
    if result.removed:
        print(f"removed: {', '.join(result.removed)}")
    if not (result.created or result.updated or result.removed):
        print(f"shims up to date ({len(result.unchanged)} entries)")
    return 0


def _run_shim_dispatch(
    invoked_as: str,
    target_args: Sequence[str],
    *,
    host: HostEnv,
    config: AppConfig,
) -> int:
    profile_name = config.shims.get(invoked_as, invoked_as)
    shims_dir = host.data_dir / "shims"
    real_exe = resolve_real_executable(
        invoked_as,
        shims_dir=shims_dir,
        path_env=host.environ.get("PATH", ""),
        self_executable=Path(sys.argv[0]),
    )
    command = [str(real_exe), *target_args]
    resolved = ProfileResolver.resolve(profile_name, default_profile_roots(host))
    plan = _build_plan(
        host=host,
        config=config,
        resolved=resolved,
        feature_roots=default_feature_roots(host),
        command=command,
        invoked_as=invoked_as,
        pinned_home=None,
    )
    return _run_plan(
        plan,
        inspect=host.environ.get("BWRAP_RUN_INSPECT") == "1",
        print_args=host.environ.get("BWRAP_RUN_PRINT_ARGS") == "1",
    )


def _is_shim_invocation(prog: str | None) -> bool:
    if not prog or " " in prog:
        return False
    name = Path(prog).name
    return name not in _LAUNCHER_NAMES


def main(argv: Sequence[str] | None = None, *, prog: str | None = None) -> int:
    """Entry point supporting explicit CLI, ``shim`` subcommand, and argv[0] dispatch."""
    raw_args = list(sys.argv[1:] if argv is None else argv)
    invoked_prog = sys.argv[0] if prog is None else prog

    try:
        host = HostEnv.from_system()
        config = load_app_config(host)

        if _is_shim_invocation(invoked_prog):
            invoked_as = Path(invoked_prog).name
            return _run_shim_dispatch(invoked_as, raw_args, host=host, config=config)

        if raw_args and raw_args[0] == "shim":
            return _run_shim_subcommand(raw_args[1:], host, config)

        option_args, command = _split_command(raw_args)
        parser = _build_main_parser()
        args = parser.parse_args(option_args)

        if args.list_profiles:
            if args.profile is not None or args.profile_path is not None:
                parser.error(
                    "--list-profiles cannot be combined with --profile or --profile-path"
                )
            _print_listings(
                ProfileResolver.list_profiles(default_profile_roots(host, args.profiles))
            )
            return 0

        if (args.profile is None) == (args.profile_path is None):
            parser.error("exactly one of --profile or --profile-path is required")
        if not command:
            parser.error("no command specified (pass it after --)")

        pinned_home = _parse_home_override(parser, args)

        if args.profile_path is not None:
            resolved = ProfileResolver.resolve_path(args.profile_path)
        else:
            resolved = ProfileResolver.resolve(
                args.profile,
                default_profile_roots(host, args.profiles),
            )

        feature_roots = default_feature_roots(host, args.features)
        plan = _build_plan(
            host=host,
            config=config,
            resolved=resolved,
            feature_roots=feature_roots,
            command=command,
            invoked_as="bwrap-run",
            pinned_home=pinned_home,
        )
        return _run_plan(
            plan,
            inspect=args.inspect,
            print_args=args.print_args,
            show_secrets=args.show_secrets,
            show_data=args.show_data,
        )
    except ConfigurationError as exc:
        print(f"bwrap-run: {exc}", file=sys.stderr)
        return 2
    except BwrapRunError as exc:
        print(f"bwrap-run: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"bwrap-run: {exc}", file=sys.stderr)
        return 1
