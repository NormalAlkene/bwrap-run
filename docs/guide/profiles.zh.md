# 编写 Profile 与 Feature

[English](profiles.md) | [中文](profiles.zh.md) · [返回 README](../../README.zh.md)

本指南介绍如何编写 `bwrap-run` profile、选择 `HOME` 策略、使用内置 preset/feature，
以及如何在多个 profile 之间共享自定义 feature。

## Profile 目录结构与搜索路径

一个 profile 可以是单个 Python 文件，也可以是包含 `__init__.py` 的包目录：

```text
<root>/
├── omp.py
└── agy/
    ├── __init__.py
    └── prompt.py
```

使用 `bwrap-run --profile <name>` 时，按以下顺序搜索：

1. `--profiles DIR` 传入的额外目录（可重复指定）。
2. `$XDG_CONFIG_HOME/bwrap-run/profiles`（回退：`~/.config/bwrap-run/profiles`）。
3. `/usr/share/bwrap-run/profiles`。
4. `bwrap_run` 内置 profiles（`minimal`、`minimal-network`）——优先级最低，用户或系统同名 profile 可直接覆盖。

也可以通过 `--profile-path PATH` 直接加载指定文件或目录，不经过搜索路径。

每个 profile 只需导出一个函数：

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

## 选择 `HOME` 策略

在 `configure(ctx)` 中调用一次 `ctx.set_home(...)`（命令行覆盖时会让位）：

```python
# 临时 tmpfs HOME（进程退出后清空）
ctx.set_home(Home.tmpfs("/home/anonymous", size=512 * 1024 * 1024))

# 持久化隔离 HOME（存放在默认逐 profile 目录中）
ctx.set_home(Home.bind(ctx.host.home))

# 持久化隔离 HOME（显式指定宿主机目录）
ctx.set_home(Home.bind("/home/morn", host_path="/data/agy-home"))
```

省略 `host_path` 时，`bwrap-run` 使用 `ctx.profile.default_home_dir`：

```text
$XDG_DATA_HOME/bwrap-run/homes/<profile>
# 回退：~/.local/share/bwrap-run/homes/<profile>
```

默认目录仅在真正启动 `bwrap` 前惰性创建（权限 `0700`）；`--inspect` 与 `--print-args`
不会在宿主机创建任何目录。

## 内置 Presets（`bwrap_run.presets`）

Preset 是组合了常用 feature 与设置的复合对象，可直接传给 `ctx.use(...)`：

| Preset | 包含内容 |
| --- | --- |
| `presets.minimal()` | `RuntimeMounts`、`TmpDirs`、`Workdir` |
| `presets.standard(include_opt=True)` | `minimal()` + `SystemDirs`（不含 `/etc`） |
| `presets.safe_etc()` | `SafeEtc` + `Accounts`（当前用户、`root`、`nobody`、`nogroup`） |
| `presets.agent_base(proxy=None, include_agents=True, include_opt=True, use_default_proxy=True)` | `standard()` + `safe_etc()` + `HomeLocal` + `EnvBase` + `UserInfo` + 可选 `SharedAgents` + `ctx.share_net()` + 可选代理（默认为 `ProxyFromHost()`） |

如需完全禁用代理环境变量，可传 `use_default_proxy=False`；如需固定代理，可传
`proxy=features.net.FixedProxy("http://127.0.0.1:9870")`。

## 内置 Features（`bwrap_run.features`）

| 子模块 | Features |
| --- | --- |
| `system` | `SystemDirs`、`RuntimeMounts`、`TmpDirs`、`SafeEtc`、`Accounts`、`HomeLocal`、`Workdir`、`EnvBase`、`UserInfo` |
| `net` | `ProxyFromHost(default_no_proxy="localhost,127.0.0.1")`、`FixedProxy(url, no_proxy="localhost,127.0.0.1")` |
| `desktop` | `Fonts(cache="ro")`、`Wayland()`、`X11()` |
| `devices` | `Gpu()`、`Kvm()` |
| `security` | `ReadOnlyPaths(*paths, optional=True)` |
| `agents` | `SharedAgents()` |
| `toolchains.golang` | `Go(cache="ro", include_bin=True)` |
| `toolchains.latex` | `Latex(cache="ro")` |
| `toolchains.lean` | `Lean(mode="ro")` |
| `toolchains.node` | `Node(cache="ro")` |
| `toolchains.python` | `Pip(cache="ro")`、`Uv(cache="ro")` |
| `toolchains.rust` | `Rust(cache="ro")` |

所有工具链缓存默认 **`ro` 只读复用**，防止沙箱内被污染的依赖投毒宿主机缓存。
如需共享写入，请显式传入 `cache="rw"`（`Lean` 使用 `mode="rw"`）。

## 编写自定义 Feature

任何包含 `name: str` 属性和 `apply(self, ctx: Context) -> None` 方法的对象都可以作为
feature 使用，**无需继承基类**。推荐使用不可变的 `@dataclass(frozen=True, slots=True)`：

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

### 共享个人 Features（`bwrap_run.user`）

将可复用的 feature 放到 `~/.config/bwrap-run/features/` 下：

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

在任意 profile 中通过 `bwrap_run.user` 导入：

```python
from bwrap_run.user.local_proxy import LocalProxy
```

也可通过 `--features DIR` 添加额外的共享 feature 目录（可重复指定）。

## 常见用法

### 透传与修改环境变量

```python
ctx.env.pass_from_host("OPENAI_API_KEY", "ANTHROPIC_API_KEY")
ctx.env.default("TERM", "xterm-256color")
ctx.env.prepend("PATH", "/custom/bin", sep=":")
```

### 额外挂载路径

```python
ctx.bind("/path/on/host", mode="ro")                         # 沙箱内同路径只读挂载
ctx.bind("/path/on/host", "/path/in/sandbox", mode="rw")
ctx.bind("/optional/path", mode="ro", optional=True)         # 宿主机不存在时跳过
ctx.bind_data(b"hello\n", "/etc/custom.conf", mode="ro")     # 通过 memfd 挂载内存数据
```

### 将工作目录内指定子路径设为只读

```python
ctx.use(features.security.ReadOnlyPaths(".env", ".git", "pyproject.toml"))
```

### 显式放行 `PathGuard` 拦截的路径

若确需挂载默认被拦截的路径（详见[Shims 与配置](shims-and-config.zh.md)），可传 `allow_unsafe=True`：

```python
ctx.bind(ctx.host.home / ".config/gh", mode="ro", allow_unsafe=True)
```
