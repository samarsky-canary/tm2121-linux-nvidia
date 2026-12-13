# Гибридная графика TM2121 в Plasma Wayland

[Протокол чистой установки](CLEAN_INSTALL_TEST.md) · [Установка и откат NVIDIA](NVIDIA.md) · [Аппаратные режимы](HARDWARE_PROFILES.md)

Цель — Intel Iris Xe обслуживает встроенный экран и рабочий стол. RTX 2050 включается по запросу приложения и после завершения работы возвращается в энергосберегающее состояние. Выполнять проверки из терминала активного локального сеанса Plasma от обычного пользователя. Диагностические команды могут временно будить GPU. Не задавать переменные offload глобально. Не запускать непрерывное наблюдение nvidia-smi, nvtop или виджеты опроса GPU во время измерения простоя.

## 1. Исходный сеанс

Проверить наличие инструментов командой `rpm -q switcheroo-control glx-utils vulkan-tools qt6-qttools psmisc pciutils`. При необходимости после согласования установить только отсутствующие пакеты из Fedora, например `sudo dnf install glx-utils vulkan-tools`. Для switcheroo-control проверить исходное состояние до обращения к D-Bus. Если служба отсутствует, согласовать `sudo dnf install switcheroo-control`. Если после установки отключена и недоступна, отдельно согласовать `sudo systemctl enable --now switcheroo-control.service` и записать изменение. На проверенной машине служба уже включена.

```bash
export LC_ALL=C
set -o pipefail
echo "$XDG_SESSION_TYPE"
systemctl is-enabled switcheroo-control
systemctl is-active switcheroo-control
switcherooctl list
qdbus-qt6 org.kde.KWin /KWin supportInformation | grep -Ei 'Operation Mode|Compositing Type|OpenGL (vendor|renderer)'
ls -l /dev/dri/by-path/
for d in /sys/class/drm/card?-eDP-*; do readlink -f "$d"; cat "$d/status"; done
env | grep -E '^(__NV_PRIME_RENDER_OFFLOAD|__GLX_VENDOR_LIBRARY_NAME|__VK_LAYER_NV_optimus|VK_LOADER_DRIVERS_SELECT|VK_ICD_FILENAMES|VK_DRIVER_FILES|DRI_PRIME|KWIN_DRM_DEVICES)='
tm2121-indicator --status
```

Пустой вывод последнего grep ожидаем при отсутствии переопределений. Проверять независимо Wayland, рендерер KWin, принадлежность eDP и Default в switcherooctl. Порядок cardN, renderDN и индексы switcherooctl могут отличаться. Перед продолжением заменить следующие значения на фактические для данного запуска. Сверить `10de:25a9` и драйвер nvidia. В примерах используются функции Bash в том же терминале.

```bash
intel=0
rtx=1
bdf=0000:01:00.0
gpu=/sys/bus/pci/devices/$bdf
cat "$gpu"/{vendor,device,power/control}
readlink -f "$gpu/driver"
cat "/proc/driver/nvidia/gpus/$bdf/power"
sample_gpu() {
    printf '%s ' "$(cut -d' ' -f1 /proc/uptime)"
    cat "$gpu"/{power/runtime_status,power_state,power/runtime_suspended_time} | xargs
}
wait_gpu_idle() {
    for i in {1..60}; do
        sleep 1
        if grep -qx suspended "$gpu/power/runtime_status"; then
            sample_gpu
            sleep 5
            sample_gpu
            return
        fi
    done
    sample_gpu
    echo 'No suspend observed within 60 seconds'
    return 1
}
sample_gpu
wait_gpu_idle
```

