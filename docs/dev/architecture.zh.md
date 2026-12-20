# 架构与安全模型

[English](architecture.md) | [中文](architecture.zh.md) · [返回 README](../../README.zh.md)

本文档面向开发者与 Agent，说明 `bwrap-run` 的内部架构、模块职责、挂载排序规则、
冲突检测机制与安全不变量。

## 设计不变量

- **零第三方运行时依赖**：仅使用 Python 3.12+ 标准库。
- **规划与执行彻底分离**：`Context.build()` 产出的 `LaunchPlan` 是零副作用的纯不可变数据；
  `--inspect` 与 `--print-args` 不会申请 `memfd`，也不会创建宿主机目录。
- **无 `Phase` 枚举，无 `slot` 字符串**：挂载顺序由确定性的路径深度拓扑排序保证；
  冲突由底层的资源归属追踪确定性判定。
- **基础 `bwrap` 不变量**（`plan.BASE_ARGS`）：每次启动无条件包含
  `--clearenv`、`--unshare-all`、`--die-with-parent`、`--cap-drop ALL`。
- **单次 `execvp` 交接**：`runner.execute(plan)` 在 `contextlib.ExitStack` 内创建 `memfd`
  （出错无泄漏），按需惰性创建 `default_home_dir`（`0700`），通过 `pass_fds` 传递句柄，
  最终调用 `os.execvp("bwrap", argv)` 替换当前进程。

## 端到端执行流水线

```text
argv / environ
  │
  ▼
cli.py              解析 CLI 参数，或执行 argv[0] symlink shim 分发
  ├── config.py     读取 apps.toml（[shims]、[security]）
  ├── host.py       采集不可变 HostEnv 快照（依赖注入边界）
  ├── shim.py       跳过 shims/ 目录解析真实宿主机可执行文件
  └── loader.py     TrustPolicy 校验 + 加载 profile 与 bwrap_run.user 命名空间
        │
        ▼
context.py          在 PathGuard 与归属栈保护下执行 configure(ctx)
  ├── env.py        带归属追踪的 Env 构建器
  ├── home.py       经过校验的 HomeSpec 值对象
  ├── guard.py      PathGuard forbid_all / forbid_rw 拦截
  └── ops.py        封闭 Op 联合类型 + sort_ops()
        │
        ▼
plan.py             不可变 LaunchPlan（纯数据，支持 preview_argv()）
  ├── inspect_fmt.py  带密钥脱敏的诊断报告格式化
  └── runner.py       ExitStack + memfd 创建 + 默认 HOME 目录创建 + execvp
```

## 模块映射（`src/bwrap_run/`）

| 模块 | 职责 |
| --- | --- |
| `cli.py` | CLI 解析、可选 `--home` 覆盖锁定、`argv[0]` shim 分发、`shim sync`/`list` 子命令 |
| `config.py` | 读取 `apps.toml`（`[shims]`、`[security]`）的 `AppConfig` 加载器 |
| `loader.py` | `ProfileResolver`、`TrustPolicy`、`ProfileLoader`、`bwrap_run.user` 命名空间加载器（不修改 `sys.path`） |
| `shim.py` | `data_dir/shims` 下的 symlink 管理与防递归 `PATH` 查找 |
| `host.py` | 宿主机事实不可变快照 `HostEnv`（`from_system()`） |
| `home.py` | `Home` 工厂与经过校验的 `HomeSpec` dataclass |
| `guard.py` | `ForbidRule` 与宿主机绑定校验器 `PathGuard` |
| `env.py` | 带归属追踪的 `Env` 构建器（`set`、`pass_from_host`、`default`、`override`、`prepend`、`append`、`unset`） |
| `ops.py` | 封闭 `Op` 联合类型、`op_to_preview_args()` 与 `sort_ops()` |
| `plan.py` | `BASE_ARGS`、`ProfileInfo` 与不可变 `LaunchPlan` |
| `context.py` | `@runtime_checkable` `Feature` 协议与 `Context` 构建器 |
| `runner.py` | 执行层（`ExitStack`、`memfd_create`、惰性 `0700` HOME 创建、`os.execvp`） |
| `inspect_fmt.py` | `--inspect` 美化输出（环境变量表与预览命令行均支持敏感值脱敏） |
| `presets.py` | 基于 `Feature` 实现的复合 presets（`minimal`、`standard`、`safe_etc`、`agent_base`） |
| `builtin_profiles/` | 内置最低优先级默认 profiles（`minimal`、`minimal-network`） |
| `features/` | 分类内置 features（`system`、`net`、`desktop`、`devices`、`security`、`agents`、`toolchains/*`） |
| `errors.py` | `BwrapRunError` 异常层次 |
| `types.py` | 公共类型别名与路径/模式校验工具（`normalize_absolute_path`、`check_bind_mode`、`check_forbid_mode`、`check_no_nul`） |

