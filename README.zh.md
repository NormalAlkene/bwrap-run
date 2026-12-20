# bwrap-run

[English](README.md) | [中文](README.zh.md)

`bwrap-run` 是一个基于 Python profile 驱动的 [bubblewrap](https://github.com/containers/bubblewrap)
沙箱启动器。

它**零第三方运行时依赖**，用简洁的 Python 声明沙箱规则，在启动前自动检查挂载与环境变量冲突，
并支持通过 `PATH` symlink shim 无感接管日常 CLI 工具。

## 环境要求

- 启用了 user namespace 的 Linux 系统。
- Python 3.12 及以上版本。
- 宿主机已安装 `bwrap`（如需 `--disable-userns`，建议 bubblewrap 0.8+）。

## 安装

```bash
uv tool install .        # 使用 uv 管理独立环境
pipx install .           # 使用 pipx 管理独立环境
pip install --user .     # 安装到用户 site-packages
```

## 快速开始

### 1. 运行一个 profile

开箱即用运行内置的 `minimal`（离线）或 `minimal-network`（共享宿主机网络）profile：

```bash
bwrap-run --profile minimal -- sh
bwrap-run --profile minimal-network -- sh
```

也可以直接按路径运行仓库自带的示例 profile：

```bash
bwrap-run --profile-path examples/omp -- omp --continue
```

查看搜索路径（`~/.config/bwrap-run/profiles`、`/usr/share/bwrap-run/profiles` 及内置 profiles）中的所有 profile：

```bash
bwrap-run --list-profiles
```

### 2. 编写一个最简 profile

创建 `~/.config/bwrap-run/profiles/mytool.py`：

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

### 3. 通过 shim 无感调用

在 `~/.config/bwrap-run/apps.toml` 中配置 `[shims]` 后同步：

```bash
bwrap-run shim sync
```

将 `~/.local/share/bwrap-run/shims` 加入 `PATH` 前部即可直接运行被沙箱接管的命令（详见[Shims 与配置](docs/guide/shims-and-config.zh.md)）。

### 4. 不启动沙箱直接查看最终配置

```bash
bwrap-run --profile-path examples/omp --inspect -- omp --continue
```

## 文档

### 用户指南

- [编写 Profile 与 Feature](docs/guide/profiles.zh.md) — profile 目录结构、`HOME` 策略、内置 preset/feature 与自定义共享 feature。
- [Shims 与配置](docs/guide/shims-and-config.zh.md) — `apps.toml`、`PATH` 配置（bash/zsh/fish）、shim 分发行为与文件权限要求。
- [调试与 CLI 覆盖](docs/guide/debugging.zh.md) — `--inspect`、`--print-args`、shim 环境变量开关、临时 `--home` 覆盖与常见报错。

### 开发者与 Agent 参考

- [架构与安全模型](docs/dev/architecture.zh.md) — 规划/执行分离流程、模块映射、挂载排序、冲突检测与 `PathGuard`/`TrustPolicy`。
- [API 参考](docs/dev/api.zh.md) — `Context`、`Env`、`Home`、`Feature` 协议、操作 IR、`LaunchPlan` 与异常层次。

## 开发与验证

```bash
uv sync
mypy --strict src tests
uv run --no-sync python -m unittest discover -s tests -v
```
