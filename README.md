# bwrap-run

`bwrap-run` launches a command inside a [bubblewrap](https://github.com/containers/bubblewrap)
sandbox defined by a Python profile.

A profile is ordinary Python code. It receives a `Context` object and describes the
sandbox by adding environment variables, bind mounts, generated files, and raw `bwrap`
arguments. The launcher supplies the security invariants, the HOME provider, and the
argument-building machinery, then replaces itself with `bwrap` via `execvp`.

The project is deliberately small: the engine contains no application-specific policy.
Everything that belongs to a particular tool or workflow lives in a profile or in one of
the reusable fragment modules.

## Requirements

- Linux with user namespaces enabled.
- Python 3.12 or newer.
- `bwrap` with `--disable-userns` and `--assert-userns-disabled` support when the optional
  `disable_userns` fragment is used (bubblewrap 0.8 or newer).

`bwrap-run` itself has no Python runtime dependencies. `bwrap` is an external program
provided by the system package manager.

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

The installed `bwrap-run` executable uses the interpreter that owns the `bwrap_run`
package, so external profiles can always write `from bwrap_run.api import Context`.

## Quick start

The repository contains an OMP example profile at `examples/omp`. It is not installed into
the package; select it by path:

```bash
bwrap-run \
  --profile-path examples/omp \
  --home tmpfs \
  --sandbox-home-path /home/anonymous \
  -- omp --continue
```

Inspect the generated arguments without starting the sandbox:

```bash
bwrap-run \
  --profile-path examples/omp \
  --home tmpfs \
  --sandbox-home-path /home/anonymous \
  --print-args \
  -- omp --continue
```

The example profile keeps host `~/.bun` read-only and host `~/.omp` writable, shares the
network namespace, passes the OMP API keys and proxy variables, and mounts the host caches
used by Go, Rust, npm, pip, TeX Live, Lean, and fonts. GPU device nodes are passed through
when present. It generates `/etc/passwd`, `/etc/group`, and a filtered `~/.npmrc` inside
the sandbox. The sandbox system prompt is composed from the host
`~/.omp/agent/APPEND_SYSTEM.md` and the example's `sandbox-agent-prompt.md` asset.

The example includes the optional `disable_userns` fragment. Profiles that need to run
nested `bwrap`, such as Codex-style agents, must omit that fragment.

The example is resolved only by an explicit path or an explicit `--profiles` root. It is
not part of the installed package and is not in the default search path.

## HOME selection

HOME is selected on the command line; profiles do not choose the provider. The engine
also sets the sandbox `HOME` environment variable and mounts the HOME path before the
profile runs.

```text
--home tmpfs|bind          required
--sandbox-home-path PATH   required
--host-home-path PATH      bind only
```

Rules:

- `--home` is required. There is no default.
- `--sandbox-home-path` is required and must be absolute. It cannot be `/` or inside
  `/tmp`, `/var/tmp`, `/proc`, `/dev`, `/sys`, `/usr`, `/bin`, `/lib`, `/lib64`, or
  `/opt`; those paths are shadowed by other standard mounts.
- `--home tmpfs` creates a tmpfs at the sandbox HOME path.
- `--home bind` binds a host directory at the sandbox HOME path.
- `--host-home-path` is rejected with `--home tmpfs`.
- With `--home bind` and no `--host-home-path`, the default is:
  ```text
  $XDG_DATA_HOME/bwrap-run/homes/<profile>
  ```
  falling back to:
  ```text
  ~/.local/share/bwrap-run/homes/<profile>
  ```
  The default directory is created with mode `0700`.
- An explicit `--host-home-path` must already exist, be owned by the current user, and
  not be writable by group or others.
- `--list-profiles` does not require the HOME options.

This allows the sandbox HOME to hide the host user name:

```bash
bwrap-run --profile-path examples/omp --home tmpfs --sandbox-home-path /home/anonymous -- ...
```

`env_userinfo` still sets `USER`, `LOGNAME`, and `SHELL` from the host account, and the
`accounts` fragment still exposes the host account name through `/etc/passwd`. A profile
that needs to hide identity as well should override or omit those fragments.

## Context paths

Fragments read HOME paths from read-only `Context` functions:

```python
ctx.sandbox_home_path()     # HOME inside the sandbox
ctx.host_bind_home_path()   # host directory bound as HOME, or None for tmpfs
ctx.host_real_home_path()   # real host user home for host-side sources
```

`host_bind_home_path()` is `None` under `--home tmpfs`. `host_real_home_path()` is always
the real host user home used to find host caches, configuration, and user-local tools.
It is distinct from the path bound as HOME.

Fragments that share host files use:

```python
source = ctx.host_real_home_path() / relative
target = ctx.sandbox_home_path() / relative
```

The source is the host file; the target is the sandbox path. Environment variables
pointing at caches use the sandbox target path, so host home paths do not leak into the
sandbox environment.

The engine sets `HOME` before `configure(ctx)`. Predefined fragments do not set it. A
profile that replaces it uses `ctx.env.override("HOME", ...)`.

## Reusable fragments

The installed package contains reusable configuration fragments:

| Module | Purpose |
| --- | --- |
| `bwrap_run.fragments.env_userinfo` | `USER`, `LOGNAME`, `SHELL` |
| `bwrap_run.fragments.env_base` | `TERM`, `LANG`, `LC_ALL`, `LANGUAGE`, `TZ`, `EDITOR`, `VISUAL`, `PAGER`, `COLORTERM` |
| `bwrap_run.fragments.env_netproxy` | Proxy variables and default `no_proxy` values |
| `bwrap_run.fragments.share_net` | `--share-net` |
| `bwrap_run.fragments.mount_system` | Standard system paths and system `PATH` |
| `bwrap_run.fragments.mount_homelocal` | Host user `.local/bin` and `.local/lib` |
| `bwrap_run.fragments.mount_runtime` | `/proc` and `/dev` |
| `bwrap_run.fragments.mount_tmp` | `/tmp`, `/var/tmp`, and `TMPDIR` |
| `bwrap_run.fragments.mount_workdir` | Current working directory; honors `CWD_IS_READONLY` |
| `bwrap_run.fragments.disable_userns` | Optional `--disable-userns` hardening |
| `bwrap_run.fragments.agents` | Host `~/.agents` |
| `bwrap_run.fragments.accounts` | Generated `/etc/passwd` and `/etc/group` |
| `bwrap_run.fragments.fonts` | Fontconfig cache and configuration |
| `bwrap_run.fragments.golang` | Go module and build caches |
| `bwrap_run.fragments.gpu` | NVIDIA and DRM device nodes |
| `bwrap_run.fragments.latex` | TeX Live user trees and configuration |
| `bwrap_run.fragments.lean` | Lean toolchain cache |
| `bwrap_run.fragments.node` | npm cache and filtered `.npmrc` |
| `bwrap_run.fragments.pip` | pip configuration and cache |
| `bwrap_run.fragments.rustup` | Rust toolchain and cargo caches |

Import them directly:

```python
from bwrap_run.fragments import env_userinfo, mount_system

def configure(ctx):
    env_userinfo.configure(ctx)
    mount_system.configure(ctx)
```

Composition rules:

- `mount_system` must run before `mount_homelocal`; it sets the system PATH.
- `mount_homelocal` adds the sandbox `.local/bin` path only when the host directory
  exists and is mounted.
- Toolchain fragments run after `mount_system` and `mount_homelocal`.
- `disable_userns` is optional and must be omitted by profiles that need nested `bwrap`.

### Linking fragments into a profile

The fragment files use only `bwrap_run.api` and the standard library, so they can be
symlinked directly into a profile directory:

```bash
FRAGMENTS="$(python -c 'import pathlib, bwrap_run.fragments as f; print(pathlib.Path(f.__file__).parent)')"
PROFILE="$HOME/.config/bwrap-run/profiles/myprofile"
ln -s "$FRAGMENTS/env_userinfo.py" "$PROFILE/env_userinfo.py"
ln -s "$FRAGMENTS/mount_system.py" "$PROFILE/mount_system.py"
```

```python
from bwrap_run.api import Context

from . import env_userinfo, mount_system


def configure(ctx: Context) -> None:
    env_userinfo.configure(ctx)
    mount_system.configure(ctx)
```

The loader accepts symlinked files whose resolved targets and target directories pass the
same trust checks as the profile. Symlinked directories are rejected; link individual
fragment files. Profile-local modules can be flat or grouped in a subpackage; the loader
only requires the profile entry module.

## CWD_IS_READONLY

`mount_workdir` reads the host environment variable `CWD_IS_READONLY`:

```bash
CWD_IS_READONLY=1 bwrap-run ... 
```

- `1`: bind the current working directory read-only.
- Unset or any other value: bind it read-write.
- The variable is a launcher-side switch and is not copied into the sandbox.
- Running from `/` is rejected.

The engine still uses the current working directory for `--chdir`; the profile must mount
that path, normally with `mount_workdir`.

## Profile discovery

`--profile NAME` resolves `NAME` against these roots, in order:

1. Every `--profiles DIR` passed on the command line, in the order given.
2. `$XDG_CONFIG_HOME/bwrap-run/profiles`, falling back to
   `~/.config/bwrap-run/profiles` when `XDG_CONFIG_HOME` is unset or relative.
3. `/usr/share/bwrap-run/profiles`.

The first matching profile wins. A profile may be either:

- a package directory: `<root>/<name>/__init__.py`, or
- a single module: `<root>/<name>.py`.

If both forms exist in the same root, resolution fails. If a directory exists but has
no `__init__.py`, resolution also fails instead of continuing to a lower-priority root.

Profile names use `[a-z][a-z0-9_]*`. Directories and files with other names are skipped
by `--list-profiles` and cannot be selected with `--profile`.

List everything that is visible:

```bash
bwrap-run --list-profiles
bwrap-run --profiles ~/work/profiles --list-profiles
```

Entries shadowed by an earlier search root or an earlier entry in the same root are
marked accordingly.

To run a profile from an explicit path:

```bash
bwrap-run \
  --profile-path ./scratch/profile.py \
  --home tmpfs \
  --sandbox-home-path /sandbox/home \
  -- /usr/bin/env
```

`--profile-path` accepts a `.py` file or a package directory with `__init__.py`.
`--profile` and `--profile-path` are mutually exclusive.

## The profile contract

A profile module must define one callable:

```python
def configure(ctx: Context) -> None: ...
```

The module is imported from its file path, with a unique module name, and registered in
`sys.modules` before its top-level code runs. Package profiles get a real package
specification, so relative imports such as `from .base import configure` work normally.

Top-level code should only import modules and define names. Host-side work such as
creating directories, reading files, or running helper commands belongs in
`configure(ctx)`, because that is when the profile is actually applied.

## API

Fragments should import the public types from `bwrap_run.api`:

```python
from bwrap_run.api import Context, Env
```

The package ships a `py.typed` marker, so type checkers resolve these annotations for
external profile files.

### `ctx.env`

`Env` stores the environment that will be passed to the sandbox. Values are strings.

| Method | Behavior |
| --- | --- |
| `set(name, value)` | Define a variable. Fails if the name is already defined. |
| `default(name, value)` | Define a variable only if it is not defined yet. |
| `override(name, value)` | Define or replace a variable unconditionally. |
| `append(name, value, sep="")` | Append `sep` and `value` to the existing value; an empty existing value is treated as absent. |
| `prepend(name, value, sep="")` | Prepend `value` and `sep` to the existing value; an empty existing value is treated as absent. |
| `pass_from_host(*names)` | Copy the named variables from the launcher's environment when present. Uses `set`, so a duplicate is an error. |
| `get(name)` | Return the current value, or `None` when the variable is absent. |

Variable names must match `[A-Za-z_][A-Za-z0-9_]*`. The final `--setenv` arguments are
emitted in sorted name order, which keeps `--print-args` stable.

Example:

```python
ctx.env.set("PATH", "/usr/local/bin:/usr/bin:/bin")
ctx.env.set("EDITOR", "vim")
ctx.env.pass_from_host("ANTHROPIC_API_KEY")
```

`HOME` is already defined by the engine. Use `override` to replace it.

### `ctx.bind(mode, source, destination, *, optional=False)`

Bind-mounts an existing path from the host into the sandbox. `mode` is `"ro"` or `"rw"`.
`source` and `destination` must be absolute paths. `source` is not required to exist when
`optional=True`; the corresponding `--bind-try` or `--ro-bind-try` argument is emitted so
`bwrap` skips the mount when the source is missing.

| Call | Generated argument |
| --- | --- |
| `ctx.bind("ro", src, dst)` | `--ro-bind src dst` |
| `ctx.bind("ro", src, dst, optional=True)` | `--ro-bind-try src dst` |
| `ctx.bind("rw", src, dst)` | `--bind src dst` |
| `ctx.bind("rw", src, dst, optional=True)` | `--bind-try src dst` |

Binding a host path gives the sandbox a live view of that path. Writable bind mounts let
the sandbox modify host files. Binding a single file pins the inode; replacing the host
file with a new one does not change what the sandbox sees.

### `ctx.bind_data(data, destination, *, mode="ro")`

Creates a file in the sandbox from bytes held by the launcher. The bytes are written to a
`memfd`, the descriptor is passed to `bwrap` as `--ro-bind-data` or `--bind-data`, and the
sandbox sees a regular file with that content.

This is the right mechanism for generated configuration: a filtered `.npmrc`, a generated
`passwd`, or a composed `APPEND_SYSTEM.md`. The content never exists as a new file on the
host, and the sandbox receives exactly the bytes the profile supplied.

`bind_data` takes a snapshot at launch time. The destination must be an absolute path.

Both `bind` and `bind_data` reject a destination that another profile mount already uses.
Reusable fragments are profile mounts too, so a profile cannot bind over a path that
`mount_system` or `mount_homelocal` already mounted.

### `ctx.bwrap(*args)`

Appends raw arguments to the generated `bwrap` command line. This is the escape hatch for
options the API does not model, such as `--share-net`, `--hostname`, or `--seccomp`.

Raw arguments are inserted before the profile's `bind` and `bind_data` mounts. Later
mounts shadow earlier ones at the same destination.

## Default sandbox

The engine supplies only the invariants that define the sandbox guarantee:

```text
--clearenv
--unshare-user
--unshare-all
--die-with-parent
--new-session
--cap-drop ALL
```

It also mounts HOME according to `--home` and sets `HOME` to `--sandbox-home-path`.
No other mounts or environment variables are added by the engine.

Profiles add `/proc`, `/dev`, `/tmp`, `/var/tmp`, the working directory, system
directories, user-local tools, and caches through the reusable fragments. The engine
uses the current working directory for `--chdir`; `mount_workdir` makes that path exist.

The network namespace is isolated by `--unshare-all`. A profile that needs host networking
calls `share_net.configure(ctx)` or appends `ctx.bwrap("--share-net")`.

`disable_userns` is not a default. Profiles that do not need nested user namespaces can
include it for extra hardening. Profiles that run nested `bwrap` must omit it.

## `--print-args`

`--print-args` builds the complete argument vector, including generated data file
descriptors, prints it as a JSON array, closes the descriptors, and exits without calling
`bwrap`. The descriptor numbers are specific to that process and are not reusable, but the
rest of the vector is stable and useful for debugging and tests.

## Security model

Profiles are Python code. When a profile is loaded, its code runs with the full privileges
of the invoking user, before `bwrap` starts. Only load profiles from directories you
control.

Before import, the loader checks the profile entry, every file under a package profile,
and the directories from the profile file up to the profile root:

- the owner must be the current user or `root`;
- group-write and other-write permission bits must be clear;
- regular profile files must resolve inside the profile root;
- symlinked files may point outside the profile root when the target is a regular file
  and the target file plus its directories pass the same owner and permission checks;
- symlinked directories are rejected.

The loader never appends profile directories to `sys.path`. It registers a unique module
name in `sys.modules`, loads package profiles with a real package specification, and
disables bytecode caching so profile directories do not gain `__pycache__` files.

`bwrap-run` does not add seccomp filters or D-Bus filtering. Profiles can pass additional
`bwrap` options with `ctx.bwrap(...)` when a deployment needs them.

## Development

```bash
uv sync
uv run python -m unittest discover -s tests -v
```

The integration test starts a real sandbox and is skipped when the current environment
cannot create the required namespaces.

## Layout

```text
src/bwrap_run/
  api.py       Public Env and Context types
  loader.py    Profile discovery, trust checks, module loading
  runner.py    Default invariants, HOME mount, argv construction, exec
  cli.py       Command-line interface and HOME selection
  errors.py    User-facing exception types
  fragments/   Reusable configuration fragments
examples/
  __init__.py
  omp/
    __init__.py
    omp.py
    prompt.py
    sandbox-agent-prompt.md
tests/
```

`bwrap-run` is an independent project built on top of the `bwrap` executable. Bubblewrap
itself is maintained separately.
