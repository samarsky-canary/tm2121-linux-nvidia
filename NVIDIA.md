# NVIDIA Open на Xiaomi Book Pro 16 2022

[Контрольная установка](CLEAN_INSTALL_TEST.md) → NVIDIA → [гибридная графика](HYBRID_GRAPHICS.md)

**13 декабря 2026 г.** На действующей Fedora 45 KDE x86_64 с RTX 2050 GA107M (`10de:25a9`) подтверждён открытый модуль NVIDIA 620.85.02. На чистой системе этот этап начинается **после** проверки MIFS и Xiaomi Performance. Ниже разделены воспроизведённые наблюдения и команды будущей установки. Версии служат точкой сравнения, установка старой версии поверх обновлённой Fedora не требуется.

## Как выбирается открытый модуль

Для проверенной сборки RPM Fusion используется **`akmod-nvidia`**. В локальном SRPM `nvidia-kmod-620.85.02-1.fc45.src.rpm` раздел %prep вызывает `nvidia-kmod-noopen-checks` при штатном автоопределении. Скрипт проверяет PCI ID графических устройств по списку исключений. Если совпадений нет, выбирает дерево `kernel-open`. На этой машине результат подтверждён после загрузки. Установка отдельного пакета из репозитория CUDA, DKMS, .run, ручная настройка макросов RPM и принудительный выбор модуля не нужны.

