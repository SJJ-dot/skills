---
name: stm32-firmware-debug
display_name: "STM32固件调试"
display_name_zh: "STM32固件调试"
display_name_en: "STM32 Firmware Debug"
description: "驱动 STM32 固件工具链：Keil UV4 构建、OpenOCD/ST-Link 烧录、串口监控、Modbus CRC16、SWD 直读 RAM 与证据驱动调试；涉及 Keil/UV4、OpenOCD、ST-Link/SWD、串口、Modbus CRC、固件烧录或嵌入式调试时使用。"
description_zh: "驱动 STM32 固件工具链：Keil UV4 构建、OpenOCD/ST-Link 烧录、串口监控、Modbus CRC16、SWD 直读 RAM 与证据驱动调试；涉及 Keil/UV4、OpenOCD、ST-Link/SWD、串口、Modbus CRC、固件烧录或嵌入式调试时使用。"
description_en: "Drive STM32 firmware toolchains from an AI agent: Keil UV4 builds, OpenOCD/ST-Link flashing, serial port monitoring, Modbus CRC16, SWD RAM reads, and evidence-driven debugging. Use when the user mentions Keil/UV4, OpenOCD, ST-Link/SWD, serial monitoring, Modbus CRC, firmware flashing, or embedded bug debugging. Provides generic tool invocation methods only, with no project-specific paths, addresses, frames, or parameters."
---
# STM32 Firmware Debug

## Overview

Provide a repeatable way to drive the firmware toolchain from an AI agent: build with Keil UV4, flash with OpenOCD over ST-Link, observe runtime state through a serial port or SWD RAM reads, and debug with evidence rather than guesses. All project-specific values (paths, COM ports, baud rates, addresses, frames, parameter IDs) must come from the current project or the user -- never from this skill.

## Core Principles

1. **Never invent project-specific values.** Read them from the current project's docs/code, or ask the user. Use placeholders in examples.
2. **Confirm tool paths before invoking.** Resolve the actual executable and project file paths in the current environment; do not assume installed locations. For Keil UV4, see the "Tool Discovery: Keil MDK (UV4)" section in `references/tool_invocation.md` for typical install locations and how to locate `UV4.exe`.
3. **Verify every stage before moving on.** Build log clean -> flash verified -> runtime evidence captured. Do not skip stages.
4. **Prefer evidence over guesses.** For hard-to-reproduce bugs, add step logs first, ask the user to run and report, then locate the root cause from the logs.
5. **Keep project conventions out of this skill.** This skill holds methods, not the target project's addresses, frames, profiles, or calibration values.

## Workflow Decision Tree

- Need a firmware binary -> **1. Keil UV4 Build**
- Need to program the chip -> **2. OpenOCD Flash**
- Need to observe live protocol/text output -> **3. Serial Monitor**
- Need to build or validate a request frame -> **4. CRC16**
- Text logs unavailable, need variables/state -> **5. SWD RAM Read**
- Behavior is wrong or intermittent -> **6. Debugging Methodology**

## 1. Keil UV4 Build

Invoke `scripts/keil_build.ps1` with the real UV4 path, `.uvprojx` path, and a log path.

- Kill stale `UV4` processes before building.
- Use UV4 background mode: `-b <proj> -j0 -o <log>`.
- Read the log as UTF-8 and grep for `Error|Warning` -- require `0 Error(s)`.
- Report the exact error lines if the build fails; do not proceed to flash.

## 2. OpenOCD Flash

Invoke `scripts/openocd_flash.ps1` with the OpenOCD executable, target config, raw hex, and a no-space burn path.

- Copy the raw hex to a path with **no spaces** first; spaced paths break OpenOCD `program`.
- Command shape: `program <hex> verify reset exit`.
- Success marker: `Verified OK`. If absent, stop and report.
- Select the correct target config (e.g. `stm32f1x.cfg`) for the actual MCU.

## 3. Serial Monitor

Invoke `scripts/serial_monitor.ps1` with port, baud rate, and an optional keepalive frame.

- Obtain port/baud/frame format from the project or user; never hardcode them.
- If the firmware powers down or resets the link after an idle timeout, send a keepalive frame at intervals shorter than that timeout.
- For double-confirm commands, send the identical frame twice inside the required window and treat the second response as the result.
- Stop the competing serial utility (e.g. a GUI monitor) before opening the port.

## 4. CRC16

Invoke `scripts/crc16.ps1 -Hex "<space separated bytes>"` to get the CRC and the full frame.

- Parameters: initial `0xFFFF`, polynomial `0xA001`, CRC bytes **low byte first** in the frame.
- Validate any known frame before trusting generated ones.

## 5. SWD RAM Read

When text logs are unavailable (e.g. UART is dedicated to a radio module), read variables directly over SWD.

- After **every** rebuild, re-resolve symbol addresses from the `.map` file -- addresses change between builds.
- Use `scripts/ram_dump.cfg` as the OpenOCD config: `halt` -> `dump_image <out> <base> <len>` -> `resume` -> `exit`.
- Do not use `mdw` for bulk reads; its output does not reach stdout/stderr. Dump binary and parse.
- Parse with the file offset equal to `address - RAM_BASE`. To trigger an action, write via `mww <address> <value>` then `resume`.

## 6. Debugging Methodology

Follow `references/debugging_methodology.md`. In short:

- Reproduce first; capture the actual branch taken and state values.
- Add step logs at branch entries, state changes, if/else, and callbacks -- with a uniform prefix for filtering.
- Ask the user to run once and report logs before changing logic.
- Change one thing at a time and verify with a closed loop (build -> flash -> runtime evidence).
- Check for stale persistence (Flash config versions) and stale symbol addresses before suspecting logic.

## Resources

### scripts/

Executable helpers -- pass real values as parameters; none contain project constants.

- `keil_build.ps1` -- build via UV4 and check the log.
- `openocd_flash.ps1` -- copy hex to no-space path, flash, verify.
- `serial_monitor.ps1` -- parameterized serial read/write with optional keepalive.
- `crc16.ps1` -- Modbus CRC16 and frame assembly.
- `ram_dump.cfg` -- OpenOCD RAM dump template.

### references/

Detailed material -- load only when the task needs it.

- `tool_invocation.md` -- command-line invocation details, PowerShell pitfalls, OpenOCD config rules, symbol lookup.
- `debugging_methodology.md` -- evidence-driven debugging workflow and verification checklist.
