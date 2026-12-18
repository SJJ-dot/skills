# Skills

本仓库收录三个常用 skill：STM32 固件调试、UCM200 固件烧录调试、嘉立创EDA布线加速（含改板/BOM 属性变更）。

## Skill 一览

| Skill | 功能 |
|---|---|
| `stm32-firmware-debug` | 从 AI 侧驱动 STM32 固件工具链：Keil UV4 构建、OpenOCD/ST-Link 烧录校验、串口监控（含保活帧/双重确认）、Modbus CRC16 帧生成、SWD 直读 RAM 变量（每次重编译后从 `.map` 重解析符号地址），以及「先复现加日志、再逐步验证」的证据驱动调试法。只提供通用调用方法，不含项目专属路径/地址/帧参数。 |
| `ucm-firmware-flash` | UCM200（UC8288 / WiOTA）主机/从机固件的编译、UC-DAP5 驱动（WinUSB/Zadig）、UcProgrammer 烧录与校验、失败诊断（复位/Flash 错误判别）、WiOTA 组网参数对齐（137→160 回读、Flash 静态参数）、严格轮询与绑定、透传通道排障。含参数化脚本 `ucm_build.ps1` / `ucm_driver_check.ps1` / `ucm_flash.ps1`。 |
| `lceda-pro-hw-design` | **嘉立创EDA布线加速**：本地板级快照缓存（过期自动刷新）→ 单网络 `route_plan.py` / 多网络 `route_batch.py` A* 规划 45° 走线与多层换孔 → 一次落线 → `verify` 自动重启 + 快照 + DRC + 丝印检查。改板换料支持 `part` 按立创编号查封装焊盘/引脚并比较当前焊盘是否可直替、`bom-edit` 批量改原理图 BOM/器件属性、`sync`/`verify --sync` 强制同步 PCB，避免 `Netlist Error` 多跑一轮 DRC。 |

## lceda-pro-hw-design 常用命令

```bash
# 一键验证：可选同步原理图 → 重启 → 快照 → DRC → 丝印检查
python scripts/lceda_runner.py verify --sync

# 换料前核对：按立创编号查封装/引脚/参数，并比较当前位号焊盘是否可直替
python scripts/lceda_runner.py part C20624725 --compare-des L3 --out logs/part.json

# 批量改原理图属性（Add into BOM / Manufacturer Part / Supplier Part 等），改完立即同步 PCB
python scripts/lceda_runner.py bom-edit \
  --set "D11:Add into BOM=yes" \
  --set "L3:Manufacturer Part=FACM7060F-701T" --sync

# 点对点 / 多网络 A* 布线规划（本地计算，输出一个落线 JS）
python scripts/route_plan.py --snap logs/board_snap.json --net HV_RAW --from C42.1 --to C43.1 --layer 1 --width 16 --clearance 8 --out logs/route_apply.js
python scripts/route_batch.py --snap logs/board_snap.json --tasks tasks.json --out logs/route_batch_apply.js --json logs/route_batch_plan.json
```

流程规范、BOM 属性变更 SOP、批量任务清单格式与常见坑见 `lceda-pro-hw-design/SKILL.md`；API 速查与踩坑见 `references/api_cookbook.md`。

## 备注

- `stm32-firmware-debug` 来自 CodeBuddy 的用户级目录 `C:\Users\s\.codebuddy\skills`，`lceda-pro-hw-design` 来自 WorkBuddy 的用户级目录 `C:\Users\s\.workbuddy\skills`。
- `ucm-firmware-flash` 同时安装到 CodeBuddy 与 WorkBuddy 的用户级目录（内容与本仓库一致），打包件在 `dist/ucm-firmware-flash.zip`。
- 源目录中的原件均已保留；本仓库版本与用户级目录保持同步（含 `route_batch.py`、`sync`/`bom-edit`/`part`/`verify` 命令）。
