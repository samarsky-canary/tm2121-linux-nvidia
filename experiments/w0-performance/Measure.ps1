param([Parameter(Mandatory)][ValidateSet('01','02','03')][string]$Mode)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -Path "$PSScriptRoot/W0Bench.cs"
function Test-PowerLine {
    if([Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus.ToString() -ne 'Online'){throw 'AC disconnected'}
}
function Read-ProfileEvent {
    $b=& "$PSScriptRoot/../boot-profile/windows/Read-BalancedBoot.ps1" | ConvertFrom-Json
    $e=$b.Timeline | Where-Object Kind -eq 'HandleRegResult 0116' | Select-Object -Last 1
    if($b.BootRecordId -ne 274778 -or $e.Data -ne $Mode){throw "Unexpected boot or profile $($e.Data)"}
    $e.Time
}
Test-PowerLine
$eventTime=Read-ProfileEvent
$d=Join-Path $PSScriptRoot ("runs/"+$Mode+'-'+(Get-Date -Format HHmmss))
New-Item -ItemType Directory $d | Out-Null
"Mode $Mode, event $eventTime, threads $([Environment]::ProcessorCount)" | Tee-Object "$d/run.txt"
foreach($part in 'CPU','GPU'){
    if((Read-ProfileEvent) -ne $eventTime){throw 'Profile changed'}
    Test-PowerLine
    $smi=$null
    try {
        if($part -eq 'CPU'){[W0Bench]::StartCpu()} else {
            [W0Bench]::StartGpu()
            $argsSmi='-i 00000000:01:00.0 --query-gpu=timestamp,name,utilization.gpu,power.draw,temperature.gpu,clocks.gr,clocks_event_reasons.sw_power_cap,clocks_event_reasons.sw_thermal_slowdown,clocks_event_reasons.hw_thermal_slowdown --format=csv,nounits,noheader -l 1'
            $smi=Start-Process -FilePath "$env:SystemRoot/System32/nvidia-smi.exe" -ArgumentList $argsSmi -RedirectStandardOutput "$d/gpu.csv" -WindowStyle Hidden -PassThru
        }
        "$part $((Get-Date).ToString('o'))" | Tee-Object "$d/run.txt" -Append
        $prev=0.0; $total=0.0; $last=0.0
        $timer=[Diagnostics.Stopwatch]::StartNew()
        foreach($n in 1..75){
            if($part -eq 'CPU'){
                $ms=$n*1000-$timer.ElapsedMilliseconds
                if($ms -gt 0){Start-Sleep -Milliseconds $ms}
                $total=[W0Bench]::Blocks()
            } else {
                while($timer.Elapsed.TotalSeconds -lt $n){[W0Bench]::Batch();$total+=4*[W0Bench]::GflopPerKernel}
                if($smi.HasExited){throw 'Telemetry stopped'}
            }
            $now=$timer.Elapsed.TotalSeconds
            Test-PowerLine
            [pscustomobject]@{Second=$n;Elapsed=$now;Total=$total;Rate=($total-$last)/($now-$prev)} | Export-Csv "$d/$part-rate.csv" -Append
            $prev=$now; $last=$total
        }
    } finally {
        if($part -eq 'CPU'){[W0Bench]::StopCpu()} else {
            if($smi -and !$smi.HasExited){$smi.Kill();$smi.WaitForExit()}
            [W0Bench]::StopGpu()
        }
    }
    if((Read-ProfileEvent) -ne $eventTime){throw 'Profile changed'}
    $r=Import-Csv "$d/$part-rate.csv"
    "$part rate " + (([double]$r[-1].Total-[double]$r[14].Total)/([double]$r[-1].Elapsed-[double]$r[14].Elapsed)) | Tee-Object "$d/run.txt" -Append
    if($part -eq 'CPU'){Start-Sleep -Seconds 20}
}
"Done $((Get-Date).ToString('o'))" | Tee-Object "$d/run.txt" -Append
