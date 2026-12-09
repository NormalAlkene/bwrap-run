"""Go module and build caches."""

import os
import shutil
import subprocess
from pathlib import Path

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    host_home = ctx.host_real_home_path()
    sandbox_home = ctx.sandbox_home_path()

    source_module_cache = host_home / ".cache" / "gomod"
    target_module_cache = sandbox_home / ".cache" / "gomod"
    source_build_cache = host_home / ".cache" / "goimports"
    target_build_cache = sandbox_home / ".cache" / "goimports"
    build_value = str(source_build_cache)

    go = shutil.which("go")
    if go is not None:
        result = subprocess.run(
            [go, "env", "GOMODCACHE", "GOCACHE"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            values = result.stdout.splitlines()
            if values and values[0]:
                source_module_cache = Path(values[0]).expanduser()
            if len(values) > 1 and values[1]:
                build_value = values[1]

    ctx.env.set("GOMODCACHE", str(target_module_cache))
    if build_value == "off":
        ctx.env.set("GOCACHE", "off")
    else:
        source_build_cache = Path(build_value).expanduser()
        ctx.env.set("GOCACHE", str(target_build_cache))
        ctx.bind(
            "rw",
            source_build_cache,
            target_build_cache,
            optional=True,
        )
    ctx.bind(
        "rw",
        source_module_cache,
        target_module_cache,
        optional=True,
    )
    ctx.env.set("GOPROXY", os.environ.get("GOPROXY", ""))
