# API Reference

[English](api.md) | [中文](api.zh.md) · [Back to README](../../README.md)

This reference documents the public `bwrap_run` API, `Context` semantics, the `Feature`
protocol, operation IR, `LaunchPlan`, and exception hierarchy.

## Public Exports (`bwrap_run.__all__`)

```python
from bwrap_run import (
    BwrapRunError,
    ConfigurationError,
    Context,
    Env,
    Feature,
    ForbidRule,
    Home,
    HomeSpec,
    HostEnv,
    LaunchError,
    LaunchPlan,
    PathGuard,
    ProfileError,
    ProfileInfo,
    SecurityError,
    __version__,
    features,
    presets,
)
```

## `Context` Noun Objects

| Attribute | Type | Fields |
| --- | --- | --- |
| `ctx.host` | `HostEnv` | `home: Path`, `cwd: Path`, `uid: int`, `gid: int`, `user: str`, `group: str`, `shell: str`, `environ: Mapping[str, str]`, `config_dir: Path`, `data_dir: Path` |
| `ctx.profile` | `ProfileInfo` | `name: str`, `root: Path`, `default_home_dir: Path`, `invoked_as: str`, `command: tuple[str, ...]` |
| `ctx.home` | `HomeSpec` | `kind: Literal["tmpfs", "bind"]`, `sandbox_path: Path`, `host_path: Path \| None`, `size: int \| None` (raises `ConfigurationError` if accessed before `set_home()`) |
| `ctx.env` | `Env` | Sandbox environment builder with owner tracking |
| `ctx.guard` | `PathGuard` | Active host-mount guard enforcing `forbid_all` and `forbid_rw` rules |

## `ctx.env` (`Env`)

| Method | Repeat-call semantics | Behavior |
| --- | --- | --- |
| `set(name, value)` | Write-once | Define a variable; raises `ConfigurationError` naming both owners if already set |
| `pass_from_host(*names)` | Write-once | Copy variables from `ctx.host.environ` when present (uses `set`) |
| `default(name, value)` | Additive | Define only if absent |
| `override(name, value)` | Additive | Define or replace unconditionally |
| `prepend(name, value, sep="")` | Additive | Prepend `value + sep` (empty existing value treated as absent) |
| `append(name, value, sep="")` | Additive | Append `sep + value` (empty existing value treated as absent) |
| `unset(name)` | Additive | Remove variable if present |
| `get(name)` | Read-only | Return current value or `None` |
| `owner_of(name)` | Read-only | Return the feature/profile owner name or `None` |

## `Context` Verb Primitives

Every verb records its active owner (the current `Feature.name` or `"profile"`):

| Category | Methods | Behavior |
| --- | --- | --- |
| **Additive** | `use(*features)`<br>`forbid_path(path, *, mode="all", subtree=True)`<br>`extra_args(*args)` | Repeated calls accumulate in order. |
| **Additive (unique destination)** | `bind(source, destination=None, *, mode="ro", optional=False, replace=False, allow_unsafe=False)`<br>`bind_data(data, destination, *, mode="ro", replace=False)`<br>`dev_bind(source, destination=None, *, optional=False, replace=False)`<br>`tmpfs(destination, *, size=None, replace=False)`<br>`dir(destination, *, replace=False)`<br>`symlink(target, destination, *, replace=False)`<br>`remount_ro(destination)` | Different destinations accumulate. Reusing the same destination raises `ConfigurationError` unless `replace=True`. |
| **Idempotent or conflict** | `share_net()` / `isolate_net()`<br>`disable_userns()` / `allow_userns()`<br>`new_session()`<br>`hostname(value)`<br>`chdir(path)`<br>`proc(destination="/proc")`<br>`dev(destination="/dev")` | Repeating the same setting is a no-op; a contradictory setting raises `ConfigurationError` naming both owners. |
| **Write-once** | `set_home(spec)` | Must be set once by the profile (unless pinned by CLI flags, in which case the first profile call yields silently; a second call still errors). |

`ctx.extra_args(*args)` is the raw escape hatch for `bwrap` flags not modeled as
first-class primitives.

## `Home` & `HomeSpec`

`Home` is a factory namespace that returns validated, immutable `HomeSpec` objects
(making invalid flag combinations unrepresentable):

```python
Home.tmpfs(sandbox_path: StrPath, *, size: int | None = None) -> HomeSpec
Home.bind(sandbox_path: StrPath, *, host_path: StrPath | None = None) -> HomeSpec
```

Validation invariants (`home.py`):

- `sandbox_path` must be absolute, cannot be `/`, and cannot be inside `/tmp`,
  `/var/tmp`, `/proc`, `/dev`, `/sys`, `/usr`, `/bin`, `/lib`, `/lib64`, or `/opt`.
- `tmpfs` rejects `host_path`; `size`, if provided, must be a positive `int` (not `bool`).
- `bind` rejects `size`; `host_path` cannot be `/`. If `host_path` is `None`,
  `Context.set_home()` resolves it to `ctx.profile.default_home_dir` and marks
  `LaunchPlan.create_default_home = True`.

## `Feature` Protocol & Composite Presets

```python
@runtime_checkable
class Feature(Protocol):
    @property
    def name(self) -> str: ...

    def apply(self, ctx: Context) -> None: ...
```

- Structural typing: any object exposing `name` and `apply(ctx)` satisfies `Feature`
  without inheriting from a base class.
- Composite pattern: `Preset` factories (`presets.minimal()`, `standard()`, `safe_etc()`,
  `agent_base()`) return regular `Feature` objects that call `ctx.use(...)` and `Context`
  primitives directly.

## Operation IR (`bwrap_run.ops`)

Closed union `Op`:

- `BindOp(mode, source, destination, optional, owner)`
- `DataBindOp(mode, destination, data, owner)`
- `DevBindOp(source, destination, optional, owner)`
- `TmpfsOp(destination, size, owner)`
- `DirOp(destination, owner)`
- `SymlinkOp(target, destination, owner)`
- `ProcOp(destination, owner)`
- `DevOp(destination, owner)`
- `RemountRoOp(destination, owner)`
- `ExtraArgsOp(args, owner)`

`op_to_preview_args(op)` uses exhaustive `match/case` with `assert_never` and renders
`DataBindOp` as `<memfd:<destination>>`.

## `LaunchPlan` (`bwrap_run.plan`)

Fields of the immutable `LaunchPlan`:

- `profile: ProfileInfo`
- `home: HomeSpec`
- `ops: tuple[Op, ...]` (already sorted by `ops.sort_ops()`)
- `env: tuple[tuple[str, str], ...]`
- `env_owners: Mapping[str, str]`
- `features: tuple[str, ...]`
- `share_net: bool`
- `disable_userns: bool`
- `new_session: bool`
- `hostname: str | None`
- `chdir: Path`
- `command: tuple[str, ...]`
- `create_default_home: bool`

Methods:

- `flag_args() -> tuple[str, ...]` — returns `BASE_ARGS` plus namespace/session flags.
- `preview_argv() -> tuple[str, ...]` — returns pure preview `argv` with `<memfd:...>`
  placeholders and zero kernel syscalls.

## Exception Hierarchy (`bwrap_run.errors`)

```text
BwrapRunError
├── ConfigurationError    # invalid profile/CLI configuration or owner conflict
│   └── SecurityError     # PathGuard or workdir security violation
├── ProfileError          # profile/feature missing, untrusted, or failed to load
└── LaunchError           # target executable or bwrap process could not be started
```
