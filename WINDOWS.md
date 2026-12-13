# Как определить интерфейс Xiaomi OSD на TM2121 под Windows

Цель — связать режим, выбранный штатным Xiaomi OSD, с исходным событием Fn+K и с методом, который действительно вызывает приложение на BIOS `XMAAD6B0P1717`. Измерения выполняются со штатным адаптером. Выбор режимов выполняйте в OEM-интерфейсе или клавишей Fn+K. У `HQWmiCommonInterface` есть методы управления настройками BIOS, поэтому для него здесь предусмотрены только чтение метаданных и наблюдение за вызовами самого OEM-приложения.

## Контроль Windows до W0

Эта серия проводится отдельно **до** [пяти обязательных точек Fedora](CLEAN_INSTALL_TEST.md#1-пять-обязательных-измерений-mifs-в-windows). Цель — проверить, сохраняется ли третий байт `OutData[2]` ответа MIFS GET `0x08` при работе только в Windows, и сопоставить его со стартовым режимом и последующими переключениями. Обозначения `00` и `01` ниже относятся к этому байту. У события Fn+K есть отдельный байт `EventDetail[2]`. Например, `01` в событии означает Balanced. Значение `01` в GET само по себе этого не доказывает.

### Что уже измерено

| Условия | Наблюдение | Граница вывода |
|---|---|---|
| [История службы Xiaomi](BOOT_PROFILE.md), по 11 декабря 2026 г. 14:51:50 | 238 последовательных ответов с началом `00 08 01` | Это число ответов, количество независимых загрузок по нему неизвестно |
| [Windows, 11 декабря](#get-0x08-во-всех-трёх-режимах), штатный адаптер | Turbo, Silent и Balanced дали по два одинаковых GET с началом `00 08 00`, длиной 30 байт и ReturnCode `0x8000`. Повторно сверено с исходным журналом | При этом значении GET не различал текущие режимы. Аналогичной серии для `01` пока нет |
| [Windows → Windows](BOOT_PROFILE.md) | По наблюдениям владельца, после выбора Balanced перед перезагрузкой снова наблюдался старт в Turbo | Для каждой загрузки нет отдельной пары синхронных измерений GET и режима |
| [12 декабря после одной согласованной попытки восстановления](BALANCED_RECOVERY.md#проверка-после-загрузки-windows) | В 22:21:27 служба зарегистрировала `00 08 01`. Первое Fn+K показало Turbo, что при штатном цикле указывает на старт в Balanced | Одна загрузка. Исходный режим выведен по переходу. Причинная связь с байтом не установлена |

### Порядок новой серии

Пока выполнена только сверка старых записей. Новую серию проводить на штатном адаптере, без Live USB и загрузок Fedora между измерениями. Перезагрузки и нажатия Fn+K согласовать с владельцем. Не менять настройку питания Windows, драйверы и службы Xiaomi. Сохранить версии Windows, OSD и драйверов, порядок загрузок, способ перезапуска, питание и время с часовым поясом. Использовать отдельный каталог для каждой загрузки. Подготовить переменные и проверку контракта из раздела 1, функции из раздела 2. Для чтений применять те же проверки длины и статуса, что на W0.

1. **Исходный снимок.** До Fn+K выполнить `Read-Tm2121MifsProfile 'win-initial'`. Сохранить также первый доступный после загрузки ответ службы Xiaomi с его временем. Если исходный режим нигде не отображён, записать «неизвестен». Не нажимать Fn+K для получения этой строки.
2. **Контроль без нажатий.** Перезагрузиться напрямую в Windows, повторно подготовить функции и снять `Read-Tm2121MifsProfile 'win-restart-no-fnk'` до переключений. Сравнить весь ответ с исходным. Если байт меняется уже без Fedora, отметить это до любых дальнейших действий.
3. **Контроль Fn+K.** В этой же загрузке подписаться на событие по разделу 2. Для каждого одиночного нажатия сохранить событие, видимую надпись OSD и два GET по образцу ниже. Пройти по одному разу доступные режимы, не форсировать отсутствующий режим. Обозначение первого режима после нажатия относится к состоянию после переключения. Если исходное состояние выводится по циклу, указать это явно. Завершить подписку через `Unregister-Event -SourceIdentifier $source`.
4. **Контроль после переключений.** Записать последний подтверждённый режим и GET перед перезагрузкой. Снова загрузить Windows напрямую и снять `Read-Tm2121MifsProfile 'win-restart-after-fnk'` до первого нажатия. Сравнить с предыдущей парой. Перезагрузку и полное выключение учитывать как разные условия.
5. Если наблюдался `00`, сохранить его серию до обсуждения однократного восстановления. При отдельно согласованном восстановлении и подтверждённом `01` повторить ту же серию для `01`. Если уже есть `01`, проверять его без SET. Специально создавать `00` или пробовать другие значения нельзя. При ошибке чтения, неожиданном ответе или неоднозначном результате остановиться. Разрешение на восстановление и лимит одной попытки общие с подготовкой W0.
6. Завершить серию отдельно от W0. После новой прямой загрузки Windows выполнить свежий GET для W0 по [основному плану](CLEAN_INSTALL_TEST.md). С этого момента до W4 никаких ручных переключений и восстановлений.

Один замер в шаге 3. Запустить блок и нажать Fn+K один раз в течение 30 секунд. Надпись ввести после обоих чтений. При отсутствии OSD записать «не наблюдалось». При ошибке сохранить частичные данные, завершить подписку и остановиться.

```powershell
$eventRow = Wait-Tm2121FnK
$label = 'win-fnk-' + (Get-Date -Format 'HHmmssfff')
$eventRow | Add-Member -NotePropertyName Label -NotePropertyValue $label
$eventRow | ConvertTo-Json -Compress | Add-Content (Join-Path $run 'events.jsonl')
Read-Tm2121MifsProfile "$label-first"
Start-Sleep -Seconds 2
Read-Tm2121MifsProfile "$label-later"
$osdText = Read-Host 'Надпись Xiaomi OSD'
[pscustomobject]@{Label=$label; OSD=$osdText} | ConvertTo-Json -Compress |
    Add-Content (Join-Path $run 'osd.jsonl')
```

### Журнал нового прогона Windows

На каждую загрузку и каждое нажатие добавить отдельную строку. Сопоставлять по метке, сохранять полные ответы локально. В графе GET указывать первые три байта, длину и ReturnCode каждого чтения. Отдельно отметить отличия в других байтах.

| Загрузка, время, питание | Действие и метка | GET | Событие и OSD | Стартовый режим и основание | Результат |
|---|---|---|---|---|---|
| — | До переключений | — | — | — | Не выполнено |
| — | Перезагрузка без Fn+K | — | — | — | Не выполнено |
| — | Fn+K, по строке на режим | — | — | — | Не выполнено |
| — | Перезагрузка после Fn+K | — | — | — | Не выполнено |

### Влияние на производительность

**Не измерено.** Различия между стартом в Turbo и стартом в Balanced могут объясняться самими режимами. Старые замеры Fedora по режимам не позволяют отделить влияние `OutData[2]`. Для такого вывода нужны сопоставимые результаты Windows при одинаковом подтверждённом режиме, питании, температуре, версиях ПО и одинаковой задаче для обоих значений байта. Отдельно сравнивать поведение сразу после загрузки и после ручного выбора режима. При отсутствии таких пар оставлять результат «неизвестно». Новых нагрузочных тестов в этой серии нет.

## 1. Зафиксировать модель, BIOS и WMI-контракты

Откройте Windows PowerShell и создайте отдельный каталог для этой сессии. В журнал не включайте серийный номер, ключи Windows, содержимое MSDM и произвольные дампы системных таблиц.

```powershell
$run = Join-Path $env:USERPROFILE ('tm2121-' + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $run | Out-Null
$ns = 'root/wmi'
Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer, Model |
    Out-File (Join-Path $run 'machine.txt')
Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer, Product, Version |
    Out-File (Join-Path $run 'machine.txt') -Append
Get-CimInstance Win32_BIOS | Select-Object SMBIOSBIOSVersion, ReleaseDate |
    Out-File (Join-Path $run 'machine.txt') -Append

foreach ($name in 'HQWmiCommonInterface', 'MICommonInterface', 'HID_EVENT20') {
    try {
        $class = Get-CimClass -Namespace $ns -ClassName $name -ErrorAction Stop
        [pscustomobject]@{
            Class = $class.CimClassName
            Guid = ($class.CimClassQualifiers | Where-Object Name -eq 'guid').Value
            Methods = @($class.CimClassMethods | ForEach-Object {
                [pscustomobject]@{
                    Name = $_.Name
                    Id = ($_.Qualifiers | Where-Object Name -eq 'WmiMethodId').Value
                    Parameters = @($_.Parameters | Select-Object Name, CimType)
                }
            })
        } | ConvertTo-Json -Depth 6 -Compress | Out-File (Join-Path $run 'classes.jsonl') -Append
    } catch {
        "${name}: $($_.Exception.Message)" | Out-File (Join-Path $run 'classes-errors.txt') -Append
    }
}
```

Сверьте GUID, названия методов и типы с [HQWI MOF](acpi/dsl/ssdt12-wq00.mof) и [MIFS MOF](acpi/dsl/ssdt8-wqab.mof). Зафиксируйте версию Xiaomi PC Manager или компонента, который показывает OSD. [Microsoft Get-CimClass](https://learn.microsoft.com/en-us/powershell/module/cimcmdlets/get-cimclass).

## 2. Снять события Fn+K и ответы известного GET

В той же сессии подпишитесь на `HID_EVENT20`. Следующая процедура принимает события с `EventDetail`, у которых байты `0–1` равны `01 16`. Размер `EventDetail` в Windows берётся из фактической подписки. Локальный MOF объявляет восемь байт, а AML возвращает 32 байта в ACPI `_WED`. Windows может показывать только поле, объявленное в классе.

```powershell
$source = 'TM2121-FnK'
Register-CimIndicationEvent -Namespace $ns -ClassName HID_EVENT20 -SourceIdentifier $source |
    Out-Null
function Wait-Tm2121FnK {
    $until = (Get-Date).AddSeconds(30)
    while ((Get-Date) -lt $until) {
        $e = Wait-Event -SourceIdentifier $source -Timeout 1
        if ($null -eq $e) { continue }
        try {
            $bytes = [byte[]]$e.SourceEventArgs.NewEvent.EventDetail
            if ($bytes.Count -ge 3 -and $bytes[0] -eq 1 -and $bytes[1] -eq 0x16) {
                return [pscustomobject]@{
                    Time = $e.TimeGenerated.ToString('o')
                    EventId = '0x16'
                    ProfileByte = ('0x{0:X2}' -f $bytes[2])
                    EventDetail = (($bytes | ForEach-Object { '{0:X2}' -f $_ }) -join ' ')
                }
            }
        } finally {
            Remove-Event -EventIdentifier $e.EventIdentifier
        }
    }
    throw 'За 30 с не получено HID_EVENT20 с ID 0x16'
}
```

Для каждого из трёх нажатий по очереди запустите `Wait-Tm2121FnK | ConvertTo-Json -Compress | Add-Content (Join-Path $run 'events.jsonl')`, нажмите Fn+K один раз и зафиксируйте текст OSD и время. В отдельной серии выбирайте Silent, Balanced и Performance в OEM-интерфейсе. Если выбор через GUI не даёт `HID_EVENT20`, сохраните отсутствие события как наблюдение. После серии выполните `Unregister-Event -SourceIdentifier $source`. [Microsoft Register-CimIndicationEvent](https://learn.microsoft.com/en-us/powershell/module/cimcmdlets/register-cimindicationevent).

Для сравнения с Fedora используйте только уже идентифицированный MIFS GET `0x08`, если метаданные подтверждают вход `InData` типа `UInt8Array`, а перечисление экземпляров находит единственный активный экземпляр. Повторяйте его после каждого выбора OEM-режима. Ошибку или отсутствие экземпляра зафиксируйте как результат проверки. Если перечисление возвращает отказ в доступе, повышение прав согласуйте отдельно.

```powershell
function Read-Tm2121MifsProfile($label) {
    $class = Get-CimClass -Namespace $ns -ClassName MICommonInterface -ErrorAction Stop
    $method = $class.CimClassMethods['MiInterface']
    if ($null -eq $method -or $method.Parameters['InData'].CimType -ne 'UInt8Array' -or
        ($method.Qualifiers | Where-Object Name -eq 'WmiMethodId').Value -ne 1 -or
        (($class.CimClassQualifiers | Where-Object Name -eq 'guid').Value -replace '[{}]', '') -ne
            'B60BFB48-3E5B-49E4-A0E9-8CFFE1B3434B') {
        throw 'Метаданные MICommonInterface отличаются'
    }
    $instances = @(Get-CimInstance -Namespace $ns -ClassName MICommonInterface -ErrorAction Stop |
        Where-Object Active)
    if ($instances.Count -ne 1) { throw 'Не найден единственный активный экземпляр MIFS' }
    $inputBuffer = New-Object byte[] 32
    $inputBuffer[1] = 0xFA
    $inputBuffer[3] = 0x08
    $response = Invoke-CimMethod -InputObject $instances[0] -MethodName MiInterface `
        -Arguments @{InData = $inputBuffer} -ErrorAction Stop
    [pscustomobject]@{
        Time = (Get-Date).ToString('o')
        Label = $label
        InData = (($inputBuffer | ForEach-Object { '{0:X2}' -f $_ }) -join ' ')
        OutLength = @($response.OutData).Count
        OutData = (($response.OutData | ForEach-Object { '{0:X2}' -f $_ }) -join ' ')
        ReturnCode = if ($null -ne $response.ReturnCode) { '0x{0:X4}' -f $response.ReturnCode }
    } | ConvertTo-Json -Compress | Add-Content (Join-Path $run 'mifs-get-08.jsonl')
}
```

Передавайте метку, например `Read-Tm2121MifsProfile 'AC-Silent-after-OSD'`. Сохраняйте `OutData` и `ReturnCode` как отдельные поля, а при сравнении с Linux учитывайте little-endian. [Microsoft Invoke-CimMethod](https://learn.microsoft.com/en-us/powershell/module/cimcmdlets/invoke-cimmethod).

## 3. Найти фактический вызов OEM-приложения

1. Запишите интервал до и после каждого выбора режима с точностью до секунды. В журнале `Microsoft-Windows-WMI-Activity/Trace` ищите операцию, класс, PID клиента и результат. Если канал был выключен, включите его на время захвата через Event Viewer (`View → Show Analytic and Debug Logs`), затем верните исходное состояние. Сохраните узкий временной интервал событий и подпишите действие, вызвавшее каждое из них. ETW помогает установить вызывающий процесс и операцию. Наличие полных входных и выходных аргументов в ETW зависит от события. [Microsoft WMI tracing](https://learn.microsoft.com/en-us/windows/win32/wmisdk/tracing-wmi-activity).
2. Сопоставьте PID с процессом или службой. Для живого процесса используйте `Get-Process -Id <PID> | Select-Object Id,ProcessName,Path`. Для службы используйте `Get-CimInstance Win32_Service | Where-Object ProcessId -eq <PID> | Select-Object Name,ProcessId`. Зафиксируйте путь, версию файла и `Get-FileHash -Algorithm SHA256 -LiteralPath <путь>`. Если OSD передаёт действие другому процессу, ищите вызов в компоненте, который виден как клиент WMI. Process Monitor пригоден для проверки файлов, запусков процессов и стека. [Microsoft Process Monitor](https://learn.microsoft.com/en-us/sysinternals/downloads/procmon).
3. Изучите копию только найденного OEM-компонента. Для .NET найдите строки `HQWmiCommonInterface`, `SetPerformanceMode`, `MICommonInterface`, `MiInterface`, `root\wmi` и вызовы `ManagementObject.InvokeMethod`. Проследите ветку от выбора режима до формирования `req` или `InData`. Для нативного компонента ищите перекрёстные ссылки на те же строки и `IWbemServices::ExecMethod` / `ExecMethodAsync`. Проверьте также возможность обращения через OEM-службу или драйвер. [ILSpy](https://github.com/icsharpcode/ILSpy) · [Microsoft IWbemServices::ExecMethod](https://learn.microsoft.com/en-us/windows/win32/api/wbemcli/nf-wbemcli-iwbemservices-execmethod).
4. Если статический разбор не раскрывает аргументы, снимите их на вызове уже найденного метода, пока режим выбирает OEM-приложение. В отладчике используйте найденное место вызова, запишите объект входных параметров, затем объект выхода после штатного возврата. Для HQWI нужны строка `req` и `ret`, для MIFS — все 32 входных байта, `OutData` и `ReturnCode`. Пользовательские данные и строки посторонних запросов исключите из отчёта. Если в этом окне виден только Fn+K и нет OEM WMI-вызова, зафиксируйте такой исход отдельно от выбора через GUI.

## 4. Свести результаты

Для каждого состояния укажите `время | питание | способ выбора | надпись OSD | EventDetail[2] | PID/метод OEM | вход и выход OEM | GET 0x08`. Надёжное подтверждение интерфейса — вызов с известным источником, параметрами и связью с конкретным выбором режима на TM2121. Если от OSD идут только подсказки, а физическая смена происходит в AML после Fn+K, так и запишите. Для `HQWI.WM01` строка успеха сама по себе не подтверждает, что EC принял новое значение.

## Результаты Windows · 11 декабря 2026 г.

Нативный PowerShell 7.6.11, Windows 26H2, сборка `26300.10251`. Реестр SMBIOS подтвердил TIMI Xiaomi Book Pro 16 2022, SKU `TM2121-40435`, плату `TM2121` ревизии `V54N1` и BIOS `XMAAD6B0P1717` от 13.12.2022. Отдельная проверка питания показала `Online`; тип USB-C адаптера этим не установлен.

### Контракты, зарегистрированные в `root/wmi`

| Класс | GUID | Наблюдение Windows |
| --- | --- | --- |
| `HQWmiCommonInterface` | `657B6048-310C-4A90-A211-10A17922A0AF` | `SetPerformanceMode`, ID 9; вход `req: String`, выход `ret: String`. Геттера режима среди 11 методов нет. |
| `MICommonInterface` | `B60BFB48-3E5B-49E4-A0E9-8CFFE1B3434B` | `MiInterface`, ID 1; вход `InData: UInt8Array`, MAX 32; выходы `OutData: UInt8Array`, MAX 30, и `ReturnCode: UInt16`. |
| `HID_EVENT20` | `46C93E13-EE9B-4262-8488-563BCA757FEF` | `EventDetail: UInt8Array`, MAX 8; методов нет. |

Метаданные совпадают с [HQWI MOF](acpi/dsl/ssdt12-wq00.mof) и [MIFS MOF](acpi/dsl/ssdt8-wqab.mof). В песочнице CIM не работал даже для стандартных классов Windows. Вне песочницы, с тем же непривилегированным токеном, чтение метаданных прошло, но перечисление экземпляров `MICommonInterface` вернуло `0x80041003 (WBEM_E_ACCESS_DENIED)`. Число активных экземпляров неизвестно, поэтому GET не вызывался. Подписка на `HID_EVENT20` была принята и автоматически снята через 90 с; подходящего пакета `01 16 …` в этом окне не получено. Контролируемое нажатие с подтверждённой надписью OSD не зафиксировано, поэтому это не отрицательный результат для Fn+K.

### Установленные компоненты и статические признаки

В реестре установки: Xiaomi PC Manager `5.4.0.620` и MiService `4.1.1.121`. На момент инвентаризации работали `MiService` (PID 6152) и `MiDeviceService` (PID 6112); в пользовательской сессии виден `OSDUtility.exe` (PID 13240). Windows не вернула полный путь процесса OSD, поэтому хеш ниже относится к **установленному файлу**, а не к подтверждённому образу процесса.

| Установленный файл | Версия | SHA-256 |
| --- | --- | --- |
| `OSDUtility.exe` | 5.4.0.620 | `e68c150897d980ca00bcab3a347ae25ca2d4358b7ca711c481f58f33eaf2e25a` |
| `OSDLauncher.exe` | 1.0.0.1 | `58ffcf0cc7b90118e3b97ab5b101795fcd393a20a0ae50bd314a097aa8decee7` |
| `MiScenarioRecognition.exe` | 1.0.0.1 | `09b07b8fa06256b47acf201a227f2a55d8618eaf6830c277fcbd33a70547763c` |

Первые два файла находятся в каталоге `C:\Program Files\MI\XiaomiPCManager\5.4.0.620`, третий — в `C:\Program Files (x86)\Timi Personal Computing\MiService\4.1.1.121\MiDeviceService`. Файлы читались как данные, без запуска, загрузки библиотек или копирования в репозиторий:

- Нативный `OSDUtility.exe` содержит `HID_EVENT20` (файловое смещение `0xBB878`), `EventDetail` (`0xBBA60`), имена `GeneralSink::Indicate`, `ProcessEventData`, обработчики `WmiEvent20Payload` и имена ресурсов Silent/Balanced/Turbo. Это свидетельство наличия обработчика событий для индикации, а не доказательство OEM-вызова SET. `OSDLauncher.exe` содержит сообщение о запуске `OSDUtility.exe`.
- Нативный `MiScenarioRecognition.exe` содержит `MICommonInterface`, путь экземпляра `ACPI\PNP0C14\MIFS_0` (`0x9AFA0`), `MiInterface` (`0x9B010`), `InData` и `OutData` рядом с диагностическими строками `SPPTOperatorManager::GetSPPT` / `SetSPPT`. Эти строки указывают на связь с MIFS в коде сценарного управления мощностью, но не доказывают использование функций `0x08`, `0x13` или смену режима по Fn+K. Процесс `MiScenarioRecognition` в момент проверки не наблюдался.
- В исследованных файлах Xiaomi не обнаружены буквальные строки `HQWmiCommonInterface` или `SetPerformanceMode`. Поиск строк не исключает вызова через другой компонент, COM, GUID в бинарной форме или динамически сформированное имя.

В журнале `WMI-Activity/Operational` есть ID 5860 с запросом `SELECT * FROM HID_EVENT20`: это регистрации временных подписок, не аппаратные пакеты и не доказательство вызова SET.

### Контролируемая серия Fn+K

После согласованного повышения прав снята отдельная временная ETW-сессия провайдера `Microsoft-Windows-WMI-Activity` и параллельная CIM-подписка `HID_EVENT20`. Системный канал `WMI-Activity/Trace` остался выключенным. Окно записи: 22:10:33.595–22:12:19.711 (UTC+04:00); после записи ETW-сессия штатно остановлена. Путь запущенного процесса `OSDUtility` (PID 13240) теперь подтверждён: это файл версии 5.4.0.620 из таблицы выше.

| Нажатие | Время (UTC+04:00) | `EventDetail` (8 байт) | Надпись OSD |
| --- | --- | --- | --- |
| 1 | 22:11:43.985 | `01 16 02 00 00 00 00 00` | Не записана |
| 2 | 22:11:50.095 | `01 16 01 00 00 00 00 00` | Не записана |
| 3 | 22:11:56.894 | `01 16 03 00 00 00 00 00` | «Турбо», подтверждено пользователем |

Первые три байта совпали с [серией Fedora](logs/tm2121-cpu-20261211T141542Z-ybNzJw/summary.md), включая порядок `02 → 01 → 03`. Это подтверждает в Windows байт события `0x03` для «Турбо». Соответствия `0x02` и `0x01` опираются на прежние результаты, а не на отдельно записанные надписи этой серии.

В ETW получено 114 записей провайдера WMI. Положительный контроль — запрос метаданных `GetObject` для `MICommonInterface` от коллектора (PID 22252, завершение `0x0`); это не вызов `MiInterface`. Событий WMI-вызова метода (ID 22), а также операций `ExecMethod` / `ExecMethodAsync` в окне не обнаружено. Ни `OSDUtility`, ни наблюдавшиеся службы MiService не были зафиксированы как клиенты вызова метода. Вместе с локальным AML это поддерживает объяснение, что при **Fn+K** режим переключает прошивка, а OSD принимает уведомление. Отсутствие вызова в этой трассе не исключает иной путь при выборе через GUI или обращение вне WMI.

Эта серия была пассивной и не вызывала методов прошивки. Следующая серия GET проведена отдельно, без ETW.

### GET `0x08` во всех трёх режимах

С правами администратора Windows перечислила ровно один экземпляр `MICommonInterface`: `ACPI\PNP0C14\MIFS_0`, `Active=True`. Перед вызовом проверены GUID, Method ID 1, направления и длины параметров. На штатной зарядке (`PowerLineStatus=Online`) после каждого события выполнены только два GET `0x08`: сразу и спустя примерно две секунды.

| Время события (UTC+04:00) | `EventDetail` | Надпись оригинального OSD по наблюдению пользователя | Задержка до GET, мс |
| --- | --- | --- | --- |
| 22:25:29.933 | `01 16 03 00 00 00 00 00` | Turbo | 20 / 2091 |
| 22:25:35.264 | `01 16 02 00 00 00 00 00` | Silent | 3 / 2027 |
| 22:25:39.621 | `01 16 01 00 00 00 00 00` | Balanced | 3 / 2020 |

Все шесть запросов и ответов побайтно совпали между собой. Полные данные (задержка — от получения события до начала вызова):

```text
InData[32]  00 FA 00 08 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
OutData[30] 00 08 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
ReturnCode  0x8000 (32768; little-endian 00 80)
```

После добавления `00 80` к `OutData` все шесть ответов Windows совпали со всеми 12 [ответами Fedora](logs/tm2121-20261211T134451.648793Z-35cvofq6/responses.md). [Журнал Windows](logs/tm2121-windows-mifs-series-20261211T222503/run.jsonl) содержит полные параметры, события и времена. Вывод ограничен проверенным запросом и BIOS: GET `0x08` не различает эти три аппаратных режима. Ответ не подтверждает, что нулевой байт означает Balanced. SET, `HQWmiCommonInterface.SetPerformanceMode` и GET `0x13` в этой серии не вызывались.

### Переключатель в Xiaomi PC Manager

В установленном Xiaomi PC Manager `5.4.0.620` пользователь не нашёл пункта выбора OEM-профиля. При отдельном запуске приложения процесс был виден, но автоматизация не получила видимого окна для обхода элементов. В просмотренных метаданных `XiaomiPcManager.dll`, `PcControlCenter.dll` и обёртки `SvrCModuleClrWrapper.dll` не найдено явно названного обработчика смены этих трёх аппаратных режимов. Ресурсы OSD содержат надписи `Silent Mode`, `Balanced Mode` и китайскую `全速模式` для варианта Turbo; наличие картинок не означает наличие меню выбора. Доступный переключатель не подтверждён, поэтому ETW-серию с кликом не проводили. Это наблюдение для данной установки и модели, а не утверждение обо всех версиях и конфигурациях Xiaomi PC Manager.

### Офлайн-разбор SPPT и чтение STNM

`MiScenarioRecognition.exe` (SHA-256 выше) разобран как PE x86-64 локальным декодером [Iced](https://www.nuget.org/packages/Iced/1.21.0), без запуска файла. Сопоставление RIP-относительных ссылок со строками методов и границами функций в `.pdata` дало следующие адреса (RVA, не адреса процесса):

| Код | Наблюдение |
| --- | --- |
| `GetSPPT` (`0x6D9C0`) | Есть ссылки на `MiInterface`, экземпляр MIFS, `InData` и `OutData`. Заголовок в `0x6DD15` задаёт команду семейства GET с функцией `0x0C`, не проверенный GET профиля `0x08`. Код объединяет два соседних байта в число и в `0x6E08C` умножает его на 100; диагностика подписывает величину `mW`. |
| `SetSPPT` (`0x6E8C0`) | Использует тот же метод MIFS, но формирует другой тип запроса (`0xFB`, не тип GET `0xFA`), функцию `0x08` и отличающееся поле `0x0B` в смещении 4. В `0x6ED46–0x6ED5C` входное число делится на 100 и упаковывается в два байта. Совпадение номера `0x08` само по себе не означает команду смены режима. |

Таким образом, обе функции обмениваются **числовой мощностью**, а не значениями STNM `1/2/3`. Это отдельный механизм в OEM-компоненте; может ли профиль влиять на выбор его числовой уставки и поддерживает ли конкретную команду прошивка TM2121, динамически не проверялось. Команды SPPT не отправлялись, и диапазоны или уставки из этого кода не переносятся в Linux.

Штатный внутренний геттер есть: [DSDT `FUNR`](acpi/dsl/dsdt.dsl#L28266) в ветке `0x16` возвращает `STNM`, а [обработчик Fn+K](acpi/dsl/ssdt8.dsl#L469) читает его перед переключением. В проверенных MOF нет метода, который просто отдаёт это значение клиенту. `HQWI.WM01` читает его внутри ветки записи, но не возвращает как значение режима; GET `0x08` не меняется. [Ветка NVIDIA](acpi/dsl/ssdt16.dsl#L433) различает `STNM=3` и остальные режимы для вычисления целевого параметра GPU, но не экспортирует все три значения `STNM`. Не проверяли самостоятельный вызов AML, неизвестные WMI-команды или чтение EC. Подтверждён только **пассивный канал наблюдения смены**: `HID_EVENT20` в Windows и `MSC_SCAN` в Fedora, а не достоверное чтение текущего режима в любой момент.

### Наблюдения владельца по RTX 2050

| Режим | Потребление под Windows по наблюдениям владельца |
| --- | --- |
| Silent | 18–25 Вт |
| Balanced | Стабильно около 35 Вт |
| Turbo | До 42 Вт |

Условия нагрузки и статистика отсчётов для этих наблюдений не зафиксированы. Значения служат ориентирами для сравнения с Fedora. Лабораторные лимиты TGP по ним не установлены. Исследование Windows завершено без повторной серии бенчмарков.

[Сборщик Windows](scripts/windows-rtx2050.ps1) проверен короткой пробой без нагрузки на RTX 2050 (PCI `00000000:01:00.0`, драйвер `617.42`). [Пробный CSV](logs/tm2121-windows-rtx2050-20261211T182257.1373148Z-mode-03/gpu.csv) содержит мощность, частоты, температуру и причины ограничения. Нагрузочный отчёт Fedora ведётся в [FEDORA.md](FEDORA.md).
