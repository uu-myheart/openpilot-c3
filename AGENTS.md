# 本仓库开发约定

没有特殊说明时，按下面做。用户当场另说的，以当场为准。

## 在哪改代码

默认在远程设备上改，不要在本地仓库开发。

- SSH：`comma-h29k`
- 代码：`/data/openpilot`

## 改完什么时候停

代码写完就算完成。不要编译，不要重启进程，不要热加载，不要 `scons`、不要 `pkill` UI/`card`/manager。

改完用中文说明：

1. 改了哪些文件
2. **怎么才能生效**（例如：重启 UI、重新进 onroad、`card` 再启动才会读新 parser、改了 `params_keys.h` 需要重编 `libparams` 等）

让用户自己决定何时编译、重启。

## 不要擅自做主

任何的疑问需要做决定或者觉得不合理的地方，不要先开发，先停下来充分讨论，全都讨论清楚了再开发。

## 同步 sunnypilot
sunnypilot:https://github.com/sunnypilot/sunnypilot

本仓库从 sunnypilot 分支分叉而来，已经改过很多功能，并加入了很多自定义功能。最重要的是兼容 C3：C3 的 panda 用的是 STM32F4。官方 sunnypilot 只支持 C3X 和 C4（H7）。

以后每次和 sunnypilot 同步，都要保留这些自定义功能。更要保留 C3 兼容，不能为了跟上官方而拆掉 F4 panda。冲突先讨论，用户同意后再改。没有用户要求时不提交。

sync日期：2026-10-16

主项目合并提交 `0efc5cfab`，对齐的 `sp/master` 是 `f7bc31f20`（`ci: no hook (#2055)`）。

| 仓库 | 当前提交 | 本次对齐的上游提交 | 说明 |
|---|---|---|---|
| 主项目 | `0efc5cfab` | `f7bc31f20` | 本地与 `sp/master` 的合并 |
| `panda` | `6fa9dbb9` | `4230530f` | 保留 C3 / STM32F4，合入 sunnypilot panda #126 |
| `opendbc_repo` | `7627ad06` | `b2acec1d` | 本地与 sunnypilot opendbc #523 的合并 |
| `tinygrad_repo` | `fe5d3169b` | `fe5d3169b` | 无本地独有提交，快进到 `sp/master` 的 gitlink |
| `msgq_repo` | `e7396e76` | `e7396e76` | 已与 `sp/master` 相同 |
| `rednose_repo` | `28d4a7f6` | `28d4a7f6` | 已与 `sp/master` 相同 |
| `teleoprtc_repo` | `1aa8fc43` | `1aa8fc43` | 已与 `sp/master` 相同 |
| `openpilot/sunnypilot/neural_network_data` | `03cac2d3` | `03cac2d3` | 已与 `sp/master` 相同 |
