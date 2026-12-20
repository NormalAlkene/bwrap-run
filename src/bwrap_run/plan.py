"""Pure immutable launch plan produced by Context.build()."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .home import HomeSpec
from .ops import Op, op_to_preview_args

BASE_ARGS: tuple[str, ...] = (
    "--clearenv",
    "--unshare-all",
    "--die-with-parent",
    "--cap-drop",
    "ALL",
)


@dataclass(frozen=True, slots=True)
class ProfileInfo:
    """Read-only metadata about the active profile and invocation."""

    name: str
    root: Path
    default_home_dir: Path
    invoked_as: str
    command: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LaunchPlan:
    """Pure side-effect-free description of a bwrap invocation."""

    profile: ProfileInfo
    home: HomeSpec
    ops: tuple[Op, ...]
    env: tuple[tuple[str, str], ...]
    env_owners: Mapping[str, str]
    features: tuple[str, ...]
    share_net: bool
    disable_userns: bool
    new_session: bool
    hostname: str | None
    chdir: Path
    command: tuple[str, ...]
    create_default_home: bool

    def flag_args(self) -> tuple[str, ...]:
        """Return baseline invariants plus structured namespace/session flags."""
        args: list[str] = list(BASE_ARGS)
        if self.share_net:
            args.append("--share-net")
        if self.disable_userns:
            args.extend(("--unshare-user", "--disable-userns", "--assert-userns-disabled"))
        if self.new_session:
            args.append("--new-session")
        if self.hostname is not None:
            args.extend(("--hostname", self.hostname))
        return tuple(args)

    def preview_argv(self) -> tuple[str, ...]:
        """Build a pure preview argv without creating any kernel file descriptors."""
        argv: list[str] = ["bwrap", *self.flag_args()]
        for op in self.ops:
            argv.extend(op_to_preview_args(op))
        for name, value in self.env:
            argv.extend(("--setenv", name, value))
        argv.extend(("--chdir", str(self.chdir), "--", *self.command))
        return tuple(argv)
