param(
  [Parameter(Mandatory=$true)][string]$Port,
  [Parameter(Mandatory=$true)][int]$Baud,
  [string]$KeepAlive = "",
  [int]$KeepAliveMs = 2000,
  [int]$PollMs = 300,
  [int]$DurationSec = 20
)

$sp = New-Object System.IO.Ports.SerialPort($Port, $Baud, "None", 8, "One")
$sp.ReadTimeout = 300
$sp.Open()

function Send-Hex([string]$hex) {
  $b = $hex -split ' ' | Where-Object { $_ } | ForEach-Object { [byte]('0x' + $_) }
  $sp.Write($b, 0, $b.Length)
}
function To-Hex($bytes) { ($bytes | ForEach-Object { $_.ToString("X2") }) -join ' ' }

$lastKeep = [System.Diagnostics.Stopwatch]::StartNew()
$sw = [System.Diagnostics.Stopwatch]::StartNew()
try {
  while ($sw.Elapsed.TotalSeconds -lt $DurationSec) {
    if ($KeepAlive -and $lastKeep.ElapsedMilliseconds -ge $KeepAliveMs) {
      Send-Hex $KeepAlive
      $lastKeep.Restart()
    }
    if ($sp.BytesToRead -gt 0) {
      $buf = New-Object byte[] $sp.BytesToRead
      $n = $sp.Read($buf, 0, $buf.Length)
      Write-Output ("RX: " + (To-Hex $buf[0..($n-1)]))
    }
    Start-Sleep -Milliseconds $PollMs
  }
} finally {
  $sp.Close()
}