Вывод — секунды с загрузки, runtime_status, состояние PCI, суммарное время runtime suspend в мс. Это наблюдение отдельного устройства, без системного сна. При отсутствии power_state отметить недоступность, не выводить D3cold из одного suspended. Ожидается control=auto, разрешённый Runtime D3, два suspended подряд и рост счётчика. 60 с — окно наблюдения, не норматив прошивки. При длительном active сначала разобрать клиентов в разделе 4. [NVIDIA RTD3](https://download.nvidia.com/XFree86/Linux-x86_64/620.85.02/README/dynamicpowermanagement.html) · [PCI PM ядра](https://docs.kernel.org/power/pci.html).

## 2. OpenGL и Vulkan

```bash
glxinfo -B | grep -E 'direct rendering|OpenGL renderer'
sample_gpu
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia glxinfo -B | grep -E 'direct rendering|OpenGL renderer'
sample_gpu
switcherooctl launch -g "$rtx" glxinfo -B | grep -E 'direct rendering|OpenGL renderer'
vulkaninfo --summary | grep -E 'deviceName|driverName|apiVersion'
switcherooctl launch -g "$rtx" vulkaninfo --summary | grep -E 'deviceName|driverName|apiVersion'
```

Обычный GLX должен показать Intel и прямой рендеринг. Обе пробы [PRIME Render Offload](https://download.nvidia.com/XFree86/Linux-x86_64/620.85.02/README/primerenderoffload.html) должны показать RTX. GLX проверяет Xwayland в текущем сеансе. Нативный Wayland проверяем ниже через Vulkan WSI. Перечисление устройств Vulkan может само разбудить RTX. Появление llvmpipe в списке допустимо, его выбор для отрисовки — повод остановить тест. Индекс Vulkan относится только к списку конкретного процесса.

## 3. CUDA и отдельный цикл пробуждения

Если установлены средства диагностики, однократно выполнить `nvidia-smi --query-gpu=name,driver_version --format=csv`. При необходимости проверить инициализацию CUDA Driver API без установки Toolkit. Код ниже использует первое CUDA-устройство на машине с одной NVIDIA. Он не измеряет скорость вычислений.

```bash
python3 - <<'PY'
import ctypes as c
lib = c.CDLL("libcuda.so.1")
count = c.c_int()
name = c.create_string_buffer(128)
def check(rc):
    if rc:
        raise SystemExit(f"CUDA error {rc}")
check(lib.cuInit(0))
check(lib.cuDeviceGetCount(c.byref(count)))
if count.value < 1:
    raise SystemExit("No CUDA device")
check(lib.cuDeviceGetName(name, len(name), 0))
print(count.value, name.value.decode())
PY
sample_gpu
wait_gpu_idle
```

После подтверждённого простоя запустить два коротких теста с окном. Между ними проверить, что Intel не оставила RTX активной. Если состояние иное, зафиксировать и дождаться простоя до пробы RTX. В этой части не вызывать NVML, nvidia-smi и vulkaninfo.

```bash
sample_gpu
switcherooctl launch -g "$intel" vkcube --wsi wayland --c 60
echo "Intel exit=$?"
sample_gpu
switcherooctl launch -g "$rtx" vkcube --wsi wayland --c 120 &
job=$!
sleep 1.5
sample_gpu
wait "$job"
echo "RTX exit=$?"
sample_gpu
wait_gpu_idle
tm2121-indicator --status
systemctl --user is-active app-org.tm2121.ProfileIndicator@autostart.service
```

Для каждого запуска записать Selected GPU, код выхода, наличие окна и артефактов. Приёмка — обе карты по очереди выбраны правильно, оба выхода 0, RTX действительно проснулась и снова перешла в suspended с ростом счётчика, рабочий стол остался на Intel. Для короткого окна при пропущенном переходе повторить с более частым чтением sysfs. Время оценивать от завершения клиента до первого наблюдаемого suspended с указанием интервала выборки.

## 4. Кто удерживает GPU

```bash
sample_gpu
fuser -v /dev/nvidia* /dev/dri/by-path/pci-${bdf}-*
systemctl is-active nvidia-persistenced nvidia-powerd
for f in /sys/bus/pci/devices/"${bdf%.*}".*; do
    echo "$f"
    cat "$f"/power/{control,runtime_status}
done
sample_gpu
```

Проверить доступные узлы, включая render и card. Если by-path отсутствует, сопоставить их по `readlink -f /sys/class/drm/card*/device` и `readlink -f /sys/class/drm/renderD*/device`. Пустой вывод fuser от обычного пользователя не исключает чужих клиентов. При необъяснимом active согласовать расширенный просмотр через `sudo fuser -v /dev/nvidia* /dev/dri/by-path/pci-${bdf}-*`. Не публиковать имена пользователей и PID.

Сверить активные дисплеи, внешние разъёмы, вычислительные задачи, игровые клиенты, браузеры и мониторинг. Наличие дескриптора само по себе не доказывает блокировку. По согласованию закрывать по одному известному приложению штатно и повторять тот же замер. Не завершать процессы принудительно, не отключать службы, не менять power/control, не выгружать драйвер. Если повторно нет suspended, сохранить длительность, состояние каждой функции PCI, журнал и список доступных клиентов. Причину оставить открытой до воспроизводимого сравнения.

## 5. Xiaomi Performance, Fn+K и сон

После согласования проверить сначала в простое на адаптере. Сохранить `tm2121-indicator --status`, `cat /sys/kernel/tm2121_funr/stnm`, состояние трея, KWin и sample_gpu. Пройти тот же цикл Fn+K, что до NVIDIA. На каждом переходе записать исходный и новый код, подпись, значок и число OSD. Проверить возврат RTX в простой. Повторить запуск vkcube на RTX в доступных режимах по отдельности. Не менять программный профиль для выравнивания показаний. [FUNR читает STNM](acpi/dsl/dsdt.dsl#L28270), [EV20 обрабатывает Fn+K](acpi/dsl/ssdt8.dsl#L469).

Сохранить работу. Остановить тестовые приложения, дождаться RTD3. До сна и после пробуждения повторить

```bash
cat /sys/power/mem_sleep
cat /sys/power/suspend_stats/{success,fail}
systemctl is-active tm2121-funr nvidia-powerd switcheroo-control
systemctl --user is-active app-org.tm2121.ProfileIndicator@autostart.service
tm2121-indicator --status
sample_gpu
journalctl -b -u systemd-suspend -u nvidia-suspend -u nvidia-resume --no-pager
journalctl -b -k --no-pager | grep -Ei 'PM: suspend|NVRM|Xid|fallen off|i915|tm2121'
```

Переход в сон выполнить вручную из меню Plasma после отдельного согласования. Не менять выбранный mem_sleep. Сверить прирост success, отсутствие новых fail и Xid, изображение, KWin на Intel, сохранность сеанса, один значок, совпадение STNM с подсказкой. Сравнить режимы до и после, учитывая [возможный SET штатного драйвера](driver/bitland-mifs-wmi.c#L314). Повторить Fn+K, OSD, оба запуска Vulkan и ожидание RTD3. Отметить сбой часов отдельно. Не вычислять длительность сна по скачку настенного времени. Ошибки nvidia-powerd классифицировать [отдельно](NVIDIA.md), без вывода об ограничении мощности по одному журналу.

## Результаты действующей установки, 13 декабря 2026 г.

Fedora 45, ядро 7.3.8-300.fc45.x86_64, Plasma и KWin 6.8.4-2.fc45, Xwayland 24.1.15-1.fc45, Mesa DRI и Vulkan 26.2.8-1.fc45, libglvnd-glx 1.7.0-10.fc45, switcheroo-control 3.0-9.fc45, glx-utils 9.0.0-12.fc45, vulkan-tools и vulkan-loader 1.4.363.0-1.fc45, qt6-qttools 6.12.1-1.fc45, psmisc 23.7-9.fc45. Перед графическими пробами ADP1 online=1. Непрерывной записи питания не было. [Версии NVIDIA и akmods](NVIDIA.md).

| Проверка | Наблюдение |
|---|---|
| Wayland | KWin Wayland, OpenGL ES, Mesa Intel Iris Xe (ADL GT2). eDP-1 connected на 0000:00:02.0, i915, 8086:46a6 |
| switcheroo-control | enabled, active. Intel Default=yes, ID 0, card1/renderD128. RTX ID 1, Discrete=yes, 0000:01:00.0, nvidia, card0/renderD129 |
| GLX | Direct rendering Yes во всех трёх пробах. По умолчанию Intel, после явного PRIME и switcherooctl NVIDIA GeForce RTX 2050/PCIe/SSE2 |
| Vulkan | Без фильтра Intel 1.4.354, NVIDIA 1.4.357 и llvmpipe. Через switcherooctl для RTX видна только NVIDIA. Были предупреждения ICD о функциях DisplayProperties и отфильтрованных драйверах. Оба vkcube Wayland выбрали запрошенный GPU, выход 0 |
| CUDA | nvidia-smi показал 620.85.02. cuInit успешен, одно устройство NVIDIA GeForce RTX 2050. Вычислительное ядро CUDA не запускалось |
| Питание | control=auto, Runtime D3 Enabled (fine-grained), Video Memory Off, S0ix Platform Support Supported, Status Disabled. Это отдельные показатели. После общей серии GLX/Vulkan/SMI/CUDA первый suspended примерно через 18,2 с |
| Клиенты | В доступном fuser виден chrome на nvidia0, nvidiactl, nvidia-modeset и renderD129 до и после. Препятствия RTD3 в этой пробе нет. Наблюдалась одна PCI-функция 01:00.0 |
| Индикатор | До и после Balanced 0x01, служба автозапуска active. Ранее [проверены сон и Fn+K](results/indicator-20261213/README.md). В этом сеансе не воспроизводили OSD, сон и Fn+K под разными режимами с новой версией |

Отдельная серия Vulkan без опроса NVML. В таблице секунды из /proc/uptime и накопленное время runtime suspend. Опрос после выхода RTX раз в секунду.

| Точка | Время, с | runtime_status | PCI | Счётчик, мс |
|---|---:|---|---|---:|
| Перед Intel | 2377,15 | suspended | D3cold | 2041508 |
| После Intel, 60 кадров | 2378,22 | suspended | D3cold | 2042579 |
| Во время запуска RTX | 2379,73 | resuming | D0 | 2043256 |
| Сразу после RTX, 120 кадров | 2382,34 | active | D0 | 2043256 |
| Первое наблюдение сна RTX | 2401,45 | suspended | D3cold | 2043636 |
| Повторный замер | 2406,46 | suspended | D3cold | 2048648 |

Возврат замечен через 19,11 с после выхода. За следующие 5,01 с счётчик вырос на 5012 мс. Это подтверждает возврат в RTD3 в данном сеансе. Визуальная оценка артефактов и повторение всего цикла на чистой установке ещё требуются.

Позднее отдельно зафиксированы ADP1 online=0, Silent (STNM 0x02), подсказка Plasma «Xiaomi Book Pro 16 · Silent», значок `battery-profile-powersave` и RTX suspended. Счётчики сна success и fail были нулевыми. Переход не наблюдался, поэтому его причину и показ OSD по этому снимку установить нельзя.
