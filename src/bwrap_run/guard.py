"""Built-in PathGuard for blocking dangerous host mounts."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .errors import SecurityError
from .host import HostEnv
from .types import BindMode, ForbidMode, StrPath, check_forbid_mode, normalize_absolute_path

_SYSTEM_DIRS: tuple[Path, ...] = (
    Path("/etc"),
    Path("/proc"),
    Path("/sys"),
    Path("/dev"),
)

_CREDENTIAL_SUBTREES: tuple[str, ...] = (
    ".ssh",
    ".gnupg",
    ".aws",
    ".kube",
    ".docker",
)


@dataclass(frozen=True, slots=True)
class ForbidRule:
    """One PathGuard rule."""

    path: Path
    mode: ForbidMode
    subtree: bool = True

    def matches(self, candidate: Path) -> bool:
        if self.subtree:
            return candidate == self.path or candidate.is_relative_to(self.path)
        return candidate == self.path


class PathGuard:
    """Enforces forbid_all and forbid_rw host path policies."""

    def __init__(self, rules: Sequence[ForbidRule] = ()) -> None:
        self._rules: list[ForbidRule] = list(rules)

    @classmethod
    def default_for(
        cls,
        host: HostEnv,
        profile_root: Path | None = None,
        *,
        extra_forbid_all: Sequence[Path] = (),
        extra_forbid_rw: Sequence[Path] = (),
    ) -> PathGuard:
        """Create the default baseline guard for ``host`` and ``profile_root``."""
        rules: list[ForbidRule] = [
            # Exact-only bans so subdirectories like ~/projects/foo remain allowed.
            ForbidRule(Path("/"), mode="all", subtree=False),
            ForbidRule(Path("/home"), mode="all", subtree=False),
            ForbidRule(host.home, mode="all", subtree=False),
            # Credential and root/boot subtrees are blocked for both ro and rw.
            ForbidRule(Path("/root"), mode="all", subtree=True),
            ForbidRule(Path("/boot"), mode="all", subtree=True),
        ]
        for rel in _CREDENTIAL_SUBTREES:
            rules.append(ForbidRule(host.home / rel, mode="all", subtree=True))

        # bwrap-run control planes & system dirs are blocked for rw (ro inspection allowed).
        rules.append(ForbidRule(host.config_dir, mode="rw", subtree=True))
        if profile_root is not None:
            rules.append(ForbidRule(profile_root, mode="rw", subtree=True))
        rules.append(ForbidRule(host.data_dir, mode="rw", subtree=False))
        rules.append(ForbidRule(host.data_dir / "shims", mode="rw", subtree=True))
        rules.append(ForbidRule(host.data_dir / "homes", mode="rw", subtree=False))
        for sys_dir in _SYSTEM_DIRS:
            rules.append(ForbidRule(sys_dir, mode="rw", subtree=True))

        for path in extra_forbid_all:
            rules.append(ForbidRule(path, mode="all", subtree=True))
        for path in extra_forbid_rw:
            rules.append(ForbidRule(path, mode="rw", subtree=True))

        return cls(rules)

    def forbid(
        self,
        path: StrPath,
        *,
        mode: ForbidMode = "all",
        subtree: bool = True,
    ) -> None:
        """Add a forbid rule (additive)."""
        normalized = normalize_absolute_path(path, field="forbidden path")
        checked_mode = check_forbid_mode(mode)
        self._rules.append(ForbidRule(normalized, mode=checked_mode, subtree=subtree))

    def rules(self) -> tuple[ForbidRule, ...]:
        """Return an immutable snapshot of all active rules."""
        return tuple(self._rules)

    def check_bind(
        self,
        source: Path,
        mode: BindMode,
        *,
        allow_unsafe: bool = False,
    ) -> None:
        """Verify that bind-mounting ``source`` with ``mode`` is permitted."""
        if allow_unsafe:
            return
        candidates = {source}
        if source.exists():
            candidates.add(source.resolve())
        for rule in self._rules:
            if rule.mode == "rw" and mode != "rw":
                continue
            for candidate in candidates:
                if rule.matches(candidate):
                    scope = "subtree" if rule.subtree else "exact path"
                    raise SecurityError(
                        f"refusing to {mode}-bind forbidden path {source} "
                        f"(matched {rule.mode} {scope} rule: {rule.path})"
                    )

    def check_workdir(self, cwd: Path, mode: BindMode) -> None:
        """Verify that ``cwd`` is safe to bind as the sandbox working directory."""
        candidates = {cwd}
        if cwd.exists():
            candidates.add(cwd.resolve())
        for sys_dir in _SYSTEM_DIRS:
            for candidate in candidates:
                if candidate == sys_dir or candidate.is_relative_to(sys_dir):
                    raise SecurityError(
                        f"refusing to mount system directory as workdir: {cwd}"
                    )
        self.check_bind(cwd, mode)
