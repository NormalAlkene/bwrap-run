# 调试与 CLI 覆盖

[English](debugging.md) | [中文](debugging.zh.md) · [返回 README](../../README.zh.md)

本指南介绍如何诊断最终沙箱配置、预览 `bwrap` 参数、调试通过 shim 调用的命令、
从命令行临时覆盖 `HOME` 策略，以及理解常见报错。

## 诊断模式（`--inspect`）

`--inspect` 会美化输出最终解析出的沙箱摘要，整个过程纯规划，**不会**启动 `bwrap`、
**不会**申请 `memfd`，也**不会**在宿主机创建目录：

```bash
bwrap-run --profile-path examples/omp --inspect -- omp --continue
```

输出内容包含：

- Profile 元数据（`name`、`root`、`invoked_as`、目标 `command`）。
- 当前 `HOME` 策略（`tmpfs` 或 `bind`、沙箱路径、宿主机路径/大小）。
- 已应用的 features 与 presets。
- 命名空间与会话开关（`share_net`、`disable_userns`、`new_session`、`hostname`、`chdir`）。
- 按最终顺序排列的挂载操作及其归属名称。
- 环境变量及其归属名称（默认自动脱敏疑似密钥的变量值）。
- 预览版 `bwrap` 命令行（其中的敏感 `--setenv` 值同样会自动脱敏）。

常用附加参数：

- `--show-secrets`：关闭脱敏，显示疑似密钥环境变量与预览命令行中的真实值。
- `--show-data`：显示 `bind_data(...)` 内存载荷的预览内容。

## 预览原生 `bwrap` 参数（`--print-args`）

以 JSON 数组格式输出预览版 `bwrap` 参数：

```bash
bwrap-run --profile-path examples/omp --print-args -- omp --continue
```

因为规划阶段不分配内核文件描述符，`bind_data(...)` 会显示为 `<memfd:/destination>` 占位符。

## 调试通过 Shim 调用的命令

由于 symlink shim 会把所有命令行参数原封不动透传给目标程序，调试时请使用环境变量：

```bash
BWRAP_RUN_INSPECT=1 agy --help
BWRAP_RUN_PRINT_ARGS=1 omp --continue
```

## 临时覆盖 `HOME` 策略

无需修改 profile，可在单次启动时从命令行覆盖 `HOME`：

```bash
# 使用临时 tmpfs HOME
bwrap-run --profile agy --home tmpfs --sandbox-home-path /home/anonymous -- agy

# 限制 tmpfs HOME 大小为 512 MiB
bwrap-run --profile agy --home tmpfs --sandbox-home-path /home/anonymous --home-size 536870912 -- agy

# 绑定指定宿主机目录作为 HOME
bwrap-run --profile agy --home bind --sandbox-home-path /home/morn --host-home-path /data/agy-home -- agy
```

传入 `--home` 后，profile 中首次调用的 `ctx.set_home(...)` 会自动让位。

## 常见报错

| 异常类型 | 常见原因 | 解决方法 |
| --- | --- | --- |
| `ConfigurationError` | 两个 feature 对同一环境变量调用 `set()`、重复绑定同一目标路径且未传 `replace=True`，或声明了矛盾开关（如同时调用 `share_net()` 与 `isolate_net()`）。 | 根据报错中的双方归属名消除重复，改用 `env.override()` / `env.default()`，或显式传 `replace=True`。 |
| `SecurityError` | `bind()` 或 `Workdir` 命中了 `PathGuard` 的 `forbid_all` / `forbid_rw` 规则（或试图把系统目录作为 `cwd` 挂载）。 | 切换到安全工作目录；若命中 `forbid_rw` 可改用 `mode="ro"`；若确需放行则传 `allow_unsafe=True`。 |
| `ProfileError` | 未找到 profile、缺少 `configure(ctx)`、目录树含 symlink 目录，或 profile/feature 文件存在 group/other 写入权限。 | 用 `--list-profiles` 检查搜索路径，移除 symlink 目录，并执行 `chmod 755`（目录）/ `chmod 644`（文件）。 |
