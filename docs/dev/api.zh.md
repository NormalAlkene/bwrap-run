# API 参考

[English](api.md) | [中文](api.zh.md) · [返回 README](../../README.zh.md)

本文档说明 `bwrap_run` 的公开 API、`Context` 语义、`Feature` 协议、操作 IR、
`LaunchPlan` 与异常层次。

## 公开导出（`bwrap_run.__all__`）

```python
from bwrap_run import (
    BwrapRunError,
    ConfigurationError,
    Context,
    Env,
    Feature,
    ForbidRule,
    Home,
    HomeSpec,
    HostEnv,
    LaunchError,
    LaunchPlan,
    PathGuard,
    ProfileError,
    ProfileInfo,
    SecurityError,
    __version__,
    features,
    presets,
)
```

## `Context` 名词对象

| 属性 | 类型 | 字段 |
| --- | --- | --- |
| `ctx.host` | `HostEnv` | `home: Path`、`cwd: Path`、`uid: int`、`gid: int`、`user: str`、`group: str`、`shell: str`、`environ: Mapping[str, str]`、`config_dir: Path`、`data_dir: Path` |
| `ctx.profile` | `ProfileInfo` | `name: str`、`root: Path`、`default_home_dir: Path`、`invoked_as: str`、`command: tuple[str, ...]` |
| `ctx.home` | `HomeSpec` | `kind: Literal["tmpfs", "bind"]`、`sandbox_path: Path`、`host_path: Path \| None`、`size: int \| None`（在 `set_home()` 之前访问会抛出 `ConfigurationError`） |
| `ctx.env` | `Env` | 带归属追踪的沙箱环境变量构建器 |
| `ctx.guard` | `PathGuard` | 当前生效的宿主机挂载护栏（执行 `forbid_all` 与 `forbid_rw` 规则） |

## `ctx.env`（`Env`）

| 方法 | 重复调用语义 | 行为 |
| --- | --- | --- |
| `set(name, value)` | 仅允许一次 | 定义变量；重复定义时抛出含双方归属名的 `ConfigurationError` |
| `pass_from_host(*names)` | 仅允许一次 | 从 `ctx.host.environ` 拷贝存在的变量（内部调用 `set`） |
| `default(name, value)` | 可重复叠加 | 仅当变量不存在时写入 |
| `override(name, value)` | 可重复叠加 | 无条件写入或覆盖 |
| `prepend(name, value, sep="")` | 可重复叠加 | 前置 `value + sep`（原有空值视为不存在） |
| `append(name, value, sep="")` | 可重复叠加 | 追加 `sep + value`（原有空值视为不存在） |
| `unset(name)` | 可重复叠加 | 删除变量（若存在） |
| `get(name)` | 只读 | 返回当前值或 `None` |
| `owner_of(name)` | 只读 | 返回归属 Feature / profile 名称或 `None` |

## `Context` 顶层动词原语

所有动词均会自动记录当前归属名（当前 `Feature.name` 或 `"profile"`）：

| 类别 | 方法 | 行为 |
| --- | --- | --- |
| **可重复调用且叠加** | `use(*features)`<br>`forbid_path(path, *, mode="all", subtree=True)`<br>`extra_args(*args)` | 多次调用按序叠加 |
| **目标路径唯一（可叠加）** | `bind(source, destination=None, *, mode="ro", optional=False, replace=False, allow_unsafe=False)`<br>`bind_data(data, destination, *, mode="ro", replace=False)`<br>`dev_bind(source, destination=None, *, optional=False, replace=False)`<br>`tmpfs(destination, *, size=None, replace=False)`<br>`dir(destination, *, replace=False)`<br>`symlink(target, destination, *, replace=False)`<br>`remount_ro(destination)` | 不同目标路径可叠加；同一目标路径默认报错，传 `replace=True` 可显式覆盖 |
| **同值幂等，矛盾报错** | `share_net()` / `isolate_net()`<br>`disable_userns()` / `allow_userns()`<br>`new_session()`<br>`hostname(value)`<br>`chdir(path)`<br>`proc(destination="/proc")`<br>`dev(destination="/dev")` | 重复设置相同值无副作用；设置矛盾值立即抛出 `ConfigurationError` 并指出双方归属 |
| **仅允许一次** | `set_home(spec)` | 每个 profile 必须设置一次（若 CLI 已覆盖，profile 首次调用自动让位；再次调用仍报错） |

