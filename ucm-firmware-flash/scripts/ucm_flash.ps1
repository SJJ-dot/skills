param(
    [Parameter(Mandatory=$true)][string]$ProjectDir,
    [int]$Attempts = 3,
    [int]$RetryDelaySec = 2
)

$ErrorActionPreference = "Stop"
$ProjectDir = [System.IO.Path]::GetFullPath($ProjectDir)

# wrapper exists only in master; slave project has flash_gui.ps1 directly
$wrapper = Join-Path $ProjectDir "tools\ucm_flash\flash.ps1"
$gui = Join-Path $ProjectDir "tools\ucm_flash\flash_gui.ps1"
if (Test-Path $wrapper) {
    $script = $wrapper
} elseif (Test-Path $gui) {
    $script = $gui
} else {
    Write-Error "No flash script found under $ProjectDir\tools\ucm_flash"
    exit 2
}

$bin = Join-Path $ProjectDir "rtthread.bin"
if (-not (Test-Path $bin)) { Write-Error "rtthread.bin missing; run ucm_build.ps1 first"; exit 2 }
$b = [System.IO.File]::ReadAllBytes($bin)
Write-Host "BIN_SIZE=$($b.Length)"

Push-Location $ProjectDir
try {
    $ok = $false
    for ($i=0; $i -lt $Attempts; $i++) {
        $dap = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
                 Where-Object { $_.InstanceId -like "*VID_0403&PID_6010*MI_01*" })
        Write-Host "TRY$i DAP_PRESENT=$($dap.Count)"
        if ($dap.Count -eq 0) {
            Start-Sleep -Seconds $RetryDelaySec
            continue
        }
        # nested powershell -File MUST use absolute path (relative fails)
        powershell -ExecutionPolicy Bypass -File "$script"
        $rc = $LASTEXITCODE
        Write-Host "FLASH_EXIT=$rc"
        if ($rc -eq 0) { $ok = $true; break }
        if ($rc -eq 3) {
            Write-Host "[X] Exit 3: target reset / Flash read failed. STOP retrying - check board power, SWDIO/SWCLK/GND, common ground, then do a known-good board comparison."
            break
        }
        Start-Sleep -Seconds $RetryDelaySec
    }
    if (-not $ok) { Write-Host "FLASH_FAILED"; exit 1 }
} finally {
    Pop-Location
}
Write-Host "FLASH_OK"
