"""OMP state, runtime paths, and API credentials."""

from bwrap_run.api import Context


def configure(ctx: Context) -> None:
    host_home = ctx.host_real_home_path()
    sandbox_home = ctx.sandbox_home_path()

    host_bun = host_home / ".bun"
    target_bun = sandbox_home / ".bun"
    host_state = host_home / ".omp"
    target_state = sandbox_home / ".omp"

    ctx.bind("ro", host_bun, target_bun)
    ctx.bind("rw", host_state, target_state)

    ctx.env.prepend("PATH", str(target_bun / "bin"), sep=":")
    ctx.env.pass_from_host(
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
    )

    (host_state / "agent").mkdir(parents=True, exist_ok=True)
