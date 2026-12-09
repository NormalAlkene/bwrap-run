"""NVIDIA and DRM device access."""

from bwrap_run.api import Context

DEVICES = (
    "/dev/nvidia0",
    "/dev/nvidiactl",
    "/dev/nvidia-modeset",
    "/dev/nvidia-uvm",
    "/dev/nvidia-uvm-tools",
    "/dev/nvidia-caps",
    "/dev/dri",
)


def configure(ctx: Context) -> None:
    for device in DEVICES:
        ctx.bwrap("--dev-bind-try", device, device)