`ctx.extra_args(*args)` 是原生 `bwrap` 参数的逃生舱。

## `Home` 与 `HomeSpec`

`Home` 工厂返回经过校验的不可变 `HomeSpec` 值对象（使非法参数组合在构造阶段无法表达）：

```python
Home.tmpfs(sandbox_path: StrPath, *, size: int | None = None) -> HomeSpec
Home.bind(sandbox_path: StrPath, *, host_path: StrPath | None = None) -> HomeSpec
```

校验不变量（`home.py`）：

- `sandbox_path` 必须是绝对路径，不能为 `/`，且不能位于 `/tmp`、`/var/tmp`、`/proc`、
  `/dev`、`/sys`、`/usr`、`/bin`、`/lib`、`/lib64`、`/opt` 下。
- `tmpfs` 禁止指定 `host_path`；`size` 若指定必须是正整数（不能是 `bool`）。
- `bind` 禁止指定 `size`；`host_path` 不能为 `/`。省略 `host_path` 时，`Context.set_home()`
  会将其解析为 `ctx.profile.default_home_dir`，并设置 `LaunchPlan.create_default_home = True`。

## `Feature` 协议与复合 Presets

```python
@runtime_checkable
class Feature(Protocol):
    @property
    def name(self) -> str: ...

    def apply(self, ctx: Context) -> None: ...
```

- 结构化子类型：任何提供 `name` 与 `apply(ctx)` 的对象都满足 `Feature`，无需继承基类。
- 组合模式：`Preset` 工厂（`presets.minimal()`、`standard()`、`safe_etc()`、`agent_base()`）
  返回标准 `Feature` 对象，直接调用 `ctx.use(...)` 与 `Context` 原语。

## 操作 IR（`bwrap_run.ops`）

封闭联合类型 `Op`：

- `BindOp(mode, source, destination, optional, owner)`
- `DataBindOp(mode, destination, data, owner)`
- `DevBindOp(source, destination, optional, owner)`
- `TmpfsOp(destination, size, owner)`
- `DirOp(destination, owner)`
- `SymlinkOp(target, destination, owner)`
- `ProcOp(destination, owner)`
- `DevOp(destination, owner)`
- `RemountRoOp(destination, owner)`
- `ExtraArgsOp(args, owner)`

`op_to_preview_args(op)` 使用穷尽 `match/case` + `assert_never`，并将 `DataBindOp`
渲染为 `<memfd:<destination>>`。

## `LaunchPlan`（`bwrap_run.plan`）

不可变 `LaunchPlan` 字段：

- `profile: ProfileInfo`
- `home: HomeSpec`
- `ops: tuple[Op, ...]`（已由 `ops.sort_ops()` 排序）
- `env: tuple[tuple[str, str], ...]`
- `env_owners: Mapping[str, str]`
- `features: tuple[str, ...]`
- `share_net: bool`
- `disable_userns: bool`
- `new_session: bool`
- `hostname: str | None`
- `chdir: Path`
- `command: tuple[str, ...]`
- `create_default_home: bool`

方法：

- `flag_args() -> tuple[str, ...]`：返回 `BASE_ARGS` 及命名空间/会话参数。
- `preview_argv() -> tuple[str, ...]`：返回带 `<memfd:...>` 占位符的纯预览参数数组（零系统调用）。

## 异常层次（`bwrap_run.errors`）

```text
BwrapRunError
├── ConfigurationError    # profile/CLI 配置非法或资源归属冲突
│   └── SecurityError     # 违反 PathGuard 或工作目录安全规则
├── ProfileError          # profile/feature 未找到、不可信或加载失败
└── LaunchError           # 目标可执行文件或 bwrap 进程无法启动
```
