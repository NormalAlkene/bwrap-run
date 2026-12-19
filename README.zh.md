# bwrap-run

[English](README.md) | [中文](README.zh.md)

`bwrap-run` 是一个基于 Python profile 驱动的 [bubblewrap](https://github.com/containers/bubblewrap)
沙箱启动器。

核心引擎保持极简且**零第三方运行时依赖**：它将 Python profile 编译为纯不可变数据结构
`LaunchPlan`，执行确定性的挂载拓扑排序与资源归属冲突检查，仅在真正 `execvp("bwrap", ...)`
之前才申请 `memfd` 或按需创建默认宿主机 HOME 目录。

## 核心特性

- **规划与执行彻底分离**：`Context.build()` 产出的 `LaunchPlan` 是零副作用的纯数据；`--inspect`
  与 `--print-args` 不会申请 `memfd`，也不会在宿主机创建任何目录。
- **纯正的组合模式（`Feature` & `Preset`）**：无需继承基类（`typing.Protocol`），无需人为
  `Phase` 分桶。`Preset` 本身就是组合其他 `Feature` 并直接调用原语的 `Feature`。
- **确定性挂载顺序**：引擎对挂载操作按路径深度做稳定的父子拓扑排序（祖先路径严格先于后代路径，
  同级保持声明顺序），`--remount-ro` 严格排在所有挂载之后。
- **底层资源归属冲突 Fail-Fast**：环境变量重名、目标路径重复、命名空间开关矛盾都会立即抛出
  `ConfigurationError`，并准确指出冲突双方的归属名称。
- **内建 `PathGuard` 高危目录护栏**：区分“绝对禁止（`forbid_all`）”与“仅禁写入（`forbid_rw`）”，
  防止误挂真实 `$HOME`、凭据目录或可写的 `bwrap-run` 配置/shim 目录。
- **`argv[0]` symlink shim 自动分发**：由 `~/.config/bwrap-run/apps.toml` 统一驱动，自动规避
  `PATH` 递归死循环，命令行参数原封不动透传。
- **诊断模式**：`--inspect`（或 `BWRAP_RUN_INSPECT=1`）美化输出 profile 信息、最终挂载表、
  归属来源与自动脱敏的环境变量。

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

本地开发：

```bash
uv sync
uv run bwrap-run --help
```

## 快速开始

直接按路径运行示例 OMP profile：

```bash
bwrap-run --profile-path examples/omp -- omp --continue
```

诊断模式（纯规划，不启动 `bwrap`，不申请 `memfd`）：

```bash
bwrap-run --profile-path examples/omp --inspect -- omp --continue
```

输出预览版 `bwrap` 参数数组（JSON）：

```bash
bwrap-run --profile-path examples/omp --print-args -- omp --continue
```

在命令行覆盖 profile 中声明的 `HOME` 策略：

```bash
bwrap-run --profile agy --home tmpfs --sandbox-home-path /home/anonymous -- agy
bwrap-run --profile agy --home bind --sandbox-home-path /home/morn --host-home-path /data/agy-home -- agy
```

## Profile 契约

Profile 可以是 `<root>/<name>.py` 或 `<root>/<name>/__init__.py`，只需导出一个函数：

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

## Context API

`Context` 由 **4 个对称的名词对象** 与一组语义清晰的**顶层动词原语**组成。

### 名词对象

| 属性 | 类型 | 说明 |
| --- | --- | --- |
| `ctx.host` | `HostEnv` | 只读宿主机事实：`home`、`cwd`、`uid`、`gid`、`user`、`group`、`shell`、`environ`、`config_dir`、`data_dir` |
| `ctx.profile` | `ProfileInfo` | 只读调用上下文：`name`、`root`、`default_home_dir`、`invoked_as`、`command` |
| `ctx.home` | `HomeSpec` | 沙箱 `HOME` 契约：`kind`、`sandbox_path`、`host_path`、`size`（在 `set_home()` 或 CLI 覆盖后可读） |
| `ctx.env` | `Env` | 带归属追踪的沙箱环境变量构建器 |

### `ctx.env`

| 方法 | 重复调用语义 | 行为 |
| --- | --- | --- |
| `set(name, value)` | 仅允许一次 | 定义变量；重复定义时抛出含双方归属名的 `ConfigurationError` |
| `pass_from_host(*names)` | 仅允许一次 | 从 `ctx.host.environ` 拷贝存在变量（内部调用 `set`） |
| `default(name, value)` | 可重复叠加 | 仅当变量不存在时写入 |
| `override(name, value)` | 可重复叠加 | 无条件写入或覆盖 |
| `prepend(name, value, sep="")` | 可重复叠加 | 前置 `value + sep`（原有空值视为不存在） |
| `append(name, value, sep="")` | 可重复叠加 | 追加 `sep + value`（原有空值视为不存在） |
| `unset(name)` | 可重复叠加 | 删除变量（若存在） |
| `get(name)` | 只读 | 返回当前值或 `None` |
| `owner_of(name)` | 只读 | 返回归属 Feature / profile 名称或 `None` |

### 顶层动词原语与重复调用语义

所有动词均会自动记录当前归属名（当前 `Feature.name` 或 `"profile"`）：

| 类别 | 方法 | 行为 |
| --- | --- | --- |
| **可重复调用且叠加** | `use(*features)`<br>`forbid_path(path, *, mode="all", subtree=True)`<br>`extra_args(*args)` | 多次调用按序叠加 |
| **目标路径唯一（可叠加）** | `bind(source, destination=None, *, mode="ro", optional=False, replace=False, allow_unsafe=False)`<br>`bind_data(data, destination, *, mode="ro", replace=False)`<br>`dev_bind(source, destination=None, *, optional=False, replace=False)`<br>`tmpfs(destination, *, size=None, replace=False)`<br>`dir(destination, *, replace=False)`<br>`symlink(target, destination, *, replace=False)`<br>`remount_ro(destination)` | 不同目标路径可叠加；同一目标路径默认报错，传 `replace=True` 可显式覆盖 |
| **同值幂等，矛盾报错** | `share_net()` / `isolate_net()`<br>`disable_userns()` / `allow_userns()`<br>`new_session()`<br>`hostname(value)`<br>`chdir(path)`<br>`proc(destination="/proc")`<br>`dev(destination="/dev")` | 重复设置相同值无副作用；设置矛盾值立即抛出 `ConfigurationError` 并指出双方归属 |
| **仅允许一次** | `set_home(spec)` | 每个 profile 必须设置一次（若 CLI 已覆盖，profile 首次调用自动让位；再次调用仍报错） |

`ctx.extra_args(*args)` 是原生 `bwrap` 参数的逃生舱。

### `Home`

`Home` 提供不可变值对象工厂（让非法参数组合在类型检查阶段就无法表达）：

```python
Home.tmpfs("/home/anonymous", size=512 * 1024 * 1024)
Home.bind(ctx.host.home)                                # 默认使用 ctx.profile.default_home_dir
Home.bind("/home/morn", host_path="/data/agy-home")     # 显式指定宿主机目录
```

`ctx.profile.default_home_dir` 默认为：

```text
$XDG_DATA_HOME/bwrap-run/homes/<profile>
# 回退：~/.local/share/bwrap-run/homes/<profile>
```

默认目录仅在真正 `execvp` 前惰性创建（权限 `0700`）。

## Features 与 Presets

`Feature` 是一个 `@runtime_checkable` `Protocol`（结构化子类型，**无需继承基类**）：

```python
from dataclasses import dataclass
from bwrap_run import Context


@dataclass(frozen=True, slots=True)
class LocalProxy:
    url: str = "socks5h://127.0.0.1:9870"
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

### 内置分类 Features（`bwrap_run.features`）

| 子模块 | Features |
| --- | --- |
| `system` | `SystemDirs`、`RuntimeMounts`、`TmpDirs`、`SafeEtc`、`Accounts`、`HomeLocal`、`Workdir`、`EnvBase`、`UserInfo` |
| `net` | `ProxyFromHost`、`FixedProxy` |
| `desktop` | `Fonts`、`Wayland`、`X11` |
| `devices` | `Gpu`、`Kvm` |
| `security` | `ReadOnlyPaths` |
| `agents` | `SharedAgents` |
| `toolchains.golang` | `Go(cache="ro", include_bin=True)` |
| `toolchains.latex` | `Latex(cache="ro")` |
| `toolchains.lean` | `Lean(mode="ro")` |
| `toolchains.node` | `Node(cache="ro")` |
| `toolchains.python` | `Pip(cache="ro")`、`Uv(cache="ro")` |
| `toolchains.rust` | `Rust(cache="ro")` |

所有工具链缓存默认 **`ro` 只读复用**，防止沙箱内被污染的依赖投毒宿主机缓存；需要共享写入时显式传 `cache="rw"`。

### 组合 Presets（`bwrap_run.presets`）

Preset 本身也是标准 `Feature`：

| Preset | 包含内容 |
| --- | --- |
| `presets.minimal()` | `RuntimeMounts`、`TmpDirs`、`Workdir` |
| `presets.standard()` | `minimal()` + `SystemDirs`（不含 `/etc`） |
| `presets.safe_etc()` | `SafeEtc` + `Accounts`（当前用户、`root`、`nobody`、`nogroup`） |
| `presets.agent_base(proxy=ProxyFromHost(), include_agents=True)` | `standard()` + `safe_etc()` + `HomeLocal` + `EnvBase` + `UserInfo` + 可选 `SharedAgents` + `ctx.share_net()` + 可选 `proxy` |

### 用户共享 Features（`bwrap_run.user`）

目录布局：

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

loader 会将受信任的 `features/` 目录挂载为 `bwrap_run.user` 命名空间包（不污染 `sys.path`）：

```python
from bwrap_run.user.local_proxy import LocalProxy
```

也可以通过 `--features DIR` 传入额外的共享 features 目录。

## 静态清单（`apps.toml`）

路径为 `$XDG_CONFIG_HOME/bwrap-run/apps.toml`（回退 `~/.config/bwrap-run/apps.toml`，再回退 `/usr/share/bwrap-run/apps.toml`）：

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

## Shim 自动分发

在 `~/.local/share/bwrap-run/shims/` 下同步与查看 symlink：

```bash
bwrap-run shim sync     # 根据 [shims] 创建/更新 symlink，清理已移除的旧链接
bwrap-run shim list     # 查看当前已安装的 shims
```

将 `~/.local/share/bwrap-run/shims` 放在 shell `PATH` 前部即可。通过 symlink 调用时（`argv[0]` basename 不是 `bwrap-run`）：

1. 先查 `apps.toml` 的 `[shims]`，未命中则按同名 profile 进行 O(1) 查找。
2. 解析真实宿主机可执行文件时自动跳过 `shims/` 目录，防止 `PATH` 递归死循环。
3. **所有命令行参数原封不动透传**给目标程序（绝不拦截 `--help` / `--version`）。
4. 可通过环境变量开启调试模式：
   - `BWRAP_RUN_INSPECT=1`：输出诊断报告并退出。
   - `BWRAP_RUN_PRINT_ARGS=1`：输出预览版 JSON 参数并退出。

沙箱内不会挂载 `shims/` 目录，并默认注入 `BWRAP_RUN_SANDBOX=1`。

## 安全模型

- **基础不变量**：`--clearenv`、`--unshare-all`、`--die-with-parent`、`--cap-drop ALL`。
- **`PathGuard`**：
  - `forbid_all`（精确匹配）：`/`、`/home`、`ctx.host.home`。
  - `forbid_all`（子树匹配）：`~/.ssh`、`~/.gnupg`、`~/.aws`、`~/.kube`、`~/.docker`、`/root`、`/boot`。
  - `forbid_rw`（子树匹配）：`ctx.host.config_dir`、`ctx.profile.root`、`ctx.host.data_dir/shims`、`/etc`、`/proc`、`/sys`、`/dev`。
  - `forbid_rw`（精确匹配）：`ctx.host.data_dir`、`ctx.host.data_dir/homes`。
  - `Workdir` 无论读写模式均拒绝系统目录（`/etc`、`/proc`、`/sys`、`/dev`）。
  - 显式逃生舱：`ctx.bind(..., allow_unsafe=True)`。
- **`TrustPolicy`**：profile 与共享 feature 文件必须归属当前用户或 `root`，且禁止 group/other 写入位（标准 `755`/`644`）；自动跳过 `__pycache__` 与 `.git`；拒绝 symlink 目录。

## 开发与验证

```bash
uv sync
mypy --strict src tests
uv run python -m unittest discover -s tests -v
```
