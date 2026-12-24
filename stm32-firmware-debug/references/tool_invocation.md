# Tool Invocation Details

Generic invocation details. Replace every placeholder with values from the current project.

## PowerShell Invocation Pitfalls

1. **Do not write `$` in inline commands** — the outer shell consumes `$j`, `$_`, etc. Write a `.ps1` file and run:
   `powershell -NoProfile -ExecutionPolicy Bypass -File "<script.ps1>"`
2. **Chinese/non-ASCII paths get mangled by GBK decoding** in scripts. Copy such files to an ASCII temp path before processing.
3. **OpenOCD `-c "command with spaces"` gets split** when passed through `Start-Process -ArgumentList`. Put commands in a `.cfg` file and pass `-f <cfg>`.
4. **Do not use `echo` inside an OpenOCD `.cfg`** — it interrupts the script.
5. **`mdw` output does not reach stdout/stderr** — use `dump_image` to a binary file and parse it.

## Keil UV4

```
& "<UV4_PATH>" -b "<PROJECT.uvprojx>" -j0 -o "<BUILD_LOG>"
```
- Kill stale `UV4` first: `Get-Process UV4 -ErrorAction SilentlyContinue | Stop-Process -Force`
- Read log with `-Encoding UTF8`; require `0 Error(s), 0 Warning(s)`.
- `-j0` disables the progress dialog; `-o` sets the log file.

## OpenOCD Flash

```
Copy-Item "<RAW_HEX>" "<NO_SPACE_HEX>" -Force
& "<OPENOCD>" -f interface/stlink.cfg -f target/<MCU>.cfg `
  -c "program <NO_SPACE_HEX> verify reset exit"
```
- Success marker: `Verified OK`.
- `<MCU>.cfg` examples: `stm32f1x.cfg`, `stm32f4x.cfg`, `stm32l4x.cfg` — pick by actual chip.
- If the target is not halted/connected, check wiring and ST-Link driver before retrying.

## Serial Port

- Obtain port name and baud/format from the project or user; e.g. `COM4`, `9600,8,N,1`.
- A GUI serial tool may hold the port open. Close it (`taskkill /IM <tool>.exe /F`) before scripted access.
- Keepalive: if firmware resets the link after an idle timeout `T`, send a frame every `< T` interval.
- Double-confirm commands: two identical frames within the required window; first response is "armed", second is "applied".
- Parse responses byte by byte with explicit offsets; validate CRC before trusting fields.

## CRC16 Modbus

```powershell
function Get-Crc16([byte[]]$d) {
  $c = 0xFFFF
  foreach ($b in $d) {
    $c = $c -bxor $b
    for ($i=0; $i -lt 8; $i++) {
      if ($c -band 1) { $c = ($c -shr 1) -bxor 0xA001 } else { $c = $c -shr 1 }
    }
  }
  return $c
}
```
- Initial `0xFFFF`, polynomial `0xA001`.
- Append CRC **low byte first** to the data bytes to form the frame.
- Verify against a known-good frame from the protocol spec before use.

## SWD RAM Read

1. Resolve symbol addresses after each build:
   search `<MAP>` for lines like `^\s+<symbol>\s+0x`.
2. Write an OpenOCD config (see `scripts/ram_dump.cfg`):
   ```
   init
   halt
   dump_image <OUTPUT_BIN> <RAM_BASE> <LENGTH>
   resume
   exit
   ```
3. Parse binary: file offset = `address - RAM_BASE`, using `BitConverter` for U32/U16.
4. To trigger firmware actions, `mww <address> <value>` while halted, then `resume`.
5. Only keep SWD hooks in firmware if they do not affect normal operation; treat them as debug aids.

## Verification Checklist

- Build log: `0 Error(s), 0 Warning(s)`.
- Flash: `Verified OK`.
- Protocol changes: regenerate and validate CRC, low byte first.
- Firmware defaults in Flash: bump a config version so stale values are not retained.
- SWD reads: re-resolve `.map` addresses after every rebuild.
- Close competing serial utilities before listening.

## Tool Discovery: Keil MDK (UV4)

Known install location on this machine (verified 2026-12-24):

```
C:\Users\s\AppData\Local\Keil_v5\UV4\UV4.exe
```

Keil MDK is commonly installed per-user under `%LOCALAPPDATA%`, not in `C:\Program Files`. When resolving the UV4 path on any machine, check these locations in order:

1. `%LOCALAPPDATA%\Keil_v5\UV4\UV4.exe`  (i.e. `C:\Users\<user>\AppData\Local\Keil_v5\UV4\UV4.exe`)
2. `C:\Keil_v5\UV4\UV4.exe`
3. `C:\Program Files\Keil_v5\UV4\UV4.exe` / `C:\Program Files (x86)\Keil_v5\UV4\UV4.exe`

Quick PowerShell discovery:

```
Get-ChildItem "$env:LOCALAPPDATA\Keil_v5\UV4\UV4.exe",
              "C:\Keil_v5\UV4\UV4.exe",
              "C:\Program Files\Keil_v5\UV4\UV4.exe" -ErrorAction SilentlyContinue |
  Select-Object -ExpandProperty FullName
```

Related paths under a Keil install (useful for device packs / Flash algorithms):

- Device Family Packs: `%LOCALAPPDATA%\Keil_v5\ARM\PACK\<Vendor>\<Family>\<Version>\`
- e.g. `GigaDevice\GD32F5xx_DFP\<version>\` contains the GD32F5 Flash algorithm used by ST-Link / J-Link / CMSIS-DAP in Keil.
