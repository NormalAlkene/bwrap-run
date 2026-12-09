"""Bundled OMP agent profile."""

from bwrap_run.api import Context
from bwrap_run.fragments import (
    accounts,
    agents,
    disable_userns,
    env_base,
    env_netproxy,
    env_userinfo,
    fonts,
    golang,
    gpu,
    latex,
    lean,
    mount_homelocal,
    mount_runtime,
    mount_system,
    mount_tmp,
    mount_workdir,
    node,
    pip,
    rustup,
    share_net,
)

from . import omp, prompt


def configure(ctx: Context) -> None:
    disable_userns.configure(ctx)

    env_userinfo.configure(ctx)
    mount_system.configure(ctx)
    mount_homelocal.configure(ctx)
    mount_runtime.configure(ctx)
    mount_tmp.configure(ctx)
    mount_workdir.configure(ctx)
    env_base.configure(ctx)
    env_netproxy.configure(ctx)
    share_net.configure(ctx)

    omp.configure(ctx)
    prompt.configure(ctx)
    agents.configure(ctx)

    fonts.configure(ctx)
    golang.configure(ctx)
    gpu.configure(ctx)
    latex.configure(ctx)
    lean.configure(ctx)
    node.configure(ctx)
    accounts.configure(ctx)
    pip.configure(ctx)
    rustup.configure(ctx)
