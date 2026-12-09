"""Compose the sandbox system prompt into OMP's APPEND_SYSTEM.md."""

from pathlib import Path

from bwrap_run.api import Context
from bwrap_run.errors import ConfigurationError

PROMPT_ASSET = Path(__file__).resolve().parent / "sandbox-agent-prompt.md"


def configure(ctx: Context) -> None:
    host_target = (
        ctx.host_real_home_path() / ".omp" / "agent" / "APPEND_SYSTEM.md"
    )
    sandbox_target = (
        ctx.sandbox_home_path() / ".omp" / "agent" / "APPEND_SYSTEM.md"
    )
    if not host_target.parent.is_dir():
        raise ConfigurationError(f"missing OMP agent directory: {host_target.parent}")
    if not PROMPT_ASSET.is_file():
        raise ConfigurationError(f"missing sandbox prompt asset: {PROMPT_ASSET}")

    existing = host_target.read_text(encoding="utf-8") if host_target.is_file() else ""
    content = existing + "\n" + PROMPT_ASSET.read_text(encoding="utf-8")
    ctx.bind_data(content.encode("utf-8"), sandbox_target, mode="ro")
