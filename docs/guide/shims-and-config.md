# Shims & Configuration

[English](shims-and-config.md) | [中文](shims-and-config.zh.md) · [Back to README](../../README.md)

This guide covers `apps.toml`, managing symlink shims, adding the shim directory to
your shell `PATH`, and file permission requirements.

## Directory Layout

```text
~/.config/bwrap-run/
├── apps.toml               # static shim & security manifest
├── features/               # reusable personal features (bwrap_run.user)
└── profiles/               # your sandbox profiles

~/.local/share/bwrap-run/
├── homes/                  # default per-profile bind homes (created lazily, 0700)
└── shims/                  # symlinks pointing to bwrap-run
```

If `XDG_CONFIG_HOME` or `XDG_DATA_HOME` is set to an absolute path, `bwrap-run` uses
those instead of `~/.config` and `~/.local/share`.

## Configuration Manifest (`apps.toml`)

`bwrap-run` reads the first existing file from:

1. `$XDG_CONFIG_HOME/bwrap-run/apps.toml`
2. `~/.config/bwrap-run/apps.toml`
3. `/usr/share/bwrap-run/apps.toml`

Example:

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

- `[shims]` maps symlink command name → profile name.
- `[security].forbid_all` adds subtree rules blocking both `ro` and `rw` bind mounts.
- `[security].forbid_rw` adds subtree rules blocking `rw` bind mounts while still allowing `ro`.

## Managing Shims

```bash
bwrap-run shim sync     # create/update symlinks from [shims] and prune stale ones
bwrap-run shim list     # list installed shims
```

`shim sync` manages symlinks inside `$XDG_DATA_HOME/bwrap-run/shims/` (default:
`~/.local/share/bwrap-run/shims/`). Only symlinks pointing to `bwrap-run` are created
and pruned.

## Adding Shims to `PATH`

Place `~/.local/share/bwrap-run/shims` before `/usr/bin` and `~/.local/bin` in your
shell startup file:

**bash** (`~/.bashrc`):

```bash
export PATH="$HOME/.local/share/bwrap-run/shims:$PATH"
```

**zsh** (`~/.zshrc`):

```zsh
export PATH="$HOME/.local/share/bwrap-run/shims:$PATH"
```

**fish** (`~/.config/fish/config.fish`):

```fish
fish_add_path --prepend "$HOME/.local/share/bwrap-run/shims"
```

Reload your shell (or open a new terminal) and verify with `which agy`.

## How Shim Dispatch Works

When `bwrap-run` is invoked through a symlink whose basename is not `bwrap-run`:

1. It looks up the `argv[0]` basename in `[shims]`. If no mapping is found, it falls
   back to a profile with the exact same name.
2. It resolves the real host executable from `PATH` while skipping the `shims/`
   directory, preventing infinite recursion.
3. It passes **all** CLI flags (including `--help` and `--version`) untouched to the
   target command.
4. It honors two environment switches for debugging:
   - `BWRAP_RUN_INSPECT=1` — print the diagnostic inspect report and exit.
   - `BWRAP_RUN_PRINT_ARGS=1` — print the preview argv as JSON and exit.

Inside the sandbox, `shims/` is never mounted, and `BWRAP_RUN_SANDBOX=1` is set by
default so tools can detect that they are already sandboxed.

## File Permission Requirements

`bwrap-run` refuses to load profiles or shared feature files that could be modified by
other users:

- Files and directories must be owned by your current user (`euid`) or `root`.
- Group-write and other-write bits must be cleared (use `chmod 755` for directories
  and `chmod 644` for files).
- Symlinked directories inside profile or feature trees are rejected.
- `__pycache__` and `.git` directories are skipped during the trust check.
