"""Closed union of pure bwrap operation IR objects and topological sorting."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import assert_never

from .types import BindMode


@dataclass(frozen=True, slots=True)
class BindOp:
    mode: BindMode
    source: Path
    destination: Path
    optional: bool
    owner: str


@dataclass(frozen=True, slots=True)
class DataBindOp:
    mode: BindMode
    destination: Path
    data: bytes
    owner: str


@dataclass(frozen=True, slots=True)
class DevBindOp:
    source: Path
    destination: Path
    optional: bool
    owner: str


@dataclass(frozen=True, slots=True)
class TmpfsOp:
    destination: Path
    size: int | None
    owner: str


@dataclass(frozen=True, slots=True)
class DirOp:
    destination: Path
    owner: str


@dataclass(frozen=True, slots=True)
class SymlinkOp:
    target: str
    destination: Path
    owner: str


@dataclass(frozen=True, slots=True)
class ProcOp:
    destination: Path
    owner: str


@dataclass(frozen=True, slots=True)
class DevOp:
    destination: Path
    owner: str


@dataclass(frozen=True, slots=True)
class RemountRoOp:
    destination: Path
    owner: str


@dataclass(frozen=True, slots=True)
class ExtraArgsOp:
    args: tuple[str, ...]
    owner: str


type Op = (
    BindOp
    | DataBindOp
    | DevBindOp
    | TmpfsOp
    | DirOp
    | SymlinkOp
    | ProcOp
    | DevOp
    | RemountRoOp
    | ExtraArgsOp
)


def op_to_preview_args(op: Op) -> tuple[str, ...]:
    """Render an :data:`Op` to preview CLI arguments without allocating kernel fds."""
    match op:
        case BindOp(mode=mode, source=source, destination=dest, optional=optional):
            if mode == "ro":
                flag = "--ro-bind-try" if optional else "--ro-bind"
            else:
                flag = "--bind-try" if optional else "--bind"
            return (flag, str(source), str(dest))
        case DataBindOp(mode=mode, destination=dest):
            flag = "--ro-bind-data" if mode == "ro" else "--bind-data"
            return (flag, f"<memfd:{dest}>", str(dest))
        case DevBindOp(source=source, destination=dest, optional=optional):
            flag = "--dev-bind-try" if optional else "--dev-bind"
            return (flag, str(source), str(dest))
        case TmpfsOp(destination=dest, size=size):
            if size is not None:
                return ("--size", str(size), "--tmpfs", str(dest))
            return ("--tmpfs", str(dest))
        case DirOp(destination=dest):
            return ("--dir", str(dest))
        case SymlinkOp(target=target, destination=dest):
            return ("--symlink", target, str(dest))
        case ProcOp(destination=dest):
            return ("--proc", str(dest))
        case DevOp(destination=dest):
            return ("--dev", str(dest))
        case RemountRoOp(destination=dest):
            return ("--remount-ro", str(dest))
        case ExtraArgsOp(args=args):
            return args
        case _:
            assert_never(op)


def sort_ops(ops: Sequence[Op]) -> tuple[Op, ...]:
    """Sort operations stably so ancestors precede descendants.

    - Ordinary mount ops are ordered stably by ``(len(destination.parts), index)``.
    - ``RemountRoOp`` runs strictly after all ordinary mounts, ordered by depth.
    - ``ExtraArgsOp`` runs after mounts/remounts in declaration order.
    """
    mounts: list[tuple[int, int, Op]] = []
    remounts: list[tuple[int, int, RemountRoOp]] = []
    extras: list[ExtraArgsOp] = []

    for index, op in enumerate(ops):
        match op:
            case RemountRoOp():
                remounts.append((len(op.destination.parts), index, op))
            case ExtraArgsOp():
                extras.append(op)
            case (
                BindOp()
                | DataBindOp()
                | DevBindOp()
                | TmpfsOp()
                | DirOp()
                | SymlinkOp()
                | ProcOp()
                | DevOp()
            ):
                mounts.append((len(op.destination.parts), index, op))
            case _:
                assert_never(op)

    mounts.sort(key=lambda item: (item[0], item[1]))
    remounts.sort(key=lambda item: (item[0], item[1]))

    ordered: list[Op] = [item[2] for item in mounts]
    ordered.extend(item[2] for item in remounts)
    ordered.extend(extras)
    return tuple(ordered)