## 确定性挂载排序（`ops.sort_ops`）

操作按以下三组依次输出：

1. **普通挂载操作**（`BindOp`、`DataBindOp`、`DevBindOp`、`TmpfsOp`、`DirOp`、`SymlinkOp`、
   `ProcOp`、`DevOp`）：按 `(len(destination.parts), index)` 稳定排序。祖先路径严格先于
   后代路径，同级保持声明顺序。
2. **`RemountRoOp`**：严格排在所有普通挂载之后，同样按 `(len(destination.parts), index)` 稳定排序。
3. **`ExtraArgsOp`**：严格排在挂载与 remount 之后，保持声明顺序。

## 资源归属与冲突检测

`Context` 维护归属栈（初始为 `["profile"]`）。每次 `ctx.use(feature)` 都会在执行
`feature.apply(ctx)` 期间压入 `feature.name`，并将其记录到 `plan.features`。

- **环境变量**：`Env.set()`（及 `pass_from_host()`）在变量已存在时立即抛出
  `ConfigurationError`，并指出原有与新增双方的归属名。
- **挂载目标路径**：重复使用同一目标路径时抛出 `ConfigurationError` 并指出双方归属，
  除非显式传 `replace=True`。
- **命名空间 / 会话 / 工作目录开关**：使用 `_TrackedValue[T]` 记录 `(value, owner)`；
  同值幂等，矛盾值立即抛出 `ConfigurationError` 并指出双方归属。
- **`HOME`**：仅允许设置一次。若 CLI 提前锁定了 `HomeSpec`，则 `HOME` 归属为 `"cli"`，
  profile 首次调用 `set_home()` 会自动让位，但再次调用仍会报错。

## 安全机制细节

### `PathGuard` 默认规则（`PathGuard.default_for`）

| 模式 | 范围 | 路径 |
| --- | --- | --- |
| `forbid_all` | 精确匹配 | `/`、`/home`、`ctx.host.home` |
| `forbid_all` | 子树匹配 | `/root`、`/boot`、`~/.ssh`、`~/.gnupg`、`~/.aws`、`~/.kube`、`~/.docker` |
| `forbid_rw` | 子树匹配 | `ctx.host.config_dir`、`ctx.profile.root`、`ctx.host.data_dir/shims`、`/etc`、`/proc`、`/sys`、`/dev` |
| `forbid_rw` | 精确匹配 | `ctx.host.data_dir`、`ctx.host.data_dir/homes` |

来自 `apps.toml`（`[security].forbid_all` / `forbid_rw`）及 `ctx.forbid_path(...)` 的规则
会追加到该列表中。`PathGuard.check_bind()` 会同时校验字面路径与（存在时的）`source.resolve()`。
`PathGuard.check_workdir()` 无论读写模式都会拒绝 `/etc`、`/proc`、`/sys`、`/dev`。

### `TrustPolicy` 与 `bwrap_run.user`

- Profile 与共享 feature 目录树内的所有文件/目录必须归属 `(euid, 0)`，且禁止 group/other
  写入位（标准 `755`/`644`）。
- 信任检查自动跳过 `__pycache__` 与 `.git` 目录。
- 拒绝 symlink 目录（包括通过 `--profile-path` 直接传入的情况）。
- 受信任的用户共享 feature 目录被挂载到 loader 管理的 `bwrap_run.user` 命名空间包中，
  不污染 `sys.path`。

## 开发与验证

```bash
uv sync
mypy --strict src tests
uv run --no-sync python -m unittest discover -s tests -v
```
