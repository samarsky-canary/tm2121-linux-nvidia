#requires -Version 7.0
<#
.SYNOPSIS
Проверка MIFS GET 08 на TM2121. Только -Restore разрешает запросить SET BALANCE.
.DESCRIPTION
Запускать в PowerShell 7 от администратора на штатном адаптере.
Не применять -Restore между W0 и W4. После попытки перезагрузить Windows
и запустить без параметров до Fn+K. Подробности в BALANCED_RECOVERY.md.
#>
[CmdletBinding()]
param([switch]$Restore)

function Get-Tm2121Device {
    $pc = Get-CimInstance Win32_ComputerSystem
    if ($pc.Manufacturer -ne 'TIMI' -or $pc.Model -ne 'Xiaomi Book Pro 16 2022' -or
        $pc.SystemSKUNumber -ne 'TM2121-40435' -or
        (Get-CimInstance Win32_BaseBoard).Product -ne 'TM2121' -or
        (Get-CimInstance Win32_BIOS).SMBIOSBIOSVersion -ne 'XMAAD6B0P1717') {
        throw 'Модель, SKU, плата или BIOS отличаются от проверенной конфигурации.'
    }
    $class = Get-CimClass -Namespace root/wmi -ClassName MICommonInterface
    $method = $class.CimClassMethods['MiInterface']
    $instances = @(Get-CimInstance -Namespace root/wmi -ClassName MICommonInterface)
    if ($instances.Count -ne 1 -or !$instances[0].Active -or
        $instances[0].InstanceName -ne 'ACPI\PNP0C14\MIFS_0' -or
        [guid]$class.CimClassQualifiers['guid'].Value -ne [guid]'B60BFB48-3E5B-49E4-A0E9-8CFFE1B3434B' -or
        $method.Qualifiers['WmiMethodId'].Value -ne 1 -or $method.ReturnType -ne 'Boolean') {
        throw 'Не совпадает экземпляр MIFS или метод MiInterface.'
    }
    $a = $method.Parameters['InData']
    $o = $method.Parameters['OutData']
    $rc = $method.Parameters['ReturnCode']
    if ($a.CimType -ne 'UInt8Array' -or !$a.Qualifiers['In'].Value -or $a.Qualifiers['MAX'].Value -ne 32 -or
        $o.CimType -ne 'UInt8Array' -or !$o.Qualifiers['Out'].Value -or $o.Qualifiers['MAX'].Value -ne 30 -or
        $rc.CimType -ne 'UInt16' -or !$rc.Qualifiers['Out'].Value) {
        throw 'Не совпадает формат MiInterface.'
    }
    $instances[0]
}