Проверка опирается на [спецификацию RPM Fusion](https://github.com/rpmfusion/nvidia-kmod/blob/master/nvidia-kmod.spec), [определение PCI ID](https://github.com/rpmfusion/nvidia-kmod/blob/master/nvidia-kmod-noopen-checks), [описание вариантов модулей NVIDIA](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/kernel-modules.html) и установленный SRPM. Ветки master изменяются. Для другой версии перечитать фактически поставленные файлы. Страница RPM Fusion Howto/NVIDIA при проверке была недоступна.

## Эталон действующей системы

История `LC_ALL=C dnf history info 6` и `LC_ALL=C dnf history info 7` от 11 декабря содержит следующие команды. Это архивная запись, повторять оба шага в новом опыте не требуется.

```text
dnf install https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-45.noarch.rpm https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-45.noarch.rpm
dnf install akmod-nvidia xorg-x11-drv-nvidia-cuda xorg-x11-drv-nvidia-power
```

В транзакции 7 все пакеты RPM Fusion пришли из `rpmfusion-nonfree-nvidia-driver`. Файл этого репозитория принадлежит `fedora-workstation-repositories`. Пакет `akmods` пришёл из `fedora`, соответствующий `kernel-devel` из `updates`. Полные Free и Nonfree тоже были подключены. В этой системе Xiaomi Performance поставили позднее. Установка с одним дополнительным источником в обратном порядке пока не проверена.

| Компонент | Установленная версия |
|---|---|
| kernel-core и kernel-devel | 7.3.8-300.fc45.x86_64 |
| fedora-workstation-repositories, dnf5 и dnf5-plugins | 45-3.fc45, 5.4.9.0-1.fc45 |
| rpmfusion-free-release и rpmfusion-nonfree-release | 45-2.noarch |
| akmods, kmodtool | 0.6.2-14.fc45, 1.2.1-2.fc45 |
| akmod-nvidia, xorg-x11-drv-nvidia и подпакеты libs, kmodsrc, power, cuda, cuda-libs | 3:620.85.02-1.fc45, x86_64. Дополнительно libs и cuda-libs i686 |
| kmod-nvidia-7.3.8-300.fc45.x86_64 | 3:620.85.02-1.fc45.x86_64 |
| nvidia-modprobe, nvidia-persistenced, nvidia-settings | 3:620.85.02-1.fc45.x86_64 |
| nvidia-gpu-firmware | 20261124-1.fc45.noarch |
| akmod-tm2121-funr и kmod для этого ядра | 0.1.0-2.fc45 и 0.1.0-1.fc45 |

## 1. Предварительная проверка и источник

Согласовывать изменения поэтапно. Команды с правами администратора приведены для владельца после согласования. Действия DNF могут добавить зависимости и импортировать ключи. Проверять источник, подпись, отпечаток ключа и итоговый список пакетов. При неожиданном удалении, замене пакетов Mesa, смешении поставщиков или недоступном репозитории остановиться.

```bash
uname -r
mokutil --sb-state
rpm -q "kernel-devel-$(uname -r)" akmods fedora-workstation-repositories dnf5-plugins
dnf repo list --all | grep -Ei 'fedora|updates|rpmfusion|cuda|nvidia'
lspci -nnk | grep -EA3 'VGA compatible controller|3D controller'
grep -oE '(rd.driver.blacklist|modprobe.blacklist|nvidia[^ =]*|nouveau[^ =]*)=[^ ]+|nomodeset' /proc/cmdline
```

Отсутствие совпадений grep на чистой системе допустимо. Сохранить исходные параметры загрузки локально для всех ядер, например вывод `grubby --info=ALL` при наличии доступа. Не публиковать его целиком. При включённом Secure Boot сначала отдельно согласовать подпись и регистрацию ключа согласно `/usr/share/doc/akmods/README.secureboot`. Не отключать защиту. Не продолжать поверх стороннего установщика или конфигурации с непонятным происхождением.

Если отсутствует файл репозитория или команда config-manager, установить недостающие [пакеты Fedora](https://packages.fedoraproject.org/pkgs/fedora-workstation-repositories/fedora-workstation-repositories/). Если источник уже включён, пропустить изменение. Для новой установки достаточно проверить доступность пакетов из одного источника. [Синтаксис DNF5](https://dnf5.readthedocs.io/en/latest/dnf5_plugins/config-manager.8.html).

```bash
sudo dnf install fedora-workstation-repositories dnf5-plugins
sudo dnf config-manager setopt rpmfusion-nonfree-nvidia-driver.enabled=1
dnf repo list --enabled
dnf --refresh repoquery --available --latest-limit=1 --queryformat '%{name} %{evr}.%{arch} %{repoid}\n' akmod-nvidia xorg-x11-drv-nvidia{,-power,-cuda}
```

## 2. Проверка последствий до установки

`xorg-x11-drv-nvidia-power` предоставляет службы сна и nvidia-powerd. Для воспроизведения диагностики включён `xorg-x11-drv-nvidia-cuda`, владелец nvidia-smi. Для одного рабочего стола без NVML его можно исключить из запроса. Для проверки CUDA Driver API достаточно libcuda из cuda-libs. CUDA Toolkit и дополнительные репозитории не требуются.

```bash
dnf --assumeno install akmod-nvidia xorg-x11-drv-nvidia-power xorg-x11-drv-nvidia-cuda
review=$(mktemp -d)
dnf download --destdir="$review" akmod-nvidia.x86_64 xorg-x11-drv-nvidia.x86_64 xorg-x11-drv-nvidia-power.x86_64 xorg-x11-drv-nvidia-cuda.x86_64
rpmkeys --checksig "$review"/*.rpm
rpm -qp --scripts "$review"/*.rpm
```

Просмотр транзакции с `--assumeno` ожидаемо завершается отказом от установки. Если DNF требует права для просмотра, согласовать его отдельно. При неизвестном ключе сначала проверить его по независимому доверенному источнику и согласовать импорт. Не обходить проверку. Сверить проверенные версии с предложением DNF перед подтверждением.

**Отдельное согласование параметров загрузки.** В версии 620.85.02-1.fc45 [сценарий RPM Fusion](https://github.com/rpmfusion/xorg-x11-drv-nvidia/blob/master/xorg-x11-drv-nvidia.spec) при первой установке вызывает grubby для всех ядер, убирает nomodeset и добавляет `rd.driver.blacklist=nouveau,nova_core` и `modprobe.blacklist=nouveau,nova_core`. Оба параметра присутствуют в текущей загрузке. Назначение — исключить конкуренцию драйверов за PCI-устройство при старте. Зафиксировать исходную привязку и обосновать необходимость перехода на NVIDIA для данного опыта. Без согласования этих эффектов установку остановить. На удалении сценарий снимает параметры списка и может переименовать xorg.conf. Не применять вручную grubby, dracut, nvidia-xconfig, параметры NVreg, дополнительные blacklist или правки Wayland.

## 3. Установка и проверка до перезагрузки

На обновлённой системе с совпадающими заголовками после согласования выполнить

```bash
sudo dnf install akmod-nvidia xorg-x11-drv-nvidia-power xorg-x11-drv-nvidia-cuda
dnf history list --contains-pkgs=akmod-nvidia
rpm -q --scripts akmod-nvidia xorg-x11-drv-nvidia
rpm2cpio /usr/src/akmods/nvidia-kmod.latest | cpio -i --quiet --to-stdout '*.spec' '*noopen-checks'
systemctl status akmods --no-pager
journalctl -b -u akmods --no-pager
```

Записать `dnf history info ID`, подставив номер новой транзакции. Команда cpio только печатает исходники. В проверенной версии posttrans запускает akmods в фоне. Дождаться окончания сборки. Один статус службы или истечение нескольких минут не подтверждают успех. Проверить конкретное ядро, которое будет загружено, и оба модуля. При первой установке ожидается текущее ядро.

```bash
K=$(uname -r)
rpm -q "kernel-devel-$K" "kmod-nvidia-$K" "kmod-tm2121-funr-$K"
for m in nvidia nvidia_drm nvidia_modeset nvidia_uvm tm2121_funr; do
    modinfo -k "$K" -F filename "$m"
    modinfo -k "$K" -F vermagic "$m"
done
modinfo -k "$K" -F license nvidia
modinfo -k "$K" -F version nvidia
```

Все vermagic должны начинаться с выбранного выпуска ядра. Сверить версию NVIDIA с пользовательскими библиотеками и лицензию с ожидаемой `Dual MIT/GPL`. При ошибке посмотреть `/var/cache/akmods/nvidia/` и `/var/cache/akmods/tm2121-funr/`, наличие заголовков и доступное место. Не перезагружаться с неполной сборкой и не запускать параллельную принудительную пересборку.

## 4. После согласованной перезагрузки

```bash
uname -r
cat /proc/driver/nvidia/version
cat /sys/module/nvidia_drm/parameters/modeset
lspci -nnk | grep -EA3 'VGA compatible controller|3D controller'
rpm -qa --qf '%{NAME} %{EPOCHNUM}:%{VERSION}-%{RELEASE}.%{ARCH}\n' | grep -E '^(kernel-(core|devel)|akmod|kmod-|nvidia|xorg-x11-drv-nvidia|switcheroo|mesa-|vulkan-|glx-utils)' | sort
systemctl is-enabled akmods nvidia-powerd nvidia-persistenced nvidia-suspend nvidia-resume
systemctl status akmods nvidia-powerd tm2121-funr --no-pager
journalctl -b -k --no-pager | grep -Ei 'NVRM|Xid|nvidia|nouveau|nova_core|i915|tm2121'
journalctl -b -u nvidia-powerd --no-pager
```

Эталон — `NVIDIA UNIX Open Kernel Module ... 620.85.02`, `Dual MIT/GPL`, modeset `Y`, Intel i915 и NVIDIA nvidia. Все пять vermagic совпали с ядром. Проверять загруженный модуль через /proc отдельно от modinfo на диске. При расхождении не продолжать тесты до выяснения причин. Отсутствие доступа к журналу отмечать отдельно.

На текущей машине akmods и tm2121-funr — active/exited, nvidia-suspend и nvidia-resume включены, nvidia-persistenced отключён и неактивен. nvidia-powerd включён и active/running, но в этой загрузке есть отказ контроллера DC со стороны SBIOS, `JpacCore::startUp() failed`, `Failed to get SysPwrLimitGetInfo` и сообщения об отсутствии JPAC. Наличие процесса не подтверждает работу Dynamic Boost. Ошибки DC сами по себе не доказывают ограничение GPU на сети. См. [разбор NVPCF](FEDORA.md#ssdt16-и-nvidia-dynamic-boost) и [документацию NVIDIA](https://download.nvidia.com/XFree86/Linux-x86_64/620.85.02/README/dynamicboost.html). Службы оставить в состоянии, заданном пакетами. Перейти к [проверкам графики](HYBRID_GRAPHICS.md).

## 5. Следующее ядро и откат

[akmods в Fedora](https://packages.fedoraproject.org/pkgs/akmods/akmods/) запускается при установке ядра и при загрузке. Проверены локальные `/usr/lib/kernel/install.d/95-akmodsposttrans.install`, `akmods.service` и `/usr/share/doc/akmods/README`. Автоматический переход на другое ядро с обоими модулями ещё не проверен.

После очередного согласованного штатного обновления взять точный новый выпуск из `rpm -q kernel-core --qf '%{VERSION}-%{RELEASE}.%{ARCH}\n'`. До перезагрузки повторить раздел 3 с `K`, равным этому выпуску вместо uname, проверить `journalctl -b -u "akmods@$K.service" --no-pager` и оба kmod. Не удалять предыдущее ядро. После загрузки сверить uname, повторить раздел 4, PRIME, RTD3, Fn+K и сон. Не выдавать ручную сборку за успешную автоматическую.

При сбое загрузки выбрать предыдущее рабочее ядро в существующем меню. Это не отменяет изменения grubby для всех ядер или обновление библиотек. Для отката выделенной транзакции сначала изучить `dnf history info ID` и `dnf --assumeno history undo ID`. Только после согласования корректного списка выполнить `sudo dnf history undo ID`. Отдельно проверить сгенерированные kmod, возможные остатки и исходные параметры. Не удалять общие akmods, Mesa, ядра, firmware или Xiaomi Performance. Если план задевает их или предыдущие пакеты недоступны, остановиться и согласовать восстановление из резервной копии. Если источник был включён только для опыта и драйвер удалён, согласовать возврат исходной настройки. При исходном enabled=0 без переопределений убрать созданное на этапе 1 переопределение командой `sudo dnf config-manager unsetopt rpmfusion-nonfree-nvidia-driver.enabled` и проверить `dnf repo list --enabled`. Если уже существовало явное значение, восстановить именно его. После перезагрузки сверить Wayland, Intel, привязки и индикатор. Этот откат ещё не испытывался.
