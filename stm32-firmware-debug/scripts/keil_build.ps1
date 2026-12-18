param(
  [Parameter(Mandatory=$true)][string]$Uv4,
  [Parameter(Mandatory=$true)][string]$Project,
  [Parameter(Mandatory=$true)][string]$Log
)

Get-Process UV4 -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 800

& $Uv4 -b $Project -j0 -o $Log | Out-Null

$lines = Get-Content $Log -Encoding UTF8
$hits = $lines | Select-String -Pattern "Error|Warning|\.axf"
$hits | ForEach-Object { Write-Output $_.Line }

if ($lines -match "Error\(s\)") {
  $summary = ($lines | Select-String -Pattern "Error\(s\)" | Select-Object -Last 1).Line
  Write-Output "BUILD_SUMMARY: $summary"
}
