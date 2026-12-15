$ErrorActionPreference='Stop'
function Get-Rate($path){
    $r=Import-Csv $path
    if($r.Count -ne 75 -or $r[-1].Second -ne '75'){throw "Incomplete $path"}
    ([double]$r[-1].Total-[double]$r[14].Total)/([double]$r[-1].Elapsed-[double]$r[14].Elapsed)
}
function Get-Mean($rows,$field){
    [math]::Round(($rows | ForEach-Object {[double]$_.$field} | Measure-Object -Average).Average,2)
}
foreach($dir in Get-ChildItem "$PSScriptRoot/runs" -Directory){
    $d=$dir.FullName
    $log=Get-Content "$d/run.txt"
    if($log[-1] -notlike 'Done *'){continue}
    $start=[DateTimeOffset]::Parse(($log -like 'GPU 20*')[0].Substring(4)).LocalDateTime
    $samples=@(Import-Csv "$d/gpu.csv" -Header Time,Name,Load,Watts,Temp,MHz,Cap,SW,HW | Where-Object {
        $t=([datetime]::ParseExact($_.Time,'yyyy/MM/dd HH:mm:ss.fff',[cultureinfo]::InvariantCulture)-$start).TotalSeconds
        $t -ge 15 -and $t -lt 75
    })
    if(!$samples.Count){throw "Missing GPU data $d"}
    [pscustomobject]@{
        Run=$dir.Name
        Mode=@{'01'='Balanced';'02'='Silent';'03'='Turbo'}[$dir.Name.Substring(0,2)]
        CPU_GiBs=[math]::Round((Get-Rate "$d/CPU-rate.csv")/1024,3)
        GPU_TFLOPs=[math]::Round((Get-Rate "$d/GPU-rate.csv")/1000,3)
        Samples=$samples.Count
        Load_pct=Get-Mean $samples Load
        Watts=Get-Mean $samples Watts
        MHz=Get-Mean $samples MHz
        Temp_C=Get-Mean $samples Temp
        Cap_n=@($samples|Where-Object {$_.Cap.Trim() -eq 'Active'}).Count
        Thermal_n=@($samples|Where-Object {$_.SW.Trim() -eq 'Active' -or $_.HW.Trim() -eq 'Active'}).Count
    }
}
