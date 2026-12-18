# Skills

本仓库只收录两个常用 skill：STM32 固件调试与嘉立创EDA布线加速。

## Skill 一览

| Skill | 功能 |
|---|---|
| `stm32-firmware-debug` | 从 AI 侧驱动 STM32 固件工具链：Keil UV4 构建、OpenOCD/ST-Link 烧录校验、串口监控（含保活帧/双重确认）、Modbus CRC16 帧生成、SWD 直读 RAM 变量（每次重编译后从 `.map` 重解析符号地址），以及「先复现加日志、再逐步验证」的证据驱动调试法。只提供通用调用方法，不含项目专属路径/地址/帧参数。 |
| `lceda-pro-hw-design` | **AI 辅助嘉立创高效布线方案**：从板级快照识别网络/焊盘/障碍，先出布线方案（网络分级、层策略、线宽/间距、关键网络优先），再用 A* 批量规划 45° 走线与多层换孔，多网络一次落线、一次 DRC 收敛；含单网络 `route_plan.py` 与多网络 `route_batch.py` 规划器及 API/走线核对参考文档。 |

## 备注

- `stm32-firmware-debug` 来自 CodeBuddy 的用户级目录 `C:\Users\s\.codebuddy\skills`，`lceda-pro-hw-design` 来自 WorkBuddy 的用户级目录 `C:\Users\s\.workbuddy\skills`。
- 源目录中的原件均已保留，需要时可重新收集。
