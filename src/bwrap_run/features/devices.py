"""Hardware device passthrough features."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..context import Context

_NVIDIA_FIXED: tuple[str, ...] = (
    "/dev/nvidiactl",
    "/dev/nvidia-modeset",
    "/dev/nvidia-uvm",
    "/dev/nvidia-uvm-tools",
    "/dev/nvidia-caps",
    "/dev/dri",
)


@dataclass(frozen=True, slots=True)
class Gpu:
    """Pass through NVIDIA (multi-GPU safe) and DRM device nodes."""

    name: str = "gpu"

    def apply(self, ctx: Context) -> None:
        dev_dir = Path("/dev")
        nvidia_cards = sorted(
            str(p)
            for p in (dev_dir.glob("nvidia[0-9]*") if dev_dir.is_dir() else ())
        )
        for device in (*nvidia_cards, *_NVIDIA_FIXED):
            ctx.dev_bind(device, optional=True)


@dataclass(frozen=True, slots=True)
class Kvm:
    """Pass through ``/dev/kvm`` when present."""

    name: str = "kvm"

    def apply(self, ctx: Context) -> None:
        ctx.dev_bind("/dev/kvm", optional=True)
