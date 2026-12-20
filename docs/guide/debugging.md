# Debugging & CLI Overrides

[English](debugging.md) | [中文](debugging.zh.md) · [Back to README](../../README.md)

This guide covers inspecting resolved sandboxes, previewing `bwrap` arguments,
debugging commands invoked through shims, overriding `HOME` from the CLI, and
reading common error messages.

## Diagnostic Mode (`--inspect`)

`--inspect` prints a human-readable summary of the resolved sandbox without launching
`bwrap`, allocating `memfd`s, or creating host directories:

```bash
bwrap-run --profile-path examples/omp --inspect -- omp --continue
```

The report shows:

- Profile metadata (`name`, `root`, `invoked_as`, target `command`).
- Active `HOME` strategy (`tmpfs` or `bind`, sandbox path, host path / size).
- Applied features and presets in execution order.
- Namespace/session flags (`share_net`, `disable_userns`, `new_session`, `hostname`, `chdir`).
- Sorted mount operations with their owner name.
- Environment variables with their owner name (secret-looking values are redacted by default).
- Preview `bwrap` command line (with `--setenv <SECRET_KEY>` values also redacted).

Useful flags:

- `--show-secrets` — display unredacted secret-looking environment variables and preview argv values.
- `--show-data` — include previews of `bind_data(...)` payloads.

## Previewing Raw `bwrap` Arguments (`--print-args`)

Print the preview `bwrap` argv as a JSON array:

```bash
bwrap-run --profile-path examples/omp --print-args -- omp --continue
```

In-memory `bind_data(...)` mounts appear as `<memfd:/destination>` placeholders because
no kernel file descriptors are created during planning.

## Debugging Through Shims

Because symlink shims pass every CLI flag straight through to the wrapped program,
use environment variables to trigger diagnostic modes:

```bash
BWRAP_RUN_INSPECT=1 agy --help
BWRAP_RUN_PRINT_ARGS=1 omp --continue
```

## Temporary `HOME` Overrides

Override a profile's `HOME` strategy for a single run without editing the profile:

```bash
# Use an ephemeral tmpfs HOME
bwrap-run --profile agy --home tmpfs --sandbox-home-path /home/anonymous -- agy

# Use a tmpfs HOME capped at 512 MiB
bwrap-run --profile agy --home tmpfs --sandbox-home-path /home/anonymous --home-size 536870912 -- agy

# Bind a specific host directory as HOME
bwrap-run --profile agy --home bind --sandbox-home-path /home/morn --host-home-path /data/agy-home -- agy
```

When `--home` is provided, the profile's first `ctx.set_home(...)` call yields silently.

## Common Errors

| Error type | Typical cause | How to fix |
| --- | --- | --- |
| `ConfigurationError` | Two features set the same env var with `set()`, bind the same destination without `replace=True`, or declare contradictory flags (e.g. `share_net()` vs `isolate_net()`). | Read the two owner names in the error message and remove the duplication, use `env.override()` / `env.default()`, or pass `replace=True`. |
| `SecurityError` | A `bind()` or `Workdir` mount matched a `PathGuard` `forbid_all` or `forbid_rw` rule (or tried to mount a system directory as `cwd`). | Run from a safe workspace directory, switch to `mode="ro"` if blocked by `forbid_rw`, or pass `allow_unsafe=True` if genuinely intentional. |
| `ProfileError` | Profile not found, missing `configure(ctx)`, symlinked directory, or group/other write permissions set on a profile/feature file. | Check `--list-profiles`, remove symlinked directories, and run `chmod 755` on directories / `chmod 644` on files. |
