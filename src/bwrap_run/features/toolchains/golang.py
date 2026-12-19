"""Go toolchain caches and user binaries."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ...context import Context
from ...types import BindMode


@dataclass(frozen=True, slots=True)
class Go:
    """Go module cache, build cache (default ``~/.cache/go-build``), and ``~/go/bin``."""

    cache: BindMode = "ro"
    include_bin: bool = True
    name: str = "go"

    def apply(self, ctx: Context) -> None:
        host_home = ctx.host.home
        sandbox_home = ctx.home.sandbox_path

        source_mod = host_home / "go" / "pkg" / "mod"
        target_mod = sandbox_home / ".cache" / "gomod"
        source_build: Path | None = host_home / ".cache" / "go-build"
        target_build = sandbox_home / ".cache" / "go-build"

        go_bin = shutil.which("go", path=ctx.host.environ.get("PATH"))
        if go_bin is not None:
            result = subprocess.run(
                [go_bin, "env", "GOMODCACHE", "GOCACHE"],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode == 0:
                lines = result.stdout.splitlines()
                if lines and lines[0]:
                    source_mod = Path(lines[0]).expanduser()
                if len(lines) > 1 and lines[1]:
                    source_build = None if lines[1] == "off" else Path(lines[1]).expanduser()

        ctx.env.set("GOMODCACHE", str(target_mod))
        ctx.bind(source_mod, target_mod, mode=self.cache, optional=True)

        if source_build is None:
            ctx.env.set("GOCACHE", "off")
        else:
            ctx.env.set("GOCACHE", str(target_build))
            ctx.bind(source_build, target_build, mode=self.cache, optional=True)

        if self.include_bin:
            host_go_bin = host_home / "go" / "bin"
            if host_go_bin.is_dir():
                target_go_bin = sandbox_home / "go" / "bin"
                ctx.bind(host_go_bin, target_go_bin, mode="ro")
                ctx.env.prepend("PATH", str(target_go_bin), sep=":")

        ctx.env.pass_from_host("GOPROXY")
