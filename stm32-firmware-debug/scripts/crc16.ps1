param(
  [Parameter(Mandatory=$true)][string]$Hex
)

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

$bytes = $Hex -split ' ' | Where-Object { $_ } | ForEach-Object { [byte]('0x' + $_) }
$crc = Get-Crc16 $bytes
$lo = $crc -band 0xFF
$hi = ($crc -shr 8) -band 0xFF
Write-Output ("CRC: 0x{0:X4}" -f $crc)
Write-Output ("FRAME: " + (($bytes + [byte]$lo + [byte]$hi | ForEach-Object { $_.ToString("X2") }) -join ' '))