function Assert-Tm2121Power {
    if ([Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus.ToString() -ne 'Online') {
        throw 'Внешнее питание не подтверждено. Подключите штатный адаптер.'
    }
}

function Invoke-Tm2121Recovery([string]$Directory, [long]$Boot, [bool]$AllowRestore) {
    $ErrorActionPreference = 'Stop'
    $pending = Join-Path $Directory 'pending.json'
    $log = Join-Path $Directory ("{0}-{1}.jsonl" -f $Boot,[guid]::NewGuid())
    Write-Host "Журнал $log"
    $expected = '00 08 01' + (' 00' * 27)
    $zero = '00 08' + (' 00' * 28)

    function Invoke-CheckedRequest([switch]$Balance) {
        $device = Get-Tm2121Device
        $buf = [byte[]]::new(32)
        $buf[1] = 0xFA
        $buf[3] = 8
        if ($Balance) {
            $buf[1] = 0xFB
            $buf[4] = 1
        }
        $entry = [ordered]@{
            Time = [DateTimeOffset]::Now.ToString('o')
            Boot = $Boot
            Operation = if ($Balance) { 'SET BALANCE' } else { 'GET 08' }
            InData = [BitConverter]::ToString($buf).Replace('-', ' ')
        }
        Assert-Tm2121Power
        if ($Balance) {
            # CreateNew исключает повторный SET при одновременном запуске или сбое.
            $stream = [IO.File]::Open($pending, 'CreateNew', 'Write', 'None')
            try {
                $stream.Write([Text.Encoding]::UTF8.GetBytes(($entry | ConvertTo-Json -Compress)))
                $stream.Flush($true)
            } finally { $stream.Dispose() }
        }
        try {
            $res = Invoke-CimMethod -InputObject $device -MethodName MiInterface -Arguments @{InData=$buf} -ErrorAction Stop
            $entry.OutData = [BitConverter]::ToString([byte[]]$res.OutData).Replace('-', ' ')
            $entry.ReturnValue = $res.ReturnValue
            $entry.ReturnCode = '0x{0:X4}' -f $res.ReturnCode
        } catch {
            $entry.Error = $_.Exception.Message
            throw
        } finally {
            $entry | ConvertTo-Json -Compress | Add-Content -LiteralPath $log
        }
        Write-Host "$($entry.Operation)  $($entry.OutData)  ReturnCode $($entry.ReturnCode)"
        if ($res.ReturnValue -isnot [bool] -or !$res.ReturnValue -or $res.ReturnCode -ne 0x8000 -or
            $res.OutData.Length -ne 30 -or $entry.OutData -notin $zero,$expected) {
            throw 'Неожиданный ответ MIFS. Остановитесь, не повторяйте SET.'
        }
        $entry.OutData
    }

    $value = Invoke-CheckedRequest
    if (Test-Path -LiteralPath $pending) {
        $prior = Get-Content -Raw -LiteralPath $pending | ConvertFrom-Json
        if (!$prior.Boot -or $prior.Boot -ge $Boot -or !$prior.Time) {
            Write-Warning 'Есть незавершённая попытка. После перезагрузки Windows проверьте GET без -Restore.'
            return
        }
        if ($value -ne $expected) { throw 'После попытки значение 01 не подтверждено. Повторный SET заблокирован.' }
        [IO.File]::Move($pending, (Join-Path $Directory "verified-$($prior.Boot).json"))
        Write-Host 'После новой загрузки подтверждено 00 08 01.'
        return
    }
    if ($value -eq $expected) { Write-Host 'Уже 00 08 01. SET не требуется.'; return }
    if (!$AllowRestore) { Write-Host 'Только проверка. Записи не было.'; return }
    Write-Warning 'Одна попытка Xiaomi SET BALANCE. Не применять во время W0–W4. Сохраните работу.'
    if ((Read-Host 'Если подключён штатный адаптер и эксперимент завершён, введите BALANCE') -cne 'BALANCE') {
        Write-Host 'Отменено.'
        return
    }
    if ((Invoke-CheckedRequest) -ne $zero) { throw 'GET изменился. SET отменён.' }
    try {
        $reply = Invoke-CheckedRequest -Balance
        if ($reply -ne $expected) { throw 'Ответ SET отличается от проверенного.' }
        Write-Warning 'Ответ может быть эхом. Сохранение пока не подтверждено.'
    } finally {
        Write-Host 'Не повторяйте SET. Перезагрузите Windows и до Fn+K запустите скрипт без параметров.'
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Stop'
    if (!$IsWindows -or ![Security.Principal.WindowsPrincipal]::new(
        [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Откройте PowerShell 7 от имени администратора Windows.'
    }
    Add-Type -AssemblyName System.Windows.Forms
    $boot = Get-WinEvent -FilterHashtable @{
        LogName='System'
        ProviderName='Microsoft-Windows-Kernel-General'
        Id=12
    } -MaxEvents 1
    $dir = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'TM2121-MIFS'
    [IO.Directory]::CreateDirectory($dir) | Out-Null
    Invoke-Tm2121Recovery -Directory $dir -Boot $boot.RecordId -AllowRestore $Restore.IsPresent
}
