param([string]$ExpectedService = "WinUSB")

$dap = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
         Where-Object { $_.InstanceId -like "*VID_0403&PID_6010*MI_01*" })
Write-Host "DAP_PRESENT=$($dap.Count)"
foreach ($d in $dap) {
    Write-Host "DAP=$($d.FriendlyName)  STATUS=$($d.Status)  ID=$($d.InstanceId)"
    $svc = Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName "DEVPKEY_Device_Service" -ErrorAction SilentlyContinue
    $prob = Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName "DEVPKEY_Device_ProblemCode" -ErrorAction SilentlyContinue
    $svcVal = if ($svc) { $svc.Data } else { "?" }
    $probVal = if ($prob) { $prob.Data } else { "?" }
    Write-Host "SERVICE=$svcVal  PROBLEM_CODE=$probVal"
    if ($svcVal -ne $ExpectedService -or "$probVal" -ne "0") {
        Write-Host "[X] Driver not ready. Rebind interface 1 (MI_01) to $ExpectedService with the bundled Zadig, then replug UC-DAP5."
        exit 3
    }
}
if ($dap.Count -eq 0) {
    Write-Host "[X] UC-DAP5 control interface not detected. Reseat the programmer, wait for re-enumeration, and retry."
    exit 4
}
Write-Host "DRIVER_OK"
