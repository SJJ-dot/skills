---
name: ucm-firmware-flash
display_name: "UCM200固件烧录与组网"
display_name_zh: "UCM200固件烧录与组网"
display_name_en: "UCM200 Firmware Flash & Debug"
description: "UCM200（UC8288 / WiOTA）主从机固件编译、UC-DAP5 驱动、UcProgrammer 烧录校验与 WiOTA 组网/透传排障；涉及 UCM/UCM200、UC-DAP5、UcProgrammer、烧录、WiOTA 组网、透传通道或主从机不通时使用。"
description_zh: "UCM200（UC8288 / WiOTA）主从机固件编译、UC-DAP5 驱动、UcProgrammer 烧录校验与 WiOTA 组网/透传排障；涉及 UCM/UCM200、UC-DAP5、UcProgrammer、烧录、WiOTA 组网、透传通道或主从机不通时使用。"
description_en: "Build, flash, and debug UCM200 (UC8288 / WiOTA) master and slave firmware with UcProgrammer over UC-DAP5 (FT2232), including WinUSB/Zadig driver setup, SCons toolchain overrides, boot/uboot image checks, flash-failure diagnosis, WiOTA network parameter alignment, strict-poll mode, and master/slave transponder troubleshooting. Use when the user mentions UCM/UCM200, 主机/从机固件, 天空端, UC-DAP5, UcProgrammer, 烧录/固件, WiOTA 组网参数, 透传通道, Zadig 驱动, or two modules not communicating."
---
# UCM Firmware Flash & Debug

## Overview

提供 UCM200（UC8288 + WiOTA）主机/从机固件的编译、烧录、驱动安装与联调排障方法。覆盖从源码到 airlink 的闭环：SCons 编译 → 镜像校验 → UC-DAP5 驱动 → UcProgrammer 烧录 → 故障判别 → WiOTA 参数对齐 → 严格轮询/透传行为。所有项目专属路径、镜像大小、参数值都写在 references 中，按需加载，不凭记忆臆造。

## Core principles

1. **先区分主机/从机/透传镜像，绝不混烧。** 烧前核对镜像 SHA256 与目标板类型；主机与从机镜像不同，透传版是主机代码修改而来。
2. **镜像必须含 uboot。** 只烧 app 会擦掉 bootloader 导致板子变砖，直到重新烧入含 uboot 的完整镜像。
3. **先确认目标芯片连得上，再谈重试。** `执行复位 失败!` / `Flash 信息读取失败` 是目标板硬件/供电/SWD 连接问题，重试无用；要现场量供电、查共地、做良品板对照。
4. **UC-DAP5 的 interface 1 (MI_01) 必须是 WinUSB 驱动。** 若被 FTDI 驱动占用，工具打不开目标；用随附 Zadig 重绑。
5. **验证每阶段再进入下一阶段。** 编译成功 → 镜像校验 → 工具识别 → 烧录校验 → 运行证据。
6. **无不入网流程。** WiOTA 不是 LoRaWAN，没有 join/nid/class；"绑定"是 APP 层 0x12/0x13 握手，主机纯透传不参与。

## Workflow decision tree

- 需要编译固件 → **1. Build**
- 需要下载器驱动/识别不到 → **2. Driver setup**
- 需要烧录/校验 → **3. Flash**
- 烧录报复位/Flash 错误 → **4. Flash failure diagnosis**
- 两模块烧完不通 → **5. WiOTA network alignment**
- 从机不回帧/APP 离线 → **6. Strict-poll & APP binding**
- 需要核对参数/排障清单 → **7. References**

## 1. Build

调用 `scripts/ucm_build.ps1`，传入项目目录（从机 `ucm200_slave` 或主机 `ucm200_master`）。脚本处理：

