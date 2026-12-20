# Writing Profiles & Features

[English](profiles.md) | [中文](profiles.zh.md) · [Back to README](../../README.md)

This guide explains how to write `bwrap-run` profiles, choose a `HOME` strategy,
use built-in presets and features, and share your own reusable features.

## Profile Layout & Search Paths

A profile is either a single Python file or a package directory containing `__init__.py`:

```text
<root>/
├── omp.py
└── agy/
    ├── __init__.py
    └── prompt.py
```

By default, `bwrap-run --profile <name>` searches:

1. Any directory passed via `--profiles DIR` (repeatable).
2. `$XDG_CONFIG_HOME/bwrap-run/profiles` (fallback: `~/.config/bwrap-run/profiles`).
3. `/usr/share/bwrap-run/profiles`.
4. Built-in profiles bundled inside `bwrap_run` (`minimal`, `minimal-network`) — lowest precedence, so a user or system profile with the same name overrides them.

You can also load a profile directly without searching via `--profile-path PATH`.

Every profile must export a single function:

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

## Choosing a `HOME` Strategy

Call `ctx.set_home(...)` exactly once in `configure(ctx)` (unless overridden from the CLI):

```python
# Ephemeral tmpfs home (wiped when the process exits)
ctx.set_home(Home.tmpfs("/home/anonymous", size=512 * 1024 * 1024))

# Persistent isolated home stored at the default per-profile path
ctx.set_home(Home.bind(ctx.host.home))

# Persistent isolated home stored at an explicit host directory
ctx.set_home(Home.bind("/home/morn", host_path="/data/agy-home"))
```

When `host_path` is omitted in `Home.bind(...)`, `bwrap-run` uses `ctx.profile.default_home_dir`:

```text
$XDG_DATA_HOME/bwrap-run/homes/<profile>
# fallback: ~/.local/share/bwrap-run/homes/<profile>
```

Default home directories are created lazily right before launching `bwrap` with mode `0700`.
Running `--inspect` or `--print-args` never creates directories on the host.

## Built-in Presets (`bwrap_run.presets`)

Presets bundle common features and settings. They are standard `Feature` objects
that can be passed directly to `ctx.use(...)`:

| Preset | Includes |
| --- | --- |
| `presets.minimal()` | `RuntimeMounts`, `TmpDirs`, `Workdir` |
| `presets.standard(include_opt=True)` | `minimal()` + `SystemDirs` (no `/etc`) |
| `presets.safe_etc()` | `SafeEtc` + `Accounts` (current user, `root`, `nobody`, `nogroup`) |
| `presets.agent_base(proxy=None, include_agents=True, include_opt=True, use_default_proxy=True)` | `standard()` + `safe_etc()` + `HomeLocal` + `EnvBase` + `UserInfo` + optional `SharedAgents` + `ctx.share_net()` + optional proxy (`ProxyFromHost()` by default) |

Pass `use_default_proxy=False` to disable proxy passthrough, or `proxy=features.net.FixedProxy("http://127.0.0.1:9870")` to substitute a fixed proxy.

## Built-in Features (`bwrap_run.features`)

| Module | Features |
| --- | --- |
| `system` | `SystemDirs`, `RuntimeMounts`, `TmpDirs`, `SafeEtc`, `Accounts`, `HomeLocal`, `Workdir`, `EnvBase`, `UserInfo` |
| `net` | `ProxyFromHost(default_no_proxy="localhost,127.0.0.1")`, `FixedProxy(url, no_proxy="localhost,127.0.0.1")` |
| `desktop` | `Fonts(cache="ro")`, `Wayland()`, `X11()` |
| `devices` | `Gpu()`, `Kvm()` |
| `security` | `ReadOnlyPaths(*paths, optional=True)` |
| `agents` | `SharedAgents()` |
| `toolchains.golang` | `Go(cache="ro", include_bin=True)` |
| `toolchains.latex` | `Latex(cache="ro")` |
| `toolchains.lean` | `Lean(mode="ro")` |
| `toolchains.node` | `Node(cache="ro")` |
| `toolchains.python` | `Pip(cache="ro")`, `Uv(cache="ro")` |
| `toolchains.rust` | `Rust(cache="ro")` |

Toolchain caches default to **`ro`** to prevent a compromised sandbox from poisoning
host caches. Pass `cache="rw"` (or `mode="rw"` for `Lean`) when you explicitly want
writable shared caches.

## Writing Custom Features

A feature is any object with a `name: str` attribute and an `apply(self, ctx: Context) -> None`
method. No base class is required. Using a frozen slotted dataclass keeps features concise
and immutable:

```python
from dataclasses import dataclass
from bwrap_run import Context


@dataclass(frozen=True, slots=True)
class LocalProxy:
    url: str = "http://127.0.0.1:9870"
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

### Sharing Personal Features (`bwrap_run.user`)

Place reusable features under `~/.config/bwrap-run/features/`:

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

Import them from any profile via `bwrap_run.user`:

```python
from bwrap_run.user.local_proxy import LocalProxy
```

You can pass additional shared feature directories with `--features DIR` (repeatable).

## Common Recipes

### Pass host environment variables

```python
ctx.env.pass_from_host("OPENAI_API_KEY", "ANTHROPIC_API_KEY")
ctx.env.default("TERM", "xterm-256color")
ctx.env.prepend("PATH", "/custom/bin", sep=":")
```

### Mount extra paths

```python
ctx.bind("/path/on/host", mode="ro")                         # same path inside sandbox
ctx.bind("/path/on/host", "/path/in/sandbox", mode="rw")
ctx.bind("/optional/path", mode="ro", optional=True)         # skip if missing on host
ctx.bind_data(b"hello\n", "/etc/custom.conf", mode="ro")     # in-memory file via memfd
```

### Protect subdirectories inside the workspace

```python
ctx.use(features.security.ReadOnlyPaths(".env", ".git", "pyproject.toml"))
```

### Bypass `PathGuard` for an explicit mount

If you intentionally need to bind a path blocked by default rules (see
[Shims & Configuration](shims-and-config.md)), pass `allow_unsafe=True`:

```python
ctx.bind(ctx.host.home / ".config/gh", mode="ro", allow_unsafe=True)
```
