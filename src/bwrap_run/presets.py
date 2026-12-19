"""Composite preset features built directly on the Feature protocol."""

from __future__ import annotations

from dataclasses import dataclass, field

from .context import Context, Feature
from .features import agents, net, system


@dataclass(frozen=True, slots=True)
class MinimalPreset:
    """Minimal sandbox: ``/proc``, ``/dev``, ``/tmp``, ``/var/tmp``, and ``cwd``."""

    name: str = "preset:minimal"

    def apply(self, ctx: Context) -> None:
        ctx.use(
            system.RuntimeMounts(),
            system.TmpDirs(),
            system.Workdir(),
        )


@dataclass(frozen=True, slots=True)
class StandardPreset:
    """Standard Linux base: :class:`MinimalPreset` plus read-only system directories."""

    include_opt: bool = True
    name: str = "preset:standard"

    def apply(self, ctx: Context) -> None:
        ctx.use(
            MinimalPreset(),
            system.SystemDirs(include_opt=self.include_opt),
        )


@dataclass(frozen=True, slots=True)
class SafeEtcPreset:
    """Sanitized ``/etc`` subset plus synthesized ``passwd`` and ``group``."""

    name: str = "preset:safe_etc"

    def apply(self, ctx: Context) -> None:
        ctx.use(
            system.SafeEtc(),
            system.Accounts(),
        )


@dataclass(frozen=True, slots=True)
class AgentBasePreset:
    """Complete CLI AI agent base environment."""

    proxy: Feature | None = field(default_factory=net.ProxyFromHost)
    include_agents: bool = True
    include_opt: bool = True
    name: str = "preset:agent_base"

    def apply(self, ctx: Context) -> None:
        ctx.use(
            StandardPreset(include_opt=self.include_opt),
            SafeEtcPreset(),
            system.HomeLocal(),
            system.EnvBase(),
            system.UserInfo(),
        )
        if self.include_agents:
            ctx.use(agents.SharedAgents())
        ctx.share_net()
        if self.proxy is not None:
            ctx.use(self.proxy)


def minimal() -> Feature:
    """Return a preset mounting ``/proc``, ``/dev``, ``/tmp``, ``/var/tmp``, and ``cwd``."""
    return MinimalPreset()


def standard(*, include_opt: bool = True) -> Feature:
    """Return a preset adding read-only system directories (no ``/etc``)."""
    return StandardPreset(include_opt=include_opt)


def safe_etc() -> Feature:
    """Return a preset mounting sanitized ``/etc`` and synthesized accounts."""
    return SafeEtcPreset()


def agent_base(
    *,
    proxy: Feature | None = None,
    include_agents: bool = True,
    include_opt: bool = True,
    use_default_proxy: bool = True,
) -> Feature:
    """Return a full agent base preset.

    Pass ``proxy=...`` to override the default host proxy passthrough, or
    ``use_default_proxy=False`` to disable proxy variables entirely.
    """
    resolved_proxy: Feature | None
    if proxy is not None:
        resolved_proxy = proxy
    elif use_default_proxy:
        resolved_proxy = net.ProxyFromHost()
    else:
        resolved_proxy = None
    return AgentBasePreset(
        proxy=resolved_proxy,
        include_agents=include_agents,
        include_opt=include_opt,
    )
