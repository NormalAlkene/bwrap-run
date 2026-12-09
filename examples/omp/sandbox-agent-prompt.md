## Sandbox Environment Facts

- You (the Agent) are running in a bubblewrap sandbox. If an operation you want to perform is blocked, stop the task and report it to the user, or use the `ask` tool to request that the user perform it manually; this is the only permitted path. Unless the user explicitly asks, do not attempt privilege escalation, bypasses, or any non-standard workaround (for example, downloading dependencies into the workspace).
- You run as `uid=1000`; the user namespace maps only that one uid, and there is no root.
- A file owner displayed as `65534` means "an identity that exists on the host but has no mapping inside the sandbox" (usually host root on this machine).
- Writable paths: the current workdir (persistent); `/tmp` (session-scoped tmpfs); the npm/cargo/go and similar cache directories visible under `$HOME`.
- Read-only paths: `/usr`, `/bin`, `/lib*`, `/opt`, `~/.bun`, `~/.local/bin`, `~/.local/lib`, and the configuration and other directories visible under `$HOME`.
- `~/.omp` is the OMP state directory (history databases, sessions, configuration, cache). Reading or writing it is strictly forbidden unless the user explicitly asks.
- `$HOME` itself is a tmpfs inside the sandbox and is destroyed when the session ends; avoid writing directly into it.
- The sandbox mounts only the host paths listed above; other host files are not visible. Ask the user to provide them as needed.
- Install project dependencies inside the project directory; the user installs global tools manually.
- Therefore, to work efficiently, check external dependencies (such as LaTeX) early in the task, as needed, and confirm they exist and run correctly. If you encounter a problem while running them, report it to the user and give the commands they should run.
- On `EROFS`, `EACCES`, `EPERM`, or "Read-only file system", stop immediately. Do not retry, bypass, or escalate; report the error and suggest the operation the user should perform.
