[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('01', '02', '03')]
    [string]$Mode,

    [ValidateRange(1, 1800)]
    [int]$Seconds = 240,

    [string]$Gpu = '00000000:01:00.0'
)

$ErrorActionPreference = 'Stop'
$smi = (Get-Command nvidia-smi.exe -CommandType Application).Source
$identity = & $smi -i $Gpu '--query-gpu=name,pci.bus_id,driver_version' '--format=csv'
if ($LASTEXITCODE -ne 0 -or $identity.Count -ne 2 -or $identity[1] -notmatch '^NVIDIA GeForce RTX 2050,') {
    throw "RTX 2050 не найдена по PCI-адресу $Gpu"
}

$fields = @(
    'timestamp', 'pstate', 'utilization.gpu', 'utilization.memory', 'memory.used'
    'temperature.gpu', 'clocks.current.graphics', 'clocks.current.memory'
    'power.draw', 'power.limit', 'enforced.power.limit'
    'clocks_event_reasons.active', 'clocks_event_reasons.gpu_idle'
    'clocks_event_reasons.sw_power_cap', 'clocks_event_reasons.sw_thermal_slowdown'
    'clocks_event_reasons.hw_thermal_slowdown', 'clocks_event_reasons.hw_power_brake_slowdown'
    'clocks_event_reasons.board_limit', 'clocks_event_reasons.reliability'
)
$query = '--query-gpu=' + ($fields -join ',')
$logs = Join-Path (Split-Path -Parent $PSScriptRoot) 'logs'
$stamp = [DateTimeOffset]::UtcNow.ToString('yyyyMMddTHHmmss.fffffffZ')
$run = Join-Path $logs "tm2121-windows-rtx2050-$stamp-mode-$Mode"
New-Item -ItemType Directory -Path $run | Out-Null
$identity | Set-Content -LiteralPath (Join-Path $run 'gpu-identity.csv') -Encoding utf8
$csv = Join-Path $run 'gpu.csv'

Write-Host "Каталог прогона: $run"
$timer = [Diagnostics.Stopwatch]::StartNew()
for ($sample = 0; $sample -lt $Seconds; $sample++) {
    $delay = $sample * 1000 - $timer.ElapsedMilliseconds
    if ($delay -gt 0) { Start-Sleep -Milliseconds $delay }

    $reading = & $smi -i $Gpu $query '--format=csv,nounits'
    if ($LASTEXITCODE -ne 0 -or $reading.Count -ne 2) {
        throw "nvidia-smi не вернул строку телеметрии для пробы $sample"
    }
    if ($sample -eq 0) {
        "sample, utc, $($reading[0])" | Set-Content -LiteralPath $csv -Encoding utf8
    }
    $utc = [DateTimeOffset]::UtcNow.ToString('o')
    "$sample, $utc, $($reading[1])" | Add-Content -LiteralPath $csv -Encoding utf8
}
