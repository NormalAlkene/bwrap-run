# Architecture & Security Model

[English](architecture.md) | [中文](architecture.zh.md) · [Back to README](../../README.md)

This document is the developer and agent reference for `bwrap-run`'s internal design,
module boundaries, ordering guarantees, conflict detection, and security invariants.

## Design Invariants

- **Zero runtime Python dependencies**: standard library only (Python 3.12+).
- **Pure planning vs. execution**: `Context.build()` produces an immutable,
  side-effect-free `LaunchPlan`. Diagnostic modes (`--inspect`, `--print-args`) never
  allocate `memfd`s or create host directories.
- **No `Phase` enum, no `slot` strings**: mount ordering comes from a deterministic
  path-depth topological sort; conflicts come from deterministic resource-ownership
  tracking.
- **Baseline `bwrap` invariants** (`plan.BASE_ARGS`): every launch unconditionally
  starts with `--clearenv`, `--unshare-all`, `--die-with-parent`, `--cap-drop ALL`.
- **Single-shot `execvp` handoff**: `runner.execute(plan)` materializes `memfd`s inside
  a `contextlib.ExitStack` (leak-free on error), lazily creates `default_home_dir`
  (`0700`) if requested, passes inheritable fds via `pass_fds`, and replaces the process
  with `os.execvp("bwrap", argv)`.

## End-to-End Pipeline

```text
argv / environ
  │
  ▼
cli.py              Parse CLI flags or dispatch argv[0] symlink shim
  ├── config.py     Load apps.toml ([shims], [security])
  ├── host.py       Capture immutable HostEnv snapshot (DI boundary)
  ├── shim.py       Resolve real executable skipping shims/ dir
  └── loader.py     TrustPolicy check + load profile & bwrap_run.user namespace
        │
        ▼
context.py          Run configure(ctx) with PathGuard + owner stack
  ├── env.py        Tracked Env table (owner per variable)
  ├── home.py       Validated HomeSpec value object
  ├── guard.py      PathGuard forbid_all / forbid_rw enforcement
  └── ops.py        Closed Op union + sort_ops()
        │
        ▼
plan.py             Immutable LaunchPlan (pure data, preview_argv())
  ├── inspect_fmt.py  Diagnostic report with secret redaction
  └── runner.py       ExitStack + memfd materialization + default home mkdir + execvp
```

## Module Map (`src/bwrap_run/`)

| Module | Responsibility |
| --- | --- |
| `cli.py` | CLI parsing, optional `--home` override pinning, `argv[0]` shim dispatch, `shim sync`/`list` subcommands |
| `config.py` | `AppConfig` loader for `apps.toml` (`[shims]`, `[security]`) |
| `loader.py` | `ProfileResolver`, `TrustPolicy`, `ProfileLoader`, `bwrap_run.user` namespace loader (no `sys.path` mutation) |
| `shim.py` | Symlink management in `data_dir/shims` and recursion-safe `PATH` lookup |
| `host.py` | `HostEnv` immutable snapshot of host facts (`from_system()`) |
| `home.py` | `Home` factory and validated `HomeSpec` dataclass |
| `guard.py` | `ForbidRule` and `PathGuard` host bind validation |
| `env.py` | `Env` builder with owner tracking (`set`, `pass_from_host`, `default`, `override`, `prepend`, `append`, `unset`) |
| `ops.py` | Closed `Op` union, `op_to_preview_args()`, and `sort_ops()` |
| `plan.py` | `BASE_ARGS`, `ProfileInfo`, and immutable `LaunchPlan` |
| `context.py` | `@runtime_checkable` `Feature` protocol and `Context` builder |
| `runner.py` | Side-effecting execution layer (`ExitStack`, `memfd_create`, lazy `0700` home creation, `os.execvp`) |
| `inspect_fmt.py` | Human-readable `--inspect` formatter with secret redaction for env table and preview argv |
| `presets.py` | Composite presets (`minimal`, `standard`, `safe_etc`, `agent_base`) built as `Feature`s |
| `builtin_profiles/` | Bundled lowest-precedence default profiles (`minimal`, `minimal-network`) |
| `features/` | Categorized built-in features (`system`, `net`, `desktop`, `devices`, `security`, `agents`, `toolchains/*`) |
| `errors.py` | `BwrapRunError` exception hierarchy |
| `types.py` | Shared type aliases and path/mode validators (`normalize_absolute_path`, `check_bind_mode`, `check_forbid_mode`, `check_no_nul`) |

## Deterministic Mount Ordering (`ops.sort_ops`)

Operations are partitioned into three ordered groups:

1. **Ordinary mount ops** (`BindOp`, `DataBindOp`, `DevBindOp`, `TmpfsOp`, `DirOp`,
   `SymlinkOp`, `ProcOp`, `DevOp`): stably sorted by `(len(destination.parts), index)`.
   Ancestors strictly precede descendants; siblings preserve declaration order.
2. **`RemountRoOp`**: strictly after all ordinary mounts, stably sorted by
   `(len(destination.parts), index)`.
3. **`ExtraArgsOp`**: strictly after mounts and remounts, in declaration order.

## Resource-Ownership & Conflict Detection

`Context` maintains an owner stack initialized to `["profile"]`. Calling `ctx.use(feature)`
pushes `feature.name` for the duration of `feature.apply(ctx)` and records it in
`plan.features`.

- **Environment variables**: `Env.set()` (and `pass_from_host()`) fails fast with
  `ConfigurationError` naming both the existing owner and the new owner if a variable
  is already defined.
- **Mount destinations**: reusing a destination raises `ConfigurationError` naming both
  owners unless `replace=True` is passed.
- **Namespace / session / chdir flags**: `_TrackedValue[T]` stores `(value, owner)`.
  Setting the same value is idempotent; setting a contradictory value raises
  `ConfigurationError` naming both owners.
- **`HOME`**: write-once. If the CLI pins a `HomeSpec` before `configure(ctx)` runs,
  `HOME` is owned by `"cli"` and the profile's first `set_home()` call yields silently;
  a second call still raises.

## Security Internals

### `PathGuard` Default Rules (`PathGuard.default_for`)

| Mode | Scope | Paths |
| --- | --- | --- |
| `forbid_all` | Exact | `/`, `/home`, `ctx.host.home` |
| `forbid_all` | Subtree | `/root`, `/boot`, `~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.kube`, `~/.docker` |
| `forbid_rw` | Subtree | `ctx.host.config_dir`, `ctx.profile.root`, `ctx.host.data_dir/shims`, `/etc`, `/proc`, `/sys`, `/dev` |
| `forbid_rw` | Exact | `ctx.host.data_dir`, `ctx.host.data_dir/homes` |

Additional rules are appended from `apps.toml` (`[security].forbid_all` / `forbid_rw`)
and `ctx.forbid_path(...)`. `PathGuard.check_bind()` checks both the literal path and
`source.resolve()` when the source exists. `PathGuard.check_workdir()` additionally
rejects `/etc`, `/proc`, `/sys`, and `/dev` regardless of mode.

### `TrustPolicy` & `bwrap_run.user`

- Every file and directory in a profile or shared feature tree must be owned by
  `(euid, 0)` and have no group-write or other-write bits (`755`/`644`).
- `__pycache__` and `.git` directories are skipped during tree traversal.
- Symlinked directories are rejected (including when passed via `--profile-path`).
- Trusted user feature roots are mounted into a loader-managed `bwrap_run.user`
  namespace package without mutating `sys.path`.

## Development & Verification

```bash
uv sync
mypy --strict src tests
uv run --no-sync python -m unittest discover -s tests -v
```
