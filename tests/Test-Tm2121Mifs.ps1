#requires -Version 7.0
# Mock every hardware call. Run in a separate pwsh process.
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/../scripts/Restore-Tm2121Mifs.ps1"
function Get-Tm2121Device { 'fake' }
function Assert-Tm2121Power { if ($case -eq 'battery') { throw 'Offline' } }
function Read-Host { if ($case -eq 'cancel') { 'no' } else { 'BALANCE' } }
function Invoke-CimMethod {
    param($InputObject,$MethodName,$Arguments,$ErrorAction)
    if ($InputObject -ne 'fake' -or $MethodName -ne 'MiInterface') { throw 'Bad device' }
    $hex = [BitConverter]::ToString($Arguments.InData)
    $out = [byte[]]::new(30)
    $out[1] = 8
    if ($hex -eq ('00-FA-00-08'+('-00'*28))) {
        $script:gets++
        if ($case -eq 'already' -or ($case -eq 'changed' -and $gets -gt 1)) { $out[2] = 1 }
        if ($case -eq 'bad') { $out[29] = 9 }
    } elseif ($hex -eq ('00-FB-00-08-01'+('-00'*27))) {
        $script:sets++
        if (!(Test-Path "$dir/pending.json")) { throw 'Missing lock' }
        if ($case -eq 'timeout') { throw 'Timeout' }
        $out[2] = 1
    } else { throw 'Unexpected bytes' }
    @{OutData=$out; ReturnCode=if($case -eq 'status'){0}else{32768}; ReturnValue=$true}
}
$root = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
foreach ($case in 'read','already','battery','cancel','bad','changed','status','timeout','restore') {
    $dir = Join-Path $root $case
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
    $script:gets = $script:sets = 0
    $failed = $false
    try { Invoke-Tm2121Recovery $dir 101 ($case -ne 'read') } catch { $failed = $true }
    if ($failed -ne ($case -in 'battery','bad','changed','status','timeout')) { throw "Wrong outcome $case" }
    if ($case -in 'timeout','restore') {
        if ($gets -ne 2 -or !(Test-Path "$dir/pending.json")) { throw "Guard $case" }
        Invoke-Tm2121Recovery $dir 101 $true
        try { Invoke-Tm2121Recovery $dir 102 $true; throw 'Unexpected retry' }
        catch { if ($_.Exception.Message -notlike '*заблокирован*') { throw } }
        if ($sets -ne 1) { throw "Repeated SET $case" }
    } elseif ($sets -ne 0) { throw "Unexpected SET $case" }
    "OK $case"
}
$case='already'
Invoke-Tm2121Recovery $dir 102 $false
if (!(Test-Path "$dir/verified-101.json") -or $sets -ne 1) { throw 'Verification failed' }
'OK verified'
