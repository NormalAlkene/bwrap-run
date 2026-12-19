# bwrap-run

[English](README.md) | [中文](README.zh.md)

`bwrap-run` launches commands inside a [bubblewrap](https://github.com/containers/bubblewrap)
sandbox defined by Python profiles.

The launcher is intentionally small and has **zero runtime Python dependencies**.
It turns a Python profile into an immutable, pure-data `LaunchPlan`, enforces
deterministic mount ordering and resource-ownership conflict checks, and only
touches kernel resources (`memfd`, default home directory creation) right before
`execvp("bwrap", ...)`.

## Highlights

- **Pure planning vs. execution**: `Context.build()` produces a side-effect-free
  `LaunchPlan`. `--inspect` and `--print-args` never allocate `memfd`s or create
  host directories.
- **Composite `Feature` & `Preset` model**: no inheritance required (`typing.Protocol`),
  no fragile phase buckets. Presets are simply `Feature`s that compose other `Feature`s
  and call primitives directly.
- **Deterministic mount ordering**: mount operations are stably sorted by path depth
  (ancestors before descendants), `--remount-ro` runs strictly after all mounts, and
  sibling order is preserved.
- **Fail-fast ownership checks**: conflicting environment variables, duplicate mount
  destinations, and contradictory namespace flags raise `ConfigurationError` naming
  both conflicting owners.
- **Built-in `PathGuard`**: prevents accidentally mounting sensitive host directories
  or writable `bwrap-run` config/shim paths.
- **Symlink shim dispatch**: invoke `agy`, `codex`, `omp`, etc. directly via symlinks
  managed from `~/.config/bwrap-run/apps.toml` with automatic `PATH` recursion avoidance
  and full argument passthrough.
- **Diagnostic mode**: `--inspect` (or `BWRAP_RUN_INSPECT=1`) prints a readable summary
  of profile metadata, mounts, owners, and redacted environment variables.

## Requirements

- Linux with user namespaces enabled.
- Python 3.12 or newer.
- `bwrap` installed on the host (bubblewrap 0.8+ recommended for `--disable-userns`).

## Installation

```bash
uv tool install .        # isolated environment managed by uv
pipx install .           # isolated environment managed by pipx
pip install --user .     # user site-packages
```

For development:

```bash
uv sync
uv run bwrap-run --help
```

## Quick start

Run the included OMP example profile directly by path:

```bash
bwrap-run --profile-path examples/omp -- omp --continue
```

Inspect the resolved sandbox without launching `bwrap` or allocating any file descriptors:

```bash
bwrap-run --profile-path examples/omp --inspect -- omp --continue
```

Print the preview `bwrap` argument vector as JSON:

```bash
bwrap-run --profile-path examples/omp --print-args -- omp --continue
```

Override a profile's `HOME` strategy from the command line:

```bash
bwrap-run --profile agy --home tmpfs --sandbox-home-path /home/anonymous -- agy
bwrap-run --profile agy --home bind --sandbox-home-path /home/morn --host-home-path /data/agy-home -- agy
```

## Profile contract

A profile is either `<root>/<name>.py` or `<root>/<name>/__init__.py` exporting one function:

```python
from bwrap_run import Context, Home, features, presets


def configure(ctx: Context) -> None:
    ctx.set_home(Home.bind(ctx.host.home))
    ctx.use(
        presets.agent_base(),
        features.devices.Gpu(),
        features.toolchains.Node(),
        features.toolchains.Rust(),
    )
    ctx.env.pass_from_host("GEMINI_API_KEY")
```

## Context API

`Context` exposes four symmetrical noun objects and clean verb primitives.

### Noun objects

| Attribute | Type | Description |
| --- | --- | --- |
| `ctx.host` | `HostEnv` | Read-only host facts: `home`, `cwd`, `uid`, `gid`, `user`, `group`, `shell`, `environ`, `config_dir`, `data_dir` |
| `ctx.profile` | `ProfileInfo` | Read-only invocation info: `name`, `root`, `default_home_dir`, `invoked_as`, `command` |
| `ctx.home` | `HomeSpec` | Active sandbox `HOME` contract: `kind`, `sandbox_path`, `host_path`, `size` (available after `set_home()` or CLI override) |
| `ctx.env` | `Env` | Sandbox environment builder with owner tracking |

### `ctx.env`

| Method | Repeat-call semantics | Behavior |
| --- | --- | --- |
| `set(name, value)` | Write-once | Define a variable; raises `ConfigurationError` naming both owners if already set |
| `pass_from_host(*names)` | Write-once | Copy variables from `ctx.host.environ` when present (uses `set`) |
| `default(name, value)` | Additive | Define only if absent |
| `override(name, value)` | Additive | Define or replace unconditionally |
| `prepend(name, value, sep="")` | Additive | Prepend `value` + `sep` (empty existing value treated as absent) |
| `append(name, value, sep="")` | Additive | Append `sep` + `value` (empty existing value treated as absent) |
| `unset(name)` | Additive | Remove variable if present |
| `get(name)` | Read-only | Return current value or `None` |
| `owner_of(name)` | Read-only | Return the feature/profile owner name or `None` |

### Verb primitives and repeat-call semantics

Every verb records its active owner (the current `Feature.name` or `"profile"`):

| Category | Methods | Behavior |
| --- | --- | --- |
| **Additive** | `use(*features)`<br>`forbid_path(path, *, mode="all", subtree=True)`<br>`extra_args(*args)` | Repeated calls accumulate cleanly. |
| **Additive (unique destination)** | `bind(source, destination=None, *, mode="ro", optional=False, replace=False, allow_unsafe=False)`<br>`bind_data(data, destination, *, mode="ro", replace=False)`<br>`dev_bind(source, destination=None, *, optional=False, replace=False)`<br>`tmpfs(destination, *, size=None, replace=False)`<br>`dir(destination, *, replace=False)`<br>`symlink(target, destination, *, replace=False)`<br>`remount_ro(destination)` | Different destinations accumulate. Reusing the same destination raises `ConfigurationError` unless `replace=True`. |
| **Idempotent or conflict** | `share_net()` / `isolate_net()`<br>`disable_userns()` / `allow_userns()`<br>`new_session()`<br>`hostname(value)`<br>`chdir(path)`<br>`proc(destination="/proc")`<br>`dev(destination="/dev")` | Repeating the same setting is a no-op; a contradictory setting raises `ConfigurationError` naming both owners. |
| **Write-once** | `set_home(spec)` | Must be set once by the profile (unless pinned by CLI flags, in which case the first profile call yields silently; a second call still errors). |

`ctx.extra_args(*args)` is the raw escape hatch for `bwrap` options not modeled as first-class primitives.

### `Home`

`Home` is an immutable value object factory:

```python
Home.tmpfs("/home/anonymous", size=512 * 1024 * 1024)
Home.bind(ctx.host.home)                                # uses ctx.profile.default_home_dir
Home.bind("/home/morn", host_path="/data/agy-home")     # explicit host directory
```

`ctx.profile.default_home_dir` resolves to:

```text
$XDG_DATA_HOME/bwrap-run/homes/<profile>
# fallback: ~/.local/share/bwrap-run/homes/<profile>
```

Default directories are created lazily right before `execvp` with mode `0700`.

## Features & Presets

A `Feature` is any object matching the `Feature` protocol (no base class required):

```python
from dataclasses import dataclass
from bwrap_run import Context


@dataclass(frozen=True, slots=True)
class LocalProxy:
    url: str = "socks5h://127.0.0.1:9870"
    no_proxy: str = "localhost,127.0.0.1"
    name: str = "local_proxy"

    def apply(self, ctx: Context) -> None:
        for key in (
            "http_proxy", "https_proxy", "all_proxy",
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
        ):
            ctx.env.set(key, self.url)
        ctx.env.default("no_proxy", self.no_proxy)
        ctx.env.default("NO_PROXY", self.no_proxy)
```

### Categorized built-in features (`bwrap_run.features`)

| Module | Features |
| --- | --- |
| `system` | `SystemDirs`, `RuntimeMounts`, `TmpDirs`, `SafeEtc`, `Accounts`, `HomeLocal`, `Workdir`, `EnvBase`, `UserInfo` |
| `net` | `ProxyFromHost`, `FixedProxy` |
| `desktop` | `Fonts`, `Wayland`, `X11` |
| `devices` | `Gpu`, `Kvm` |
| `security` | `ReadOnlyPaths` |
| `agents` | `SharedAgents` |
| `toolchains.golang` | `Go(cache="ro", include_bin=True)` |
| `toolchains.latex` | `Latex(cache="ro")` |
| `toolchains.lean` | `Lean(mode="ro")` |
| `toolchains.node` | `Node(cache="ro")` |
| `toolchains.python` | `Pip(cache="ro")`, `Uv(cache="ro")` |
| `toolchains.rust` | `Rust(cache="ro")` |

Toolchain caches default to **`ro`** to prevent a compromised sandbox from poisoning host caches. Pass `cache="rw"` when you explicitly want writable shared caches.

### Composite presets (`bwrap_run.presets`)

Presets are regular `Feature` objects that compose other features and primitives:

| Preset | Includes |
| --- | --- |
| `presets.minimal()` | `RuntimeMounts`, `TmpDirs`, `Workdir` |
| `presets.standard()` | `minimal()` + `SystemDirs` (no `/etc`) |
| `presets.safe_etc()` | `SafeEtc` + `Accounts` (current user, `root`, `nobody`, `nogroup`) |
| `presets.agent_base(proxy=ProxyFromHost(), include_agents=True)` | `standard()` + `safe_etc()` + `HomeLocal` + `EnvBase` + `UserInfo` + optional `SharedAgents` + `ctx.share_net()` + optional `proxy` |

### User-shared features (`bwrap_run.user`)

Place reusable personal features in:

```text
~/.config/bwrap-run/
├── apps.toml
├── features/
│   └── local_proxy.py
└── profiles/
    ├── agy/
    │   ├── __init__.py
    │   └── prompt.py
    └── omp.py
```

Import them from any profile via the loader-managed `bwrap_run.user` namespace package (no `sys.path` mutation):

```python
from bwrap_run.user.local_proxy import LocalProxy
```

Extra feature directories can be supplied with `--features DIR`.

## Configuration manifest (`apps.toml`)

`$XDG_CONFIG_HOME/bwrap-run/apps.toml` (falling back to `~/.config/bwrap-run/apps.toml`, then `/usr/share/bwrap-run/apps.toml`):

```toml
[shims]
agy = "agy"
codex = "codex"
omp = "omp"
python3 = "pydev"

[security]
# Blocked for both ro and rw mounts (credential/privacy protection)
forbid_all = [
  "~/.password-store",
  "~/.config/gh",
]

# Blocked for rw mounts only; ro inspection remains allowed
forbid_rw = [
  "~/dotfiles",
]
```

## Shim auto-dispatch

Manage symlinks in `~/.local/share/bwrap-run/shims/`:

```bash
bwrap-run shim sync     # create/update symlinks from [shims] and prune stale ones
bwrap-run shim list     # list installed shims
```

Add `~/.local/share/bwrap-run/shims` near the front of your shell `PATH`. When invoked through a symlink whose name is not `bwrap-run`:

1. Looks up `argv[0]` basename in `[shims]` (falling back to a profile with the same name).
2. Resolves the real host executable from `PATH` while skipping the `shims/` directory to prevent recursion.
3. Passes **all** CLI flags (including `--help` and `--version`) untouched to the target command.
4. Honors environment switches:
   - `BWRAP_RUN_INSPECT=1` — print the diagnostic inspect report and exit.
   - `BWRAP_RUN_PRINT_ARGS=1` — print the preview argv as JSON and exit.

Inside the sandbox, `shims/` is never mounted, and `BWRAP_RUN_SANDBOX=1` is set by default.

## Security model

- **Baseline invariants**: `--clearenv`, `--unshare-all`, `--die-with-parent`, `--cap-drop ALL`.
- **`PathGuard`**:
  - `forbid_all` (exact): `/`, `/home`, `ctx.host.home`.
  - `forbid_all` (subtree): `~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.kube`, `~/.docker`, `/root`, `/boot`.
  - `forbid_rw` (subtree): `ctx.host.config_dir`, `ctx.profile.root`, `ctx.host.data_dir/shims`, `/etc`, `/proc`, `/sys`, `/dev`.
  - `forbid_rw` (exact): `ctx.host.data_dir`, `ctx.host.data_dir/homes`.
  - `Workdir` rejects system directories (`/etc`, `/proc`, `/sys`, `/dev`) regardless of mode.
  - Explicit escape hatch: `ctx.bind(..., allow_unsafe=True)`.
- **`TrustPolicy`**: profile and feature files must be owned by the current user or `root`, with group-write and other-write bits clear (`755`/`644`). `__pycache__` and `.git` directories are skipped. Symlinked directories are rejected.

## Development

```bash
uv sync
mypy --strict src tests
uv run python -m unittest discover -s tests -v
```