- PATH 注入 `C:\Program Files\Git\usr\bin`（POST_ACTION 需要 `cp`/`rm`）
- 主机默认工具链路径不存在 → 用 `RTT_EXEC_PATH` 覆盖为从机那套可用的 `D:\riscv-tc\bin`
- `py -m SCons`，要求退出码 0
- 产物 `rtthread.bin` 校验大小与 uboot 头（uboot 必须存在）

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ucm_build.ps1 -ProjectDir "d:\dev\CCPP\ucm200_slave"
powershell -ExecutionPolicy Bypass -File scripts/ucm_build.ps1 -ProjectDir "d:\dev\CCPP\ucm200_master" -Master
```

若源码未变，SCons 报 `' is up to date'` 属正常，直接用现有 bin。

## 2. Driver setup

调用 `scripts/ucm_driver_check.ps1` 检查 UC-DAP5 是否存在、interface 1 的驱动服务与问题码。

- 目标设备：`VID_0403&PID_6010&MI_01`，描述 `UC-DAP5-... (Interface 1)`
- 要求：`Service = WinUSB`、`ProblemCode = 0`
- 若服务是 FTDI → 用项目 `tools/ucm_flash/` 下附带的 Zadig 把 **interface 1** 重绑为 WinUSB
- 换板/重插后 USB 重枚举有延时：`Get-PnpDevice -PresentOnly` 查到再烧，必要时重试

细节见 `references/driver_and_flash.md`。

## 3. Flash

**先确认是哪种项目**：从机目录只有 `flash_gui.ps1`（无包装脚本）；主机目录有 `flash.ps1` 包装。嵌套 `powershell -File` 必须用绝对路径，否则相对路径解析失败。

调用 `scripts/ucm_flash.ps1`，它统一处理：下载器检测 → 选正确脚本 → 最多 N 次重试 → 退出码解析。

```powershell
powershell -ExecutionPolicy Bypass -File scripts/ucm_flash.ps1 -ProjectDir "d:\dev\CCPP\ucm200_slave" -Attempts 3
```

成功标志：`[OK] Flashed and verified`、`FLASH_EXIT=0`，工具日志 flash phase 通常 10 秒以上。退出码含义见 references。

## 4. Flash failure diagnosis

| 现象 | 结论 | 处理 |
|---|---|---|
| `UC-DAP5 not detected` / 退出码 4 | 下载器未就绪或驱动错 | 重插、`-PresentOnly` 复查、Zadig 重绑 WinUSB |
| `执行复位 失败!` + `Flash 信息读取失败` / 退出码 3 | SWD 连不上目标芯片 | **停止重试**；量目标板 3.3V、查 SWDIO/SWCLK/GND 共地、做良品板对照 |
| 工具窗口报 `can not open` | interface 1 驱动被 FTDI 占用 | Zadig 重绑 WinUSB |
| 镜像校验失败 | bin 不含 uboot | 重新编译，确认从完整镜像烧 |
| 烧录成功但不运行 | 引导/暖机或 POR | 等 5s LED + 3s 协议暖机；冷上电不跑按复位才跑 → 抓 COM7 串口日志判别硬件 POR |

**关键纪律**：退出码 3 时反复点烧录不会改变结果，不要连续重试；先排除硬件。

## 5. WiOTA network alignment

两模块要通，只需两件事：物理层参数两端完全一致 + 至少一方主动发帧。代码里显式设置的参数主机/从机本就一致（subsystemid `0x5A5A5A5A`、freq 137、CRC 1、MCS3、detect 0、重传 2、子帧 4、自动功率 107）。真正的坑：

1. Flash 静态参数 `symbol_length/bandwidth/spectrum_idx/pz/btvalue/pp` 代码不显式设置，两端烧录历史不同就可能不一致 → 物理层失联。
2. `freq_idx` 请求 137 实测回读 **160**，按回读值对齐，别只看代码常量。
3. 这不是字节透传而是**帧透传**：主机 `relay_frame_check()` 校验帧头/版本/长度/CRC16，非法帧直接丢弃。
4. 从机严格轮询 `UCM_POLL_ONLY=1`：只回**单播** `0x14`，广播点名被忽略；`0x13` 绑定应答是唯一主动帧。
5. 主机不主动发无线帧，`0x20`/`0x31` 只走串口；两个都烧透传固件的模块都上电不通是必然的。

完整参数表、地址规则、透传排查清单见 `references/wiota_network_and_transparent.md`。

## 6. Strict-poll & APP binding

- APP 绑定 = 广播 `0x12`（data `{0x01}`）→ 从机随机 0.5~1.2s 回 `0x13`（src=自身 id），主机透传不解析。
- 从机每上电 `s_master_id=0`，从下行帧 `src` 学习主机地址；id = 模块 ID 末 4 字节（大端）。
- 设备 addr（1 起）只在 APP 显示，不上空口。
- 上线/离线都只看"有没有收到帧"：APP 每轮单播 `0x14`，静默 12s 判离线；收到 `0x01` 才 markAlive。
- 离线统计口径：帧率归 0、RSSI/SNR 显示 `~`、丢包/RTT 显示无数据、收/发帧 = 实收/APP 实发。

## 7. References

加载策略：仅在任务需要时读取，保证 SKILL.md 精简。

- `references/driver_and_flash.md` — UC-DAP5/WinUSB/Zadig、SCons 编译细节、UcProgrammer 退出码、镜像 uboot 校验、工具日志位置、PowerShell 嵌套绝对路径坑。
- `references/wiota_network_and_transparent.md` — 主从初始化序列、组网参数表、绑定/地址规则、严格轮询、透传排查 7 步清单。
- `scripts/ucm_build.ps1` — 参数化编译 + 镜像校验。
- `scripts/ucm_driver_check.ps1` — 下载器/驱动状态检查。
- `scripts/ucm_flash.ps1` — 参数化烧录，含检测与重试。
