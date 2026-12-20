# bwrap-run

[English](README.md) | [中文](README.zh.md)

`bwrap-run` launches commands inside a [bubblewrap](https://github.com/containers/bubblewrap)
sandbox defined by Python profiles.

It has **zero runtime Python dependencies**, keeps profiles simple and declarative,
catches conflicting mounts or environment variables before launch, and lets you
transparently wrap CLI tools via `PATH` shims.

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

## Quick Start

### 1. Run a profile

Run the built-in `minimal` (offline) or `minimal-network` (shared host network) profile out of the box:

```bash
bwrap-run --profile minimal -- sh
bwrap-run --profile minimal-network -- sh
```

Or run the included example profile directly by path:

```bash
bwrap-run --profile-path examples/omp -- omp --continue
```

List profiles found in your search paths (`~/.config/bwrap-run/profiles`, `/usr/share/bwrap-run/profiles`, and built-in profiles):

```bash
bwrap-run --list-profiles
```

### 2. Write a minimal profile

Save `~/.config/bwrap-run/profiles/mytool.py`:

```python
from bwrap_run import Context, Home, features, presets


def configure(ctx: Context) -> None:
    ctx.set_home(Home.bind(ctx.host.home))
    ctx.use(
        presets.agent_base(),
        features.toolchains.Node(),
    )
    ctx.env.pass_from_host("GEMINI_API_KEY")
```

### 3. Wrap commands with shims

Define `[shims]` in `~/.config/bwrap-run/apps.toml`, then run:

```bash
bwrap-run shim sync
```

Add `~/.local/share/bwrap-run/shims` to the front of your `PATH` to invoke wrapped commands directly (see [Shims & Configuration](docs/guide/shims-and-config.md)).

### 4. Inspect a sandbox without running it

```bash
bwrap-run --profile-path examples/omp --inspect -- omp --continue
```

## Documentation

### User Guide

- [Writing Profiles & Features](docs/guide/profiles.md) — profile layout, `HOME` strategies, built-in presets/features, and custom shared features.
- [Shims & Configuration](docs/guide/shims-and-config.md) — `apps.toml`, `PATH` setup (bash/zsh/fish), shim dispatch behavior, and file permissions.
- [Debugging & CLI Overrides](docs/guide/debugging.md) — `--inspect`, `--print-args`, shim env switches, temporary `--home` overrides, and common errors.

### Developer & Agent Reference

- [Architecture & Security Model](docs/dev/architecture.md) — planning vs. execution pipeline, module map, mount sorting, conflict detection, and `PathGuard`/`TrustPolicy`.
- [API Reference](docs/dev/api.md) — `Context`, `Env`, `Home`, `Feature` protocol, operation IR, `LaunchPlan`, and exception hierarchy.

## Development

```bash
uv sync
mypy --strict src tests
uv run --no-sync python -m unittest discover -s tests -v
```
