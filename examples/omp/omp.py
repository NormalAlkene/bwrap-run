"""OMP runtime paths, state directory, and API credentials."""

from __future__ import annotations

from dataclasses import dataclass

from bwrap_run import Context


@dataclass(frozen=True, slots=True)
class OmpApp:
    """Bind host ``~/.bun`` (ro), ``~/.omp`` (rw), and pass OMP API keys."""

    name: str = "omp"

    def apply(self, ctx: Context) -> None:
        host_bun = ctx.host.home / ".bun"
        target_bun = ctx.home.sandbox_path / ".bun"
        host_state = ctx.host.home / ".omp"
        target_state = ctx.home.sandbox_path / ".omp"

        ctx.bind(host_bun, target_bun, mode="ro", optional=True)
        ctx.bind(host_state, target_state, mode="rw", optional=True)

        if (host_bun / "bin").is_dir():
            ctx.env.prepend("PATH", str(target_bun / "bin"), sep=":")

        ctx.env.pass_from_host(
            "ANTHROPIC_API_KEY",
            "OPENAI_API_KEY",
            "GEMINI_API_KEY",
        )
