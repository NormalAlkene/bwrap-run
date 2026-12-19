"""Compose the sandbox system prompt into OMP's APPEND_SYSTEM.md."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bwrap_run import ConfigurationError, Context

PROMPT_ASSET = Path(__file__).resolve().parent / "sandbox-agent-prompt.md"


@dataclass(frozen=True, slots=True)
class OmpPrompt:
    """Overlay ``APPEND_SYSTEM.md`` with host content plus sandbox facts."""

    name: str = "omp_prompt"

    def apply(self, ctx: Context) -> None:
        if not PROMPT_ASSET.is_file():
            raise ConfigurationError(f"missing sandbox prompt asset: {PROMPT_ASSET}")

        host_target = ctx.host.home / ".omp" / "agent" / "APPEND_SYSTEM.md"
        sandbox_target = ctx.home.sandbox_path / ".omp" / "agent" / "APPEND_SYSTEM.md"

        existing = host_target.read_text(encoding="utf-8") if host_target.is_file() else ""
        asset = PROMPT_ASSET.read_text(encoding="utf-8")
        content = f"{existing}\n{asset}" if existing else asset
        ctx.bind_data(content, sandbox_target, mode="ro")
