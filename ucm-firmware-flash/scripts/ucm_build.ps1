param(
    [Parameter(Mandatory=$true)][string]$ProjectDir,
    [switch]$Master
)

$ErrorActionPreference = "Stop"
$ProjectDir = [System.IO.Path]::GetFullPath($ProjectDir)
if (-not (Test-Path (Join-Path $ProjectDir "rtconfig.py"))) {
    Write-Error "Not a UCM project (rtconfig.py missing): $ProjectDir"
    exit 2
}

$env:PATH = "C:\Program Files\Git\usr\bin;$env:PATH"
$env:PYTHONPATH = Join-Path $ProjectDir "rt-thread/tools"
if ($Master) {
    $env:RTT_EXEC_PATH = "D:\riscv-tc\bin"
}

Push-Location $ProjectDir
try {
    py -m SCons 2>&1 | Select-Object -Last 40
    $rc = $LASTEXITCODE
    Write-Host "SCONS_EXIT=$rc"
    if ($rc -ne 0) { exit 3 }
} finally {
    Pop-Location
}

$bin = Join-Path $ProjectDir "rtthread.bin"
if (-not (Test-Path $bin)) { Write-Error "rtthread.bin missing"; exit 4 }
$img = [System.IO.File]::ReadAllBytes($bin)
Write-Host "BIN_SIZE=$($img.Length)"

# uboot header must be present in the image
$uboot = Join-Path $ProjectDir "uboot.bin"
if (Test-Path $uboot) {
    $u = [System.IO.File]::ReadAllBytes($uboot)
    $n = [Math]::Min($u.Length, $img.Length)
    $match = $true
    for ($i=0; $i -lt $n; $i++) { if ($u[$i] -ne $img[$i]) { $match = $false; break } }
    Write-Host "UBOOT_MATCH=$match (uboot=$($u.Length) bytes)"
    if (-not $match) { Write-Error "Image does not contain uboot header - app-only image will brick the board"; exit 5 }
} else {
    Write-Host "[!] uboot.bin not found locally; relying on flash script's image check"
}

Write-Host "BUILD_OK=$bin"
