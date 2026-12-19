"""Human-readable diagnostic formatter for LaunchPlan (--inspect)."""

from __future__ import annotations

import re
import shlex
from typing import assert_never

from .ops import (
    BindOp,
    DataBindOp,
    DevBindOp,
    DevOp,
    DirOp,
    ExtraArgsOp,
    Op,
    ProcOp,
    RemountRoOp,
    SymlinkOp,
    TmpfsOp,
)
from .plan import LaunchPlan

_SECRET_ENV_RE = re.compile(r"(KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH)", re.IGNORECASE)


def _format_op(op: Op, *, show_data: bool) -> tuple[str, str, str]:
    match op:
        case BindOp(mode=mode, source=source, destination=dest, optional=optional, owner=owner):
            opt = "?" if optional else ""
            kind = f"bind:{mode}{opt}"
            detail = f"{dest} <- {source}" if source != dest else str(dest)
            return kind, detail, owner
        case DataBindOp(mode=mode, destination=dest, data=data, owner=owner):
            kind = f"data:{mode}"
            detail = f"{dest} ({len(data)} bytes)"
            if show_data:
                preview = data.decode("utf-8", errors="replace").replace("\n", "\\n")
                if len(preview) > 80:
                    preview = preview[:77] + "..."
                detail = f"{detail} = {preview!r}"
            return kind, detail, owner
        case DevBindOp(source=source, destination=dest, optional=optional, owner=owner):
            opt = "?" if optional else ""
            detail = f"{dest} <- {source}" if source != dest else str(dest)
            return f"dev{opt}", detail, owner
        case TmpfsOp(destination=dest, size=size, owner=owner):
            size_part = f" (size={size})" if size is not None else ""
            return "tmpfs", f"{dest}{size_part}", owner
        case DirOp(destination=dest, owner=owner):
            return "dir", str(dest), owner
        case SymlinkOp(target=target, destination=dest, owner=owner):
            return "symlink", f"{dest} -> {target}", owner
        case ProcOp(destination=dest, owner=owner):
            return "proc", str(dest), owner
        case DevOp(destination=dest, owner=owner):
            return "dev", str(dest), owner
        case RemountRoOp(destination=dest, owner=owner):
            return "remount-ro", str(dest), owner
        case ExtraArgsOp(args=args, owner=owner):
            return "extra", " ".join(args), owner
        case _:
            assert_never(op)


def format_inspect(
    plan: LaunchPlan,
    *,
    show_secrets: bool = False,
    show_data: bool = False,
) -> str:
    """Format ``plan`` as a readable diagnostic report."""
    lines: list[str] = []
    lines.append("=== bwrap-run inspect ===")
    lines.append(f"Profile:     {plan.profile.name} (root: {plan.profile.root})")
    lines.append(f"Invoked as:  {plan.profile.invoked_as}")
    lines.append(f"Command:     {shlex.join(plan.command)}")
    lines.append(f"Chdir:       {plan.chdir}")

    if plan.home.kind == "tmpfs":
        size_note = f", size={plan.home.size}" if plan.home.size is not None else ""
        lines.append(f"HOME:        tmpfs -> {plan.home.sandbox_path}{size_note}")
    else:
        default_note = " (default, lazy-create)" if plan.create_default_home else ""
        lines.append(
            f"HOME:        bind {plan.home.host_path} -> {plan.home.sandbox_path}{default_note}"
        )

    lines.append(
        f"Flags:       share_net={plan.share_net} "
        f"disable_userns={plan.disable_userns} "
        f"new_session={plan.new_session} "
        f"hostname={plan.hostname or '-'}"
    )

    if plan.features:
        lines.append(f"Features:    {', '.join(plan.features)}")
    else:
        lines.append("Features:    (none)")

    lines.append("")
    lines.append(f"--- Operations ({len(plan.ops)}, topological order) ---")
    if plan.ops:
        rows = [_format_op(op, show_data=show_data) for op in plan.ops]
        kind_w = max(len(r[0]) for r in rows)
        for kind, detail, owner in rows:
            lines.append(f"  {kind:<{kind_w}}  {detail}  [{owner}]")
    else:
        lines.append("  (none)")

    lines.append("")
    lines.append(f"--- Environment ({len(plan.env)}) ---")
    if plan.env:
        name_w = max(len(name) for name, _ in plan.env)
        for name, value in plan.env:
            display = "<REDACTED>" if (not show_secrets and _SECRET_ENV_RE.search(name)) else value
            owner = plan.env_owners.get(name, "unknown")
            lines.append(f"  {name:<{name_w}} = {display}  [{owner}]")
    else:
        lines.append("  (none)")

    lines.append("")
    lines.append("--- Preview command ---")
    preview = list(plan.preview_argv())
    if not show_secrets:
        i = 0
        while i < len(preview) - 2:
            if preview[i] == "--setenv" and _SECRET_ENV_RE.search(preview[i + 1]):
                preview[i + 2] = "<REDACTED>"
                i += 3
                continue
            i += 1
    lines.append(f"  {shlex.join(preview)}")
    return "\n".join(lines)
