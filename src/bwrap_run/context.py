"""Public profile Context and Feature protocol."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from .env import Env
from .errors import ConfigurationError
from .guard import PathGuard
from .home import HomeSpec
from .host import HostEnv
from .ops import (
    BindOp,
    DataBindOp,
    DevBindOp,
    DevOp,
    DirOp,
    ExtraArgsOp,
    Op,
    ProcOp,
    RemountRoOp,
    SymlinkOp,
    TmpfsOp,
    sort_ops,
)
from .plan import LaunchPlan, ProfileInfo
from .types import (
    BindMode,
    ForbidMode,
    StrPath,
    check_bind_mode,
    check_no_nul,
    normalize_absolute_path,
)


@runtime_checkable
class Feature(Protocol):
    """Structural protocol satisfied by built-in features, presets, and user classes."""

    @property
    def name(self) -> str: ...

    def apply(self, ctx: Context) -> None: ...


@dataclass(frozen=True, slots=True)
class _TrackedValue[T]:
    value: T
    owner: str


class Context:
    """Sandbox configuration builder passed to ``configure(ctx)``.

    Noun objects:
      - ``ctx.host``: read-only host environment snapshot.
      - ``ctx.profile``: read-only profile and invocation metadata.
      - ``ctx.home``: resolved sandbox :class:`HomeSpec` (after ``set_home``).
      - ``ctx.env``: sandbox :class:`Env` table with owner tracking.
    """

    def __init__(
        self,
        *,
        host: HostEnv,
        profile: ProfileInfo,
        guard: PathGuard | None = None,
        pinned_home: HomeSpec | None = None,
    ) -> None:
        self.host: HostEnv = host
        self.profile: ProfileInfo = profile
        self.env: Env = Env(host.environ)
        self.guard: PathGuard = (
            guard if guard is not None else PathGuard.default_for(host, profile.root)
        )

        self._owner_stack: list[str] = ["profile"]
        self._applied_features: list[str] = []

        self._home: HomeSpec | None = None
        self._home_pinned: bool = False
        self._profile_home_called: bool = False
        self._create_default_home: bool = False

        self._ops: list[Op] = []
        self._destinations: dict[Path, tuple[int, str]] = {}

        self._share_net: _TrackedValue[bool] | None = None
        self._disable_userns: _TrackedValue[bool] | None = None
        self._new_session: _TrackedValue[bool] | None = None
        self._hostname: _TrackedValue[str] | None = None
        self._chdir: _TrackedValue[Path] | None = None
        self._proc_dest: _TrackedValue[Path] | None = None
        self._dev_dest: _TrackedValue[Path] | None = None

        if pinned_home is not None:
            resolved = self._resolve_home(pinned_home)
            self._home = resolved
            self._home_pinned = True
            with self.env.as_owner("cli"):
                self.env.set("HOME", str(resolved.sandbox_path))

    @property
    def _owner(self) -> str:
        return self._owner_stack[-1]

    @property
    def home(self) -> HomeSpec:
        """Return the active :class:`HomeSpec`. Raises if not yet set."""
        if self._home is None:
            raise ConfigurationError(
                "sandbox HOME is not configured; call ctx.set_home(Home.tmpfs(...) | Home.bind(...))"
            )
        return self._home

    def _resolve_home(self, spec: HomeSpec) -> HomeSpec:
        if spec.kind == "bind" and spec.host_path is None:
            self._create_default_home = True
            return HomeSpec(
                kind="bind",
                sandbox_path=spec.sandbox_path,
                host_path=self.profile.default_home_dir,
            )
        self._create_default_home = False
        return spec

    # -- Write-once --

    def set_home(self, spec: HomeSpec) -> None:
        """Set the sandbox HOME strategy (write-once).

        When the CLI pins a HOME override, the profile's first call to
        ``set_home`` yields silently; a second call still raises.
        """
        if not isinstance(spec, HomeSpec):
            raise ConfigurationError(f"set_home expects a HomeSpec, got {type(spec).__name__}")
        if self._home_pinned:
            if self._profile_home_called:
                raise ConfigurationError("set_home() cannot be called more than once")
            self._profile_home_called = True
            return
        if self._home is not None:
            raise ConfigurationError("set_home() cannot be called more than once")
        resolved = self._resolve_home(spec)
        self._home = resolved
        self._profile_home_called = True
        with self.env.as_owner(self._owner):
            self.env.set("HOME", str(resolved.sandbox_path))

    # -- Additive --

    def use(self, *features: Feature) -> None:
        """Apply one or more :class:`Feature` objects (additive)."""
        for feature in features:
            if not isinstance(feature, Feature):
                raise ConfigurationError(
                    f"object {feature!r} does not satisfy the Feature protocol "
                    "(expected .name: str and .apply(ctx) -> None)"
                )
            self._applied_features.append(feature.name)
            self._owner_stack.append(feature.name)
            try:
                with self.env.as_owner(feature.name):
                    feature.apply(self)
            finally:
                self._owner_stack.pop()

    def forbid_path(
        self,
        path: StrPath,
        *,
        mode: ForbidMode = "all",
        subtree: bool = True,
    ) -> None:
        """Add a host path restriction to :attr:`guard` (additive)."""
        self.guard.forbid(path, mode=mode, subtree=subtree)

    def extra_args(self, *args: str) -> None:
        """Append raw ``bwrap`` arguments as an escape hatch (additive)."""
        for arg in args:
            if not isinstance(arg, str):
                raise ConfigurationError(
                    f"extra_args values must be strings, got {type(arg).__name__}"
                )
            check_no_nul(arg, field="extra_args")
        if args:
            self._ops.append(ExtraArgsOp(tuple(args), owner=self._owner))

    # -- Additive (unique destination) --

    def _register_op(self, destination: Path, op: Op, *, replace: bool) -> None:
        if self._home is not None and destination == self._home.sandbox_path and not replace:
            raise ConfigurationError(
                f"destination {destination} is reserved for sandbox HOME; "
                "pass replace=True to override it explicitly"
            )
        existing = self._destinations.get(destination)
        if existing is not None:
            prev_index, prev_owner = existing
            if not replace:
                raise ConfigurationError(
                    f"destination {destination} is already mounted by {prev_owner!r}, "
                    f"conflicts with {self._owner!r}; pass replace=True to override it"
                )
            self._ops[prev_index] = op
            self._destinations[destination] = (prev_index, self._owner)
            return
        self._destinations[destination] = (len(self._ops), self._owner)
        self._ops.append(op)

    def bind(
        self,
        source: StrPath,
        destination: StrPath | None = None,
        *,
        mode: BindMode = "ro",
        optional: bool = False,
        replace: bool = False,
        allow_unsafe: bool = False,
    ) -> None:
        """Bind-mount a host path into the sandbox (unique destination)."""
        src = normalize_absolute_path(source, field="bind source")
        dst = (
            src
            if destination is None
            else normalize_absolute_path(destination, field="bind destination")
        )
        checked_mode = check_bind_mode(mode)
        self.guard.check_bind(src, checked_mode, allow_unsafe=allow_unsafe)
        self._register_op(
            dst,
            BindOp(checked_mode, src, dst, optional, self._owner),
            replace=replace,
        )

    def bind_data(
        self,
        data: bytes | bytearray | memoryview | str,
        destination: StrPath,
        *,
        mode: BindMode = "ro",
        replace: bool = False,
    ) -> None:
        """Mount in-memory bytes or UTF-8 text as a regular file (unique destination)."""
        if isinstance(data, str):
            payload = data.encode("utf-8")
        elif isinstance(data, (bytes, bytearray, memoryview)):
            payload = bytes(data)
        else:
            raise ConfigurationError(
                f"bind_data payload must be bytes-like or str, got {type(data).__name__}"
            )
        dst = normalize_absolute_path(destination, field="bind_data destination")
        checked_mode = check_bind_mode(mode)
        self._register_op(
            dst,
            DataBindOp(checked_mode, dst, payload, self._owner),
            replace=replace,
        )

    def dev_bind(
        self,
        source: StrPath,
        destination: StrPath | None = None,
        *,
        optional: bool = False,
        replace: bool = False,
    ) -> None:
        """Bind-mount a device node with device access (unique destination)."""
        src = normalize_absolute_path(source, field="dev_bind source")
        dst = (
            src
            if destination is None
            else normalize_absolute_path(destination, field="dev_bind destination")
        )
        self._register_op(
            dst,
            DevBindOp(src, dst, optional, self._owner),
            replace=replace,
        )

    def tmpfs(
        self,
        destination: StrPath,
        *,
        size: int | None = None,
        replace: bool = False,
    ) -> None:
        """Mount a fresh tmpfs at ``destination`` (unique destination)."""
        dst = normalize_absolute_path(destination, field="tmpfs destination")
        if size is not None and (isinstance(size, bool) or size <= 0):
            raise ConfigurationError("tmpfs size must be a positive integer")
        self._register_op(
            dst,
            TmpfsOp(dst, size, self._owner),
            replace=replace,
        )

    def dir(self, destination: StrPath, *, replace: bool = False) -> None:
        """Create an empty directory at ``destination`` (unique destination)."""
        dst = normalize_absolute_path(destination, field="dir destination")
        self._register_op(dst, DirOp(dst, self._owner), replace=replace)

    def symlink(
        self,
        target: str,
        destination: StrPath,
        *,
        replace: bool = False,
    ) -> None:
        """Create a symlink at ``destination`` pointing to ``target`` (unique destination)."""
        check_no_nul(target, field="symlink target")
        dst = normalize_absolute_path(destination, field="symlink destination")
        self._register_op(dst, SymlinkOp(target, dst, self._owner), replace=replace)

    def remount_ro(self, destination: StrPath) -> None:
        """Remount an already-mounted destination as read-only (runs after mounts)."""
        dst = normalize_absolute_path(destination, field="remount_ro destination")
        self._ops.append(RemountRoOp(dst, self._owner))

    # -- Idempotent or conflict --

    def _set_flag[T](
        self,
        current: _TrackedValue[T] | None,
        value: T,
        label: str,
    ) -> _TrackedValue[T]:
        if current is not None:
            if current.value != value:
                raise ConfigurationError(
                    f"{label} conflict: {current.owner!r} set {current.value!r}, "
                    f"but {self._owner!r} set {value!r}"
                )
            return current
        return _TrackedValue(value, self._owner)

    def proc(self, destination: StrPath = "/proc") -> None:
        """Mount procfs at ``destination`` (idempotent on same path, conflict otherwise)."""
        dst = normalize_absolute_path(destination, field="proc destination")
        if self._proc_dest is None:
            self._proc_dest = _TrackedValue(dst, self._owner)
            self._register_op(dst, ProcOp(dst, self._owner), replace=False)
            return
        self._proc_dest = self._set_flag(self._proc_dest, dst, "proc")

    def dev(self, destination: StrPath = "/dev") -> None:
        """Mount minimal devtmpfs at ``destination`` (idempotent on same path, conflict otherwise)."""
        dst = normalize_absolute_path(destination, field="dev destination")
        if self._dev_dest is None:
            self._dev_dest = _TrackedValue(dst, self._owner)
            self._register_op(dst, DevOp(dst, self._owner), replace=False)
            return
        self._dev_dest = self._set_flag(self._dev_dest, dst, "dev")

    def share_net(self) -> None:
        """Share the host network namespace (idempotent; conflicts with isolate_net)."""
        self._share_net = self._set_flag(self._share_net, True, "network namespace")

    def isolate_net(self) -> None:
        """Isolate the network namespace (idempotent; conflicts with share_net)."""
        self._share_net = self._set_flag(self._share_net, False, "network namespace")

    def disable_userns(self) -> None:
        """Disable nested user namespaces (idempotent; conflicts with allow_userns)."""
        self._disable_userns = self._set_flag(self._disable_userns, True, "userns")

    def allow_userns(self) -> None:
        """Allow nested user namespaces (idempotent; conflicts with disable_userns)."""
        self._disable_userns = self._set_flag(self._disable_userns, False, "userns")

    def new_session(self) -> None:
        """Create a new terminal session inside the sandbox (idempotent)."""
        self._new_session = self._set_flag(self._new_session, True, "new_session")

    def hostname(self, value: str) -> None:
        """Set sandbox UTS hostname (idempotent on same value, conflict otherwise)."""
        check_no_nul(value, field="hostname")
        self._hostname = self._set_flag(self._hostname, value, "hostname")

    def chdir(self, path: StrPath) -> None:
        """Set sandbox working directory (idempotent on same path, conflict otherwise)."""
        dst = normalize_absolute_path(path, field="chdir")
        self._chdir = self._set_flag(self._chdir, dst, "chdir")

    # -- Build --

    def build(self) -> LaunchPlan:
        """Compile this context into a pure, immutable :class:`LaunchPlan`."""
        home = self.home  # raises if unset
        if not self.profile.command:
            raise ConfigurationError("no command specified")
        for arg in self.profile.command:
            check_no_nul(arg, field="command argument")

        all_ops: list[Op] = []
        if home.kind == "tmpfs":
            all_ops.append(TmpfsOp(home.sandbox_path, home.size, owner="home"))
        else:
            assert home.host_path is not None
            all_ops.append(
                BindOp("rw", home.host_path, home.sandbox_path, False, owner="home")
            )
        all_ops.extend(self._ops)

        with self.env.as_owner("engine"):
            self.env.default("BWRAP_RUN_SANDBOX", "1")

        ordered_ops = sort_ops(all_ops)
        chdir = self._chdir.value if self._chdir is not None else self.host.cwd

        return LaunchPlan(
            profile=self.profile,
            home=home,
            ops=ordered_ops,
            env=self.env.items(),
            env_owners=self.env.owners(),
            features=tuple(self._applied_features),
            share_net=self._share_net.value if self._share_net is not None else False,
            disable_userns=(
                self._disable_userns.value if self._disable_userns is not None else False
            ),
            new_session=self._new_session.value if self._new_session is not None else False,
            hostname=self._hostname.value if self._hostname is not None else None,
            chdir=chdir,
            command=self.profile.command,
            create_default_home=self._create_default_home,
        )
