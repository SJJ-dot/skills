# Driver, Build & Flash Reference (UCM200 / UC8288)

## Toolchain / environment

- RISC-V toolchain used by both projects: `D:\riscv-tc\bin` (the master's default `D:\Program Files (x86)\UCCHIP_IDE\riscv-gnu-toolchain\bin` does not exist).
  - Master `rtconfig.py` honours `RTT_EXEC_PATH` env override; slave can use its own default.
  - SCons `POST_ACTION` uses `cp`/`rm` → add `C:\Program Files\Git\usr\bin` to PATH.
- Python: `py -m SCons`. `PYTHONPATH=./rt-thread/tools` for master.
- Expected image: `rtthread.bin` ~310368 bytes containing a ~22736-byte uboot header. Validate by reading `uboot.bin` and comparing the first N bytes.

## UC-DAP5 driver

- Hardware: FT2232 `VID_0403 PID_6010`; control interface is `MI_01` (Interface 1), displayed as `UC-DAP5-xxxx (Interface 1)`.
- Required driver: **WinUSB** (`DEVPKEY_Device_Service = WinUSB`), `ProblemCode = 0`.
- If interface 1 is bound to FTDI driver, UcProgrammer reports `can not open` / cannot talk to target. Fix with the Zadig copy under `tools/ucm_flash/`: select interface 1 → WinUSB → install/replace driver.
- Check:
  ```powershell
  Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like "*VID_0403&PID_6010*MI_01*" }
  Get-PnpDeviceProperty -InstanceId '<id>' -KeyName DEVPKEY_Device_Service,DEVPKEY_Device_ProblemCode
  ```
- Re-enumeration: after swapping boards the device may appear in Device Manager but `-PresentOnly` misses it momentarily. Re-check and retry; serial interface (COM) may coexist but is not used by UcProgrammer.

## Flash scripts: master vs slave

| Project | Script |
|---|---|
| master (`ucm200_master`) | `tools/ucm_flash/flash.ps1` (wrapper) → calls `flash_gui.ps1` |
| slave (`ucm200_slave`) | `tools/ucm_flash/flash_gui.ps1` only — **no flash.ps1 wrapper** |

- `flash.ps1` wrapper lives in master project; calling a non-existent relative `.\tools\ucm_flash\flash.ps1` from a nested PowerShell fails (`-File parameter does not exist`). Always pass an **absolute** path to nested `powershell -File`.
- `flash_gui.ps1` internals: isolates UcProgrammer file list in `%TEMP%\ucm200_flash_img` (points `UcProgrammer.ini` `path=` there), verifies uboot in image, detects DAP + WinUSB fails fast, starts `UcProgrammer.exe`, selects the firmware row via UIA/mouse, clicks flash, polls result (default max 180 s), closes tool, restores ini.
- Tool log: `<project>/tools/ucm_flash/UcProgrammerV4.3.1/UcProgrammerV4.3.1/log.txt` (GBK-encoded, may render mojibake in UTF-8 readers).
- Flash success: `[OK] Flashed and verified`, `FLASH_EXIT=0`, flash phase ~10+ s.

## Exit codes

| Code | Meaning | Action |
|---|---|---|
| 0 | Flashed and verified | done |
| 3 | Tool reported failure; typically `执行复位 失败!` / `Flash 信息读取失败` | target chip not reachable over SWD — hardware/power/wiring, stop retrying |
| 4 | UC-DAP5 control interface not detected | reseat, wait re-enum, fix driver |
| other | see tool window / log | read log.txt |

## Image safety

- Never flash an app-only image: it erases the bootloader and bricks the board until a full uboot-containing image is reflashed.
- Master and slave images are different (verify SHA256 before flashing). Transparent/relay firmware is derived from master code — do not flash it onto slave boards.

## Boot / warmup

- Slave: fixed ~5 s LED boot sequence + ~3 s protocol warmup. Not answering queries during this window is normal.
- "Cold power-on does not run, pressing reset works" → suspect hardware POR/power rail/reset RC. Capture UART (COM7, 115200 8N1) on cold boot:
  - no output → chip not running (hardware)
  - `[boot]` but no `[LINK]` → WiOTA init/RF timing (software possible)
  - `[boot] done` + `[LINK]` → software fine, check RF/peer
