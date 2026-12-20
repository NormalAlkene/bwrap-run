# Shims 与配置

[English](shims-and-config.md) | [中文](shims-and-config.zh.md) · [返回 README](../../README.zh.md)

本指南介绍 `apps.toml` 配置、symlink shim 管理、如何将 shim 目录加入 `PATH`，
以及 profile/feature 文件的权限要求。

## 目录布局

```text
~/.config/bwrap-run/
├── apps.toml               # 静态 shim 与安全规则清单
├── features/               # 个人共享 features（bwrap_run.user）
└── profiles/               # 个人沙箱 profiles

~/.local/share/bwrap-run/
├── homes/                  # 默认逐 profile bind HOME（启动前惰性创建，0700）
└── shims/                  # 指向 bwrap-run 的 symlinks
```

若设置了绝对路径的 `XDG_CONFIG_HOME` 或 `XDG_DATA_HOME`，`bwrap-run` 会优先使用它们。

## 静态清单（`apps.toml`）

按以下顺序读取第一个存在的文件：

1. `$XDG_CONFIG_HOME/bwrap-run/apps.toml`
2. `~/.config/bwrap-run/apps.toml`
3. `/usr/share/bwrap-run/apps.toml`

示例：

```toml
[shims]
agy = "agy"
codex = "codex"
omp = "omp"
python3 = "pydev"

[security]
# 绝对禁止挂载（ro 和 rw 均拒绝，防凭据/隐私泄露）
forbid_all = [
  "~/.password-store",
  "~/.config/gh",
]

# 仅禁止 rw 挂载，允许 ro 只读审阅（防篡改提权）
forbid_rw = [
  "~/dotfiles",
]
```

- `[shims]` 声明“命令名 → profile 名”的映射。
- `[security].forbid_all` 添加子树级规则，同时拒绝 `ro` 与 `rw` 挂载。
- `[security].forbid_rw` 添加子树级规则，仅拒绝 `rw` 挂载，保留 `ro` 只读查看。

## 管理 Shims

```bash
bwrap-run shim sync     # 根据 [shims] 创建/更新 symlink，并清理已移除的旧链接
bwrap-run shim list     # 查看当前已安装的 shims
```

`shim sync` 在 `$XDG_DATA_HOME/bwrap-run/shims/`（默认 `~/.local/share/bwrap-run/shims/`）
下维护指向 `bwrap-run` 的 symlink。

## 将 Shims 加入 `PATH`

将 `~/.local/share/bwrap-run/shims` 放在 shell `PATH` 的最前面（优先于 `/usr/bin` 与 `~/.local/bin`）：

**bash**（`~/.bashrc`）：

```bash
export PATH="$HOME/.local/share/bwrap-run/shims:$PATH"
```

**zsh**（`~/.zshrc`）：

```zsh
export PATH="$HOME/.local/share/bwrap-run/shims:$PATH"
```

**fish**（`~/.config/fish/config.fish`）：

```fish
fish_add_path --prepend "$HOME/.local/share/bwrap-run/shims"
```

重新加载 shell（或打开新终端），然后用 `which agy` 确认解析到了 shim 路径。

## Shim 分发行为

当通过 basename 不是 `bwrap-run` 的 symlink 调用时：

1. 先在 `[shims]` 中查找 `argv[0]` basename；若未命中，则回退查找同名 profile。
2. 从 `PATH` 解析真实宿主机可执行文件时自动跳过 `shims/` 目录，避免递归死循环。
3. **所有命令行参数原封不动透传**给目标程序（不会拦截 `--help` 或 `--version`）。
4. 可通过环境变量开启调试模式：
   - `BWRAP_RUN_INSPECT=1`：输出诊断报告并退出。
   - `BWRAP_RUN_PRINT_ARGS=1`：输出预览版 JSON 参数并退出。

沙箱内不会挂载 `shims/` 目录，并默认注入 `BWRAP_RUN_SANDBOX=1`。

## 文件权限要求

`bwrap-run` 会拒绝加载可能被其他用户篡改的 profile 或共享 feature 文件：

- 文件与目录必须归属当前用户（`euid`）或 `root`。
- 禁止 group/other 写入位（目录建议 `chmod 755`，文件建议 `chmod 644`）。
- 拒绝 profile 与 feature 目录树中的 symlink 目录。
- 信任检查会自动跳过 `__pycache__` 与 `.git` 目录。
