param(
  [Parameter(Mandatory=$true)][string]$Openocd,
  [Parameter(Mandatory=$true)][string]$InterfaceCfg,
  [Parameter(Mandatory=$true)][string]$TargetCfg,
  [Parameter(Mandatory=$true)][string]$RawHex,
  [Parameter(Mandatory=$true)][string]$BurnHex
)

Copy-Item $RawHex $BurnHex -Force

$burnPath = $BurnHex -replace '\\','/'
Write-Output "FLASHING: $burnPath"

& $Openocd -f $InterfaceCfg -f $TargetCfg `
  -c "program $burnPath verify reset exit" 2>&1 |
  ForEach-Object { Write-Output $_ }
