#requires -Version 7.0
# Only read local logs. Do not query devices or export unrelated log fields.
[CmdletBinding()]
param([datetimeoffset]$After)

$ErrorActionPreference = 'Stop'
$log = Join-Path $env:ProgramData 'MI\MiDeviceService\log\MiDeviceService_log.txt'
$boot = Get-WinEvent -FilterHashtable @{
    LogName = 'System'
    ProviderName = 'Microsoft-Windows-Kernel-General'
    Id = 12
} -MaxEvents 1
$start = [datetimeoffset]$boot.TimeCreated
if ($PSBoundParameters.ContainsKey('After') -and $start -le $After) {
    throw 'После указанной отметки новой загрузки Windows нет.'
}

$until = [datetimeoffset]::Now
$pattern = '^(?<time>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3})\s+\S+\s+\d+\s+operator_manager\.cpp\s+\d+:\s+(?:HandleGetResult:(?<get>[0-9a-f]{60})|HandleRegResult:0116(?<event>0[123])0{10}|Write input_buffer_\[4\]:\s*(?<write>(?:0x)?[0-9a-f]{1,8}))\s*$'
$rows = @(
    foreach ($line in (Select-String -LiteralPath $log -Pattern $pattern)) {
        if ($line.Line -notmatch $pattern) { continue }
        $time = [datetimeoffset]::ParseExact($Matches.time, 'yyyy-MM-dd HH:mm:ss,fff',
            [cultureinfo]::InvariantCulture, [Globalization.DateTimeStyles]::AssumeLocal)
        if ($time -lt $start -or $time -gt $until) { continue }
        if ($Matches.get) {
            $kind = 'HandleGetResult'
            $data = $Matches.get.ToUpperInvariant()
        } elseif ($Matches.event) {
            $kind = 'HandleRegResult 0116'
            $data = $Matches.event
        } else {
            $kind = 'Write input_buffer_[4]'
            $data = $Matches.write
        }
        [pscustomobject]@{ Time = $time.ToString('o'); Kind = $kind; Data = $data }
    }
)
$gets = @($rows | Where-Object Kind -eq 'HandleGetResult')
$events = @($rows | Where-Object Kind -eq 'HandleRegResult 0116')
[pscustomobject]@{
    BootRecordId = $boot.RecordId
    BootLocal = $start.ToString('o')
    CheckedAt = $until.ToString('o')
    GetCount = $gets.Count
    FirstGet = $gets[0]
    FirstEvent = $events[0]
    Timeline = $rows
} | ConvertTo-Json -Depth 4
if (!$gets.Count) { Write-Warning 'Свежего полного HandleGetResult нет. Результат GET неизвестен.' }
