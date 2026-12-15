# Xiaomi Book Pro 16 2022 on Fedora KDE

[Русский](README.md) · **English**  |  [Download Xiaomi Performance v0.2.0-1](https://github.com/samarsky-canary/tm2121-linux-nvidia/releases/tag/v0.2.0-1)

**[Compare Silent, Balanced and Turbo](HARDWARE_PROFILES.md)** · [KDE indicator](#hardware-profile-indicator-for-plasma) · [Reproduce the tests](TESTING.md) · [ACPI analysis](FEDORA.md)

[Notes for resuming work after a reboot](HANDOFF.md)

**Status as of December 13, 2026.** We verified Fn+K switching, FUNR readout, Plasma’s on-screen display (OSD) and separate three-minute CPU and RTX 2050 workloads. Firmware handles switching. Changes to the Bitland driver and software switching through HQWI are on hold. We confirmed [recovery in Windows](BALANCED_RECOVERY.md). A performance comparison with Windows is planned separately.

The repository includes disassembled ACPI tables and anonymized measurements in `results/`. Raw dumps and individual run logs stay local. Links under `logs/tm2121-*/` work only in a checkout containing those files. Supporting research notes are in Russian.

## Hardware profile indicator for Plasma

Run the [user-space indicator](scripts/profile_indicator.py) manually from the repository root in a KDE session. The tray icon requires PySide6. You can run it without installing services or changing TuneD settings.

[Fedora 45 KDE RPM installation and rollback](packaging/README.en.md). The KDE menu entry is **Xiaomi Performance**. We tested installation of 0.1.0-1, autostart after reboot and the upgrade to 0.1.0-2 with its own application icon.

### Manual startup after reboot

In a Plasma terminal, run the following from the repository root as a regular user.

```bash
python3 scripts/profile_indicator.py --start
```

If STNM is available, the indicator reads the mode immediately. Otherwise it checks the model and BIOS, builds the module from the project sources in a temporary directory against the running kernel’s headers, and compares the full `vermagic` with the stock Bitland module. You need build tools, matching kernel-devel and polkit. Review the sources before approving the prompt. Only `insmod` runs with administrator privileges. The module checks the DSDT. To test the build without loading the module, run `python3 scripts/profile_indicator.py --check`.

To keep the indicator running after you close the terminal, start it as a transient user service.

```bash
systemd-run --user --unit=tm2121-indicator --collect --working-directory="$PWD" /usr/bin/python3 scripts/profile_indicator.py --start
```

Check `systemctl --user status tm2121-indicator`. D-Bus prevents a second instance in the same session. To quit, choose “Выход” (Exit) in the tray or run `systemctl --user stop tm2121-indicator` if started as a service. The module stays loaded until reboot. To unload it earlier with separate approval, run `pkexec /usr/bin/rmmod tm2121_funr` and verify `test ! -e /sys/kernel/tm2121_funr`. The same procedure applies if the tray failed to start after the module loaded. Manual startup leaves installation and autostart settings unchanged.

### Other commands

| Command | Action |
| --- | --- |
| `python3 scripts/profile_indicator.py --demo` | Test the tray and native OSD without a module or hardware access. “Следующий пример” (Next example) changes only the preview. All previews carry a “Демо” (Demo) label. |
| `python3 scripts/profile_indicator.py --status` | Read STNM once and print the mode name and code. |
| `python3 scripts/profile_indicator.py` | Display the current mode in the tray and show the OSD on changes. |

The last two commands require read access to `/sys/kernel/tm2121_funr/stnm` from the [diagnostic module](driver/funr/tm2121-funr.c). They exit with an explanation if it is unavailable. Neither loads a module. Stock WMI bindings work without a Bitland patch.

Hover over the icon for the mode name. Click it or choose “Показать режим” (Show mode) to display **Silent**, **Balanced** or **Turbo** through `org.kde.osdService.showText`. Choose “Выход” (Exit) to quit. Manual startup does not enable autostart.

STNM sends no notifications, so the indicator polls every 500 ms. It displays changes from any source, including Fn+K. Brief intermediate states can be missed. Read failures show “Режим недоступен” (Mode unavailable). The first successful read at startup or after access returns updates the icon silently.

The script leaves key events, sysfs and KDE/TuneD software profiles alone. Automatic writes by the stock driver remain a separate issue. [Indicator tests](tests/test_profile_indicator.py) simulate STNM and OSD.

### Battery use and resume

[December 13 measurements](results/indicator-20261213/README.md). The tray continued to track all three modes after manual s2idle. Polling twice per second used about 0.15% of one logical CPU. The data are insufficient to quantify battery impact. The system clock jumped on resume.

### Fn+K indicator test on December 12, 2026

We temporarily loaded `tm2121-funr` on kernel `7.3.8-300.fc45.x86_64` without installing it. Both WMI devices stayed bound to stock Bitland. STNM and the tooltip initially showed Silent. During three manual switches we monitored STNM, the tray’s `ToolTip` property and Plasma’s `osdText` signal independently. Times are seconds since monitoring began.

| First STNM observation | Plasma signal | OSD icon | Tray tooltip at next sample |
| --- | --- | --- | --- |
| 9.5 s · 01 | 9.6 s · Balanced | `speedometer` | 10.0 s · Balanced |
| 14.5 s · 03 | 14.6 s · Turbo | `battery-profile-performance` | 15.0 s · Turbo |
| 18.5 s · 02 | 18.6 s · Silent | `battery-profile-powersave` | 19.0 s · Silent |

Each transition produced one signal. We sampled STNM and the tray every 500 ms, so the exact delay from the keypress is unknown. After the cycle, `ADP1/online=1`, `MITE=0x01` and hardware mode Silent (`0x02`) coincided with stock `platform_profile` still reporting `balanced`.

To finish the temporary test, choose “Выход” (Exit) in the tray. With separate approval, unload the module using `sudo rmmod tm2121_funr` or leave it until reboot. This test did not enable autostart.

### CPU limits during Fn+K switching on December 12, 2026

During a second cycle with the indicator, we monitored STNM and CPU package-0 limits via powercap. The [local recording](logs/tm2121-funr-rapl-20261212T192446Z-Jw0rl7/measurements.csv) contains 164 samples over 41.08 s at roughly 250 ms intervals. We checked STNM before and after each limit read. Both zones were enabled. AC stayed connected (`ADP1/online=1`), `/etc/tuned/active_profile` stayed at `balanced` and CPU0 EPP at `balance_performance`. We launched no workload.

| Mode | First STNM sample from start (s) | First limit change after STNM (s) | RAPL MMIO PL1 (W) | PL2 (W) |
| --- | ---: | ---: | --- | ---: |
| Silent 02 | 0.00 | initial state | 18 | 20 |
| Balanced 01 | 9.32 | 3.78 | 35 → 36 | 56 |
| Turbo 03 | 20.67 | 0.50 | 50 → 51 → 52 | 64 |
| Silent 02 | 33.02 | 0.25 | 18 | 20 |

PL1 is the sustained power limit and PL2 the short-term limit. MMIO retained the previous values until the first update. Delays are estimates from this run. PL4 stayed at 140 W and MSR readings stayed at 52/64/140 W. MMIO changes confirmed distinct CPU limits even with a constant software profile. These limits alone cannot establish actual consumption or a fixed TDP.

In an [earlier run under load](logs/tm2121-cpu-20261211T141542Z-ybNzJw/summary.md), Balanced PL1 ranged from 39 to 50 W. This short test observed Balanced for only 11.35 s, so 36 W is no upper bound for the mode.

### Sustained CPU load on AC

[December 12, 2026 run](results/cpu-20261212/README.md) · [Per-minute and full-run summary](results/cpu-20261212/summary.csv) · [RAPL transitions](results/cpu-20261212/limits.csv). Each mode ran for 180 s. After 100 s, PL1 fell to 15 W in Silent and 35 W in Balanced. Turbo retained 52 W but performed similarly to Balanced in stress-ng int64.

### Sustained RTX 2050 load on AC

[December 12, 2026 run](results/rtx2050-20261212/README.md) · [Summary](results/rtx2050-20261212/summary.csv) · [540 samples](results/rtx2050-20261212/samples.csv). Three-minute glmark2 terrain 4K runs produced 75 FPS in Silent, 185 in Balanced and 194 in Turbo. SW Thermal Slowdown appeared in Balanced from second 53. We did not run a combined CPU and GPU workload.

## TM2121 power profiles on December 11, 2026

All 12 MIFS GET `0x08` responses matched byte for byte on the OEM charger, on battery and after Fn+K. The first two bytes echoed the function and the trailing field was `ReturnCode=0x8000`. The MIFS mode offset and codes remain unknown. In a separate GET `0x13` test with `ADP1/online=1`, byte `4` was `0x00` instead of `0x02`. This check made Fedora return `EOPNOTSUPP` before sending a profile SET. [GET `0x08` series](logs/tm2121-20261211T134451.648793Z-35cvofq6/responses.md) · [GET `0x13` test](logs/tm2121-20261211T135235.099037Z-98r40zqo/responses.md).

In SSDT12, `HQWmiCommonInterface.SetPerformanceMode` (Method ID `9`) updates `STNM` and calls `NTDP`. This interface has no public getter. The original Windows OSD identified event codes `02` as Silent, `01` as Balanced and `03` as Turbo. Passive ETW tracing during Fn+K showed no WMI method calls. We found no separate OEM profile selector in the installed Xiaomi PC Manager.

Windows met all five checks for GUID, Method ID, signature, a single active instance and OEM power supply. All six GET `0x08` responses (immediately and two seconds after each switch) matched the 12 Fedora responses byte for byte. **This query cannot distinguish hardware modes on this BIOS.** Offline analysis of `MiScenarioRecognition.exe` showed that its SPPT code passes numerical power values instead of event values `1/2/3`. [Windows results](WINDOWS.md#результаты-windows--11-декабря-2026-г).

An independent load test confirmed hardware switching via Fn+K. Events `0x16` gave `EVBU[2]=0x02 → 0x01 → 0x03`. Under identical 60-second tests, CPU package power measured `20.02 → 39.83 → 40.90 W`. RAPL MMIO limits differed across all three states. Stock `platform_profile` reported `balanced`. [CPU measurements](logs/tm2121-cpu-20261211T141542Z-ybNzJw/summary.md).

[FEDORA.md](FEDORA.md) covers the full `FUNR` path, `STNM` read diagnostics, proposed HQWI SET parameters and NVIDIA NVPCF analysis. The Windows interface investigation is complete. The owner’s RTX 2050 reference figures are 18–25 W in Silent, about 35 W in Balanced and up to 42 W in Turbo.

## Tested configuration

| Component | Local readings |
| --- | --- |
| DMI | `TIMI` / `Xiaomi Book Pro 16 2022`, SKU `TM2121-40435`, board `TM2121`, revision `V54N1` |
| BIOS | `XMAAD6B0P1717`, December 13, 2022 |
| CPU and memory | Core i7-1260P, 16 logical CPUs, `MemTotal=16073280 kB` |
| Graphics | Iris Xe `8086:46a6` with `i915`, RTX 2050 GA107M `10de:25a9` with `nvidia` |
| Display and touchpad | Connected eDP, `3840×2400`, EDID `ATNA60YV06-0`. Touchpad `GXT7863:00`, `27c6:01e0` |
| Fedora and Plasma | Fedora 45 KDE Plasma Desktop Edition, Plasma `6.8.4-1.fc45` |
| Kernel | Running `7.3.8-300.fc45.x86_64` with matching `kernel-devel` installed |
| Power management | `tuned` and `tuned-ppd` `2.29.0-1.fc45` installed. System D-Bus service status was unavailable in this session |
| NVIDIA | NVIDIA UNIX Open Kernel Module `620.85.02` loaded, `xorg-x11-drv-nvidia-power` `620.85.02-1.fc45` installed |
| Security and tools | Secure Boot disabled, `/sys/fs/selinux/enforce=1`, `iasl` `20260930` |

`platform-profile-0` identifies as `bitland-mifs-wmi` and reports `balanced` with choices `low-power balanced balanced-performance performance`. The legacy `/sys/firmware/acpi/platform_profile` interface agrees. `ADP1` (`Mains`) reports `online=1` and `ucsi-source-psy-USBC000:001` (`USB`, `scope=System`) reports `online=0`. Bitland exposes no module parameters. Under `/sys/bus/wmi/devices/`, `bitland-mifs-wmi` handles command GUID `B60BFB48-3E5B-49E4-A0E9-8CFFE1B3434B` and `redmi-wmi` handles event GUID `46C93E13-EE9B-4262-8488-563BCA757FEF`.

## Exact Fedora source

The installed `bitland-mifs-wmi.ko.xz` belongs to `kernel-modules-7.3.8-300.fc45.x86_64`. Its RPM header identifies `kernel-7.3.8-300.fc45.src.rpm`, downloaded from Fedora Koji. The SRPM header and payload checksums verified. The downloaded copy lacked an OpenPGP signature. The installed module’s SHA-256 matched the RPM. [Fedora Koji source RPM](https://kojipkgs.fedoraproject.org/packages/kernel/7.3.8/300.fc45/src/kernel-7.3.8-300.fc45.src.rpm) · [Fedora package](https://packages.fedoraproject.org/pkgs/kernel/kernel-modules/fedora-45-updates.html).

The `%prep` section of `kernel.spec` lists `patch-7.3-redhat.patch` and optional `linux-kernel-test.patch`. We checked the former with `git apply --numstat`. It leaves `drivers/platform/x86/bitland-mifs-wmi.c`, `redmi-wmi.c`, `drivers/acpi/ac.c`, `platform_profile.c` and `power_supply_core.c` unchanged. The latter is empty. The [source copy](driver/bitland-mifs-wmi.c) matches `linux-7.3.8/drivers/platform/x86/bitland-mifs-wmi.c` in the SRPM’s `linux-7.3.8.tar.xz` byte for byte. Local headers confirm `CONFIG_BITLAND_MIFS_WMI=m`.

| File | SHA-256 |
| --- | --- |
| `kernel-7.3.8-300.fc45.src.rpm` | `276492eea9b6631f3fb30e76a5f7699cfa5cdf4142d0d4da89a43b6e7222e71a` |
| `driver/bitland-mifs-wmi.c` | `9284e7c762689273de8cc98f371deeb6ec3b1ebf127d7194a7631fd965f8889a` |
| Installed `bitland-mifs-wmi.ko.xz` | `a4f30c4d831d1f6aa748d90ef03236a037516d1fcfb9d75f4da783fd0c2407fa` |

## ACPI and the MIFS format

`iasl -d` disassembled the DSDT and 28 SSDTs individually. The repository retains the four tables used in this report. For SSDT8 we also resolved references with `iasl -e acpi/dsdt.dat acpi/ssdt12.dat -d acpi/ssdt8.dat`. For SSDT12 and SSDT16 we supplied the DSDT via `-e`. Results matched the separate disassemblies. We did not retry `iasl -da` after the earlier `AE_ALREADY_EXISTS` error.

| Table | OEM Table ID | Contents |
| --- | --- | --- |
| [DSDT](acpi/dsl/dsdt.dsl) | `XMCC2121` | `H_EC`, `STNM`, `ACIN`, `ADPW`, `FUNR`, `NTDP`, `_Q24`, `ADP1._PSR` |
| [SSDT8](acpi/dsl/ssdt8.dsl) | `XMCC1806` | `WMID` with `_UID="MIFS"`, `_WDG`, `WMAA`, `WSMI`, `WQAB`, `EV20` |
| [SSDT12](acpi/dsl/ssdt12.dsl) | `ADL-P-M` | `MITE` field and separate `HQWI.WM01` method whose profile branch writes `STNM` and calls `NTDP`. This method belongs to another WMI GUID |
| [SSDT16](acpi/dsl/ssdt16.dsl) | `NvdTable` | `\_SB.NPCF`, NVIDIA `_DSM` handler and NVPCF parameter buffer |

In SSDT8’s `_WDG`, the control GUID has Object ID `AA`. `WMAA` passes `Arg1` and `Arg2` to `WSMI`, which triggers an SMI via `WSSP`. Then `WMAA` copies the 256-bit `WMIB` field into `MEBU` and returns the entire buffer. AML does not parse the profile or adapter-type payload. [WMI wrapper](acpi/dsl/ssdt8.dsl#L312).

We extracted embedded BMF `WQAB` from SSDT8 and decoded it offline with `bmf2mof`. In the [local MOF](acpi/dsl/ssdt8-wqab.mof#L32), `MICommonInterface.MiInterface` has Method ID `1`, input `InData[32]`, output `OutData[30]` and `uint16 ReturnCode`. Sequential MOF layout places `OutData` at offsets `0–29` and status at `30–31`. This is the firmware interface description. Confirming the actual `function`, profile and status fields requires an SMI response. [bmfdec source](https://github.com/pali/bmfdec).

The [local event AML](acpi/dsl/ssdt8.dsl#L469) shows `_WED(0x20)` forwarding to `EV20`. Branch `0x16` returns `EVBU[0..2] = {0x01, 0x16, new STNM}`, updates `STNM` and calls `NTDP`. With `MITE != 0` the cycle is `1 → 3 → 2 → 1`. With `MITE == 0`, state `1` leads to `2`. `MITE` comes from an NVS field in SSDT12. The tables leave its initialization and dependence on AC power unresolved. The event byte `EVBU[2]` gives no offset for a `WMAA` response.

| OEM profile | Candidate `STNM` | Evidence |
| --- | --- | --- |
| Silent | `0x02` | AML singles out mode 2 in `NTDP` and `_Q24`. The generic `redmi-wmi` driver labels event 2 Silent |
| Balanced | `0x01` | AML uses mode 1 in the cycle and when resetting test mode. `redmi-wmi` labels event 1 Balanced |
| Performance | `0x03` | AML includes 3 in the conditional cycle. `redmi-wmi` labels event 3 Turbo |

These are the likely TM2121 **EC and event values**. The MIFS GET byte and SET code need independent correlation with Xiaomi OSD modes. The generic Redmi keymap includes `0x04`, which is absent from this machine’s SSDT8 cycle.

## HQWI.WM01 and OEM interfaces

The SSDT12 `_WDG` entry has GUID `657B6048-310C-4A90-A211-10A17922A0AF`, Object ID `01`, one instance and flags `0x06` (method and string). Linux sees the GUID with no driver bound. Decoded `WQ00` declares `HQWmiCommonInterface` and `SetPerformanceMode` with WMI Method ID **9**. The value `01` is the AML suffix in `WM01`. GUID `F80A5498-23F3-4053-A244-B39067EC476F` belongs to `DBICommonInterface` and `WMAB`. [`_WDG` entries](acpi/dsl/ssdt12.dsl#L77) · [Decoded `WQ00`](acpi/dsl/ssdt12-wq00.mof) · [ACPI WMI format](https://docs.kernel.org/wmi/acpi-interface.html).

| Property | `HQWI.WM01` | `WMID.WMAA` |
| --- | --- | --- |
| MOF method signature | `SetPerformanceMode([in] string req, [out] string ret)`, ID `9` | `MiInterface([in] uint8 InData[32], [out] uint8 OutData[30], [out] uint16 ReturnCode)`, ID `1` |
| AML dispatch | `Arg1 & 0xFF` selects the branch. Branch `9` converts `Arg2` to an integer | `WSMI` receives `Arg1` and `Arg2`. The input buffer carries the subcommand and data. SMI handles the operation |
| Mode write | Branch `9` calls `ECWT` for `STNM` and 5 ms later calls `NTDP` with `ECRD(STNM)`. The client gets a fixed string without the `ECRD` readback. Maintenance branch `8` resets test mode and also writes `STNM` | Fedora treats function `0x08` as profile GET/SET. AML shows the transport. SMI hides TM2121 SET semantics |
| Mode read | Neither `WM01` nor the MOF exposes `GetPerformanceMode`. The internal `ECRD` refreshes `NTDP` after writing | All measured GET `0x08` responses confirmed the layout and had identical payloads in this series |
| Result checks | The success string sits outside `CondRefOf`. `ECWT` depends on `ECAV` and acquiring `ECMT`. `ECRD` can return `0` if access fails | SMI determines status and data. The mode field’s offset and meaning require separate validation |

Both tables belong to the same firmware. `WM01` and the Fn+K branch of `EV20` explicitly share `STNM` and `NTDP`. `NTDP` switches `ODV1–ODV3` and notifies `IETM` with `0x88`. In SSDT12 NVS, `MITE` gates the Fn+K transition from `STNM=1` to `3`. AML for `WM01` Method ID `9` checks neither `MITE` nor power. `WMAA` might access the same state through SMI, maintain independent state or leave the profile GET payload empty. The tables cannot establish which interface came first. [`WM01` branch](acpi/dsl/ssdt12.dsl#L398) · [Fn+K and `MITE`](acpi/dsl/ssdt8.dsl#L469) · [`NTDP`](acpi/dsl/dsdt.dsl#L28289).

Stock Fedora modules have no HQWI GUID alias. The reviewed Bitland and micontrol-linux implementations use MIFS, while `redmi-wmi` handles events. For another Xiaomi model, TM2424, micontrol provides a Windows HQWI client and reports a response string from `SetPerformanceMode`. The author found no references to these methods in `IoTService.exe`. A third-party HQWI client exists, but the OEM OSD path on TM2121 requires direct observation. Xiaomi documents Fn+K on supported laptops without specifying the underlying calls. [micontrol Linux port](https://github.com/AbyssMoon/micontrol-linux#как-это-работает) · [HQWI client](https://github.com/arcane-D7/micontrol/blob/main/src-tauri/src/hw/hq_wmi.rs) · [TM2424 investigation](https://github.com/arcane-D7/micontrol/blob/main/docs/HARDWARE_INVESTIGATION.md) · [Xiaomi Fn+K guide](https://cdn.cnbj1.fds.api.mi-img.com/ics-resources/articles/60b0983b4d8b00542f29ac49.html).

### Four event bytes and a draft full-buffer capture

Fedora’s `redmi-wmi` reads the first four bytes of the 32-byte ACPI buffer with `get_unaligned_le32()` and looks up the code in its sparse keymap. Linux input core emits the entry code as `MSC_SCAN` before `KEY_PERFORMANCE`. This exposes `EVBU[2]` for events recognized by the stock modules. [Sparse keymap source](https://github.com/gregkh/linux/blob/v7.3.8/drivers/input/sparse-keymap.c#L234).

The [draft `redmi-wmi` diagnostic patch](patches/0002-redmi-wmi-tm2121-fnk-diagnostics.patch) preserves the original type and length checks. On an exact TM2121 DMI match with `buffer[0]=0x01` and `buffer[1]=0x16` it logs `EVBU[2]`, length and all raw bytes before key mapping. It passed `git apply --check` against the exact Fedora SRPM source and `checkpatch`. Building or loading it requires separate approval.

### Fn+K events and CPU load

On the OEM charger we ran `stress-ng --cpu 16 --cpu-method int64 --timeout 60s --metrics-brief` after each of three Fn+K presses. Starting temperatures were `44 ± 3 °C`. TuneD and tuned-ppd remained active, with TuneD showing `balanced` before and after each test. [Full table and raw files](logs/tm2121-cpu-20261211T141542Z-ybNzJw/summary.md) · [turbostat](https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/f91a3aa6bce480fe6e08df540129f4a923222419/tools/power/x86/turbostat/turbostat.8).

| First four event bytes | `EVBU[2]` | Start / peak (°C) | Busy (%) | Bzy_MHz | CPU package (W) | RAPL MMIO PL1 / PL2 / PL4 (W) |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `01 16 02 00` | `0x02` | 44 / 52 | 99.14 | 2275 | 20.02 | 18 / 20 / 140 |
| `01 16 01 00` | `0x01` | 41 / 72 | 99.18 | 3254 | 39.83 | 39 → 50 / 56 / 140 |
| `01 16 03 00` | `0x03` | 45 / 72 | 99.74 | 3297 | 40.90 | 52 / 64 / 140 |

RAPL MSR showed `52 / 64 / 140 W` throughout. RAPL MMIO showed lower PL1/PL2 in `0x01` than in `0x03` despite similar average CPU power. `CoreThr=0` and core/package thermal throttling counters stayed flat. Changes in power, frequency and MMIO confirm distinct hardware states. Stock GET reported `balanced` throughout. The raw 32-byte GET responses came from an earlier, separate series. [WINDOWS.md](WINDOWS.md) covers Windows label mapping and the search for the actual OSD call.

## Why Fedora behaves this way

In the [7.3.8 source](driver/bitland-mifs-wmi.c#L116), byte 1 carries GET `0xFA` or SET `0xFB` and byte 3 carries function `0x08`. SET puts the value in byte 4. GET reads `result.data[0]` from byte 4 and maps `0, 1, 2, 3` to `balanced`, `balanced-performance`, `low-power` and `performance` respectively. `platform_profile_probe()` advertises all four without probing TM2121 capabilities.

| Observation | Explanation from source and ACPI |
| --- | --- |
| `balanced-performance` and `performance` return `EOPNOTSUPP` | Both call `bitland_check_performance_capability()` before SET. External power passed the hardware check. GET `0x13` returned `0x00` in byte `4`. Fedora expected `0x02` and rejected the request before SET. |
| Writing `low-power` succeeds but reads back as `balanced` | SET sends `2` via `wmidev_invoke_procedure()`, discarding the firmware result. Reading `balanced` means byte 4 is zero. The data cannot distinguish a wrong GET offset from a rejected SET. |
| Writing and reading `balanced` appear successful | Linux sends `0` and also interprets `0` in byte 4 as `balanced`. Hardware mode was unmeasured in this test. |
| Fn+K leaves sysfs unchanged | AML changes `STNM` through event `0x16`. The event GUID was bound to `redmi-wmi`, which emits `KEY_PERFORMANCE` and the raw four-byte `MSC_SCAN`. All 12 GET `0x08` buffers were identical, so a `platform_profile` notification alone would leave the reading unchanged. |

`ADP1._PSR` reads the `ACIN` bit under `ECMT` to report external power. Nearby EC field `ADPW` plays no role in `ADP1._PSR` in the saved AML and reveals nothing about SMI function `0x13`. The `UCSI online=0` snapshot neither overrides `ADP1` nor establishes adapter capabilities. [Driver check](driver/bitland-mifs-wmi.c#L223) · [`_PSR` method](acpi/dsl/dsdt.dsl#L28661).

## Upstream comparison

| Change | Relevance to TM2121 |
| --- | --- |
| Armin Wolf, `23cc56f6dea6` and `4cfc3631d4ca` | Validate MIFS status and skip the adapter-type check on an explicit unsupported-function response. `v7.4-rc6` includes these changes but reads status at the start and still requires `2` on successful type queries. Fedora 7.3.8 lacks both changes. [Series](https://lore-kernel.gnuweeb.org/platform-driver-x86/20260904224516.8893-2-W_Armin%40gmx.de/T/) · [v7.4-rc6 source](https://github.com/torvalds/linux/blob/v7.4-rc6/drivers/platform/x86/bitland-mifs-wmi.c) |
| Mingyou Chen, `redmi-wmi` and Bitland merger, v16 | Shared event handler and DMI infrastructure for response layouts, profile tables and `skip_ac_type_check`. The maintainer queued table commit `3cddbd1576983` in `review-ilpo-next`. A suitable basis for proposing TM2121 support. [Series and status](https://lore-kernel.gnuweeb.org/platform-driver-x86/179448961623.10339.11053227356950196430.b4-ty%40b4/T/) |
| TIMI Redmi Book Pro 14 2022 `TM2107`, v4 | Measurements place GET in `OutData[2]` with trailing status and codes `2/1/0` for low-power/balanced/performance. The patch skips the adapter-type query while retaining the external power check. The maintainer cited `0853bc44d92b` in `review-ilpo-next`. Matching MOF layouts cannot establish TM2121 codes. [Patch and status](https://lore-kernel.gnuweeb.org/platform-driver-x86/179510419645.21358.2342589352287102745.b4-ty%40b4/T/) · [TM2107 measurements](https://lkml.iu.edu/hypermail/linux/kernel/2609.3/08179.html) |
| TIMI Redmi G 2022 `TM2135` | Codes `2/1/3` for low-power/balanced/performance. Its DMI quirk skips adapter-type queries. Switching and event `0x16` were verified. The maintainer accepted v1 and resolved a TM2424 conflict. This is the closest event-code example. TM2121 MIFS layout still needs independent verification. [Patch v1](https://lore-kernel.gnuweeb.org/platform-driver-x86/20261106143114.95008-1-7z0423arsenova%40proton.me/T/) · [Tests and v2 reply](https://lore-kernel.gnuweeb.org/platform-driver-x86/4ab5da2a-6e4a-4574-9236-2a5ec43a13da%40linux.intel.com/T/) |
| Xiaomi Book Pro 14 `TM2424`, v5 | Low-power uses `2` and `0x0A` for GET, balanced uses `9`, performance uses `4` on AC and `3` on battery. Event `0x28` cycles modes and `0x16` reports changes. TM2121 AML already cycles on `0x16`. [Patches and status](https://lore-kernel.gnuweeb.org/platform-driver-x86/20261111170406.1634428-5-chris%40miget.com/T/) |
| Xiaomi Redmi Book Pro 16 2024 `TM2309` and Pro 14 2024 `TM2307` | Both share OEM Table ID `XMCC1806` with TM2121. Their firmware analysis links `WMAA` to `QFAN` with codes `2/1/3/4` for low-power/balanced/performance/max-power. Balanced accepts zero on read and uses `1` on write. The reviewed linux-next snapshot includes TM2309 and lacks TM2307. The shared table ID helps locate code. Each board needs its own `WMAA` verification. [TM2309 v2 and status](https://lore-kernel.gnuweeb.org/platform-driver-x86/20261125223322.3720-1-martiya.ar%40gmail.com/T/) · [TM2309 analysis](https://lists.openwall.net/linux-kernel/2026/09/30/147) · [TM2307 proposal](https://lists.openwall.net/linux-kernel/2026/11/28/271) |

We checked `bitland-mifs-wmi.c` at commit `15908e5a31434d8e401f705a065ad534c8a6b22a` in `next-20261209`. It includes DMI entries for `TM2107`, `TM2135`, `TM2309` and `TM2424`, a trailing-status decoder and a `0x16` handler that notifies the profile class. This snapshot, `v7.4-rc6` and the Fedora 7.3.8 source all lack a `TM2121` entry. [linux-next tag](https://kernel.googlesource.com/pub/scm/linux/kernel/git/next/linux-next.git/+/refs/tags/next-20261209) · [Reviewed linux-next source](https://kernel.googlesource.com/pub/scm/linux/kernel/git/next/linux-next.git/+/15908e5a31434d8e401f705a065ad534c8a6b22a/drivers/platform/x86/bitland-mifs-wmi.c).

## TM2121 diagnostic module

We compared the Fedora SRPM source with the `next-20261209` file (SHA-256 `f4b39defb3af331764b75092fffdd528625850f487ac4d0d6b610b6c310666f6`). Fedora uses a single payload layout and `wmidev_invoke_procedure()` for SET. In linux-next, `bitland_mifs_wmi_call()` normalizes both layouts, validates status and function echo for GET and SET and accepts a zero echo on SET. The exact TM2107 DMI match `TIMI` / `Redmi Book Pro 14 2022` / `TM2107` selects `ReturnCode` at bytes `30–31` and data starting at `2`. TM2135 matches `TIMI` and board `TM2135` and uses the generic layout with status at `0–1` and data from `4`. Both skip adapter-type queries and retain the external power check for performance. [Reviewed linux-next source](https://kernel.googlesource.com/pub/scm/linux/kernel/git/next/linux-next.git/+/15908e5a31434d8e401f705a065ad534c8a6b22a/drivers/platform/x86/bitland-mifs-wmi.c).

The [diagnostic patch](patches/0001-bitland-mifs-wmi-tm2121-diagnostics.patch) preserves Fedora’s call arguments, profile table, SET, adapter check and error codes. It logs existing GET `0x08` and `0x13` calls. Each successful call produces one line with 32 input and 32 output bytes. Transport failures log input, error code and missing output buffer. The patch adds no TM2121-specific layout.

`make -C driver W=1` built `driver/build/bitland-mifs-wmi-tm2121-diag.ko` with `vermagic` matching kernel `7.3.8-300.fc45.x86_64`. Generated files stay in `driver/build/` and the Fedora source stays intact. The separately named diagnostic driver binds to the control GUID only with explicit `driver_override` and exact DMI. The event GUID retains stock `redmi-wmi`. Missing `vmlinux` caused the build to skip BTF. This step only built the module, without installation or loading. [Testing, rollback and Windows measurements](TESTING.md).

Reading the profile after Fn+K or plugging in AC triggers GET `0x08`. The stock driver issues GET `0x13` only before writing a performance profile when the kernel already sees external power. This path cannot capture `0x13` on battery.

### Preparing the hardware test

We checked buffer size and ownership, short and missing responses, WMI unbinding and devres cleanup. The log now includes PID to correlate GET with manual tests. Compile-time checks cover both 32-byte layouts. The rebuilt module’s `vermagic` matched again. The retained LED code may turn off the keyboard backlight on unbind.

The [preflight](scripts/preflight), [bind](scripts/bind), [capture](scripts/capture) and [rollback](scripts/rollback) scripts save a session log, full kernel log, MIFS lines and a response table under `logs/`. We tested rollback by simulating failures during service shutdown, after writing the override, after unbinding the stock driver and after binding the diagnostic driver. A changed response would trigger a controlled workload with RAPL CPU package measurements. The [hardware test procedure](TESTING.md) specifies timing, command coordination and permissions.

### GET `0x08` hardware measurements

We collected 12 samples on the OEM charger, on battery and after reconnecting AC. Each state included a baseline GET and a GET after each of three Fn+K presses. `ADP1` showed `1 → 0 → 1`. All responses had transport `ret=0`, length 32 and identical contents across all 32 bytes. Nine `KEY_PERFORMANCE` events triggered reads without identifying the resulting mode. [All responses and RAPL](logs/tm2121-20261211T134451.648793Z-35cvofq6/responses.md) · [Full kernel log](logs/tm2121-20261211T134451.648793Z-35cvofq6/kernel.log).

| Offset | Value | Interpretation |
| --- | --- | --- |
| `0–1` | `00 08` | Little-endian function echo `0x0800`. The TM2135 layout would read it as status and fail the `0x8000` check |
| `2` | `00` | First data byte on TM2107. Constant across TM2121 samples |
| `4` | `00` | Fedora 7.3.8 treats this as the mode and reports `balanced` throughout |
| `30–31` | `00 80` | Little-endian `0x8000`, consistent with the trailing MOF `ReturnCode` and linux-next success value |

The measured GET `0x08` supports trailing status. All other payload bytes, including `2` and `4`, were zero, leaving the OEM mode offset and codes unknown. Event branch `0x16` returns the new `STNM` in `EVBU[2]`. `redmi-wmi` maps several event values to the same `KEY_PERFORMANCE`. This GET capture cannot establish agreement with `STNM`.

Passive two-second RAPL CPU package windows measured `7.565–16.070 W` with identical responses. We cannot associate these readings with specific codes. GET never changed, so the planned comparative load test did not run. We verified stock WMI bindings, empty overrides and restoration of active TuneD and tuned-ppd services. [Rollback verification](logs/tm2121-20261211T134451.648793Z-35cvofq6/restored.json).

### GET `0x13` hardware test

With the OEM adapter connected, `ADP1/online=1` and TuneD and tuned-ppd stopped, input `00 fa 00 13` followed by 28 zeros produced two identical 32-byte responses with transport `ret=0`. Bytes `0–1` echoed `00 13`. Bytes `2–29`, including `2` and `4`, were zero. The final `00 fa` decodes as `0xfa00` under trailing status. This matches the GET opcode and differs from linux-next values `0x8000` and `0xe000`. The response alone establishes neither a firmware error meaning for `0xfa00` nor USB-C adapter detection. [Buffers](logs/tm2121-20261211T135235.099037Z-98r40zqo/responses.md) · [MIFS log](logs/tm2121-20261211T135235.099037Z-98r40zqo/mifs.log).

Issuing GET `0x13` shows that the external power check passed. After receiving the buffer, Fedora compared byte `4` (`0x00`) with the required barrel connector value `0x02` and returned `EOPNOTSUPP` before profile SET. This explains rejection of `balanced-performance` in this test. The same response would reject `performance` on the same path. These data cannot justify removing the check globally. A future quirk needs verified MIFS modes and OEM conditions for enabling performance. [Fedora check](driver/bitland-mifs-wmi.c#L223).

A buffered Python write retried the system call on close after `EOPNOTSUPP`. Both GETs from the same PID appear in the log. The uniqueness check stopped the script before the final diagnostic GET `0x08` and rollback ran. We reproduced the duplicate offline with `EOPNOTSUPP` and changed the helper to direct `os.write()`. After rollback, the stock interface again showed `balanced`. We confirmed both bindings and services. [Original kernel log](logs/tm2121-20261211T135235.099037Z-98r40zqo/kernel.log) · [Rollback verification](logs/tm2121-20261211T135235.099037Z-98r40zqo/restored.json).

## TM2121 support architecture

The hardware read path uses `\_SB.PC00.LPCB.H_EC.FUNR(0x16)`. The diagnostic module checks DMI and DSDT and exposes current `STNM` through a read-only attribute. The separate `HQWI.SetPerformanceMode` interface is a candidate for SET. Suitability for `platform_profile` depends on validating `FUNR`, power and `MITE` checks, and GPU behavior equivalent to Fn+K. [Architecture and limitations](FEDORA.md#архитектура-platform_profile).

Hardware GET validation is complete. We verified all three modes on AC and battery, after `s2idle` and after full shutdown. A Fedora 45 cold boot on `7.3.8-300.fc45.x86_64` showed `STNM=0x03`, `MITE=0x01`, ADP1 online and RAPL MMIO 52/64/140 W. A separate test also showed `MITE=0x01` with `ADP1=0` when Fn+K selected Turbo. [GET report](logs/tm2121-profiles-20261211/summary.md).

An early passive test loaded HQWI without `allow_set`. The target WMI device exposed `ecav` and lacked `set_mode`. The deferred SET test is limited to Silent → Balanced on the OEM charger. Assessing SET requires comparing steady-state CPU and GPU parameters and NVPCF and WMI notifications against a control Fn+K run. [Comparison procedure](TESTING.md#сравнение-hqwi-set-и-fnk).

### Earlier KDE OSD design without GET/SET

After FUNR validation, the [native Plasma OSD](#hardware-profile-indicator-for-plasma) became the preferred approach. The following design documents earlier `redmi-wmi` measurements.

TM2121 firmware already switches modes on Fn+K. Before a reliable read interface was available, the proposed **last-event indicator** would leave `platform_profile` and mode switching to existing components.

1. At startup require exact TIMI / TM2121 DMI and the `redmi-wmi` input device from event GUID `46C93E13-EE9B-4262-8488-563BCA757FEF`. Verify device origin as in [CPU diagnostics](scripts/cpu-profiles.py) instead of relying on `/dev/input/eventN` numbering. Read without `EVIOCGRAB` so Plasma and other consumers still receive the key.
2. Accept only `EV_MSC / MSC_SCAN` from that device. Convert to `uint32`, check low bytes `01 16` and match the full values `01 16 01 00` → Balanced, `01 16 02 00` → Silent and `01 16 03 00` → Turbo. `KEY_PERFORMANCE` without `MSC_SCAN` cannot distinguish modes. Ignore unknown codes.
3. Separate a minimal collector from the GUI. Avoid adding the user to the broad `input` group. If access is insufficient, grant only the dedicated collector access to this device. Send a typed D-Bus message with code and time to the KDE user service in the active local session. Never forward raw events from other keys or devices. The KDE service displays localized notifications via `org.freedesktop.Notifications` and may replace its previous notification during rapid switching.
4. At startup, hotplug, resume or `SYN_DROPPED`, treat state as unknown until the next verified event. Label it “last Fn+K mode” because changes outside the observed stream may go unnoticed. Avoid WMI SET, EC access, sysfs writes and interference with TuneD.

Independent OSD tests can cover three known modes, unknown codes, stream loss and resume. To remove this design, stop the user service and remove the collector and its narrow access rule. Kernel modules and power settings stay unchanged.

## NVIDIA Dynamic Boost

Dynamic Boost research is paused. Existing measurements cover the current hardware profile work.

In SSDT16, `\_SB.NPCF._DSM` checks the UUID and `PEGP.NPCS`. The `NPCF` handler accepts revision `0x0200`. Subfunction 2 builds a response with `PC02 = DBAC | (DBDC << 1)` and populates `TPPA` and `TPPD` from `ATPP` and `DTPP` when `NIGS == 0`. Initialization sets `ATPP = 0x78` or `0xA0` according to `PDFG`. `DTPP` stays zero. DSDT `_Q24` adjusts `DBAC`, `DBDC` and `ACBT` according to `STNM`, then sends `Notify(0xC0)` to `PEGP` and `NPCF`. The saved AML contains no `NVST` name. [Subfunction 2](acpi/dsl/ssdt16.dsl#L868) · [`_Q24` handler](acpi/dsl/dsdt.dsl#L28459).

Comparison with afterallspace showed identical DSDT and all 28 SSDTs byte for byte despite different NVIDIA vBIOS versions. Analysis of NVIDIA Open `620.85.02` links PRH messages to TGPU/PPMD counter availability. Local logs confirm `nvidia-powerd` DC initialization errors. [NVPCF and log analysis](FEDORA.md#ssdt16-и-nvidia-dynamic-boost).

After stock Fn+K switching, the same glmark2 scene measured **18.02 / 37.87 / 37.84 W** and **74 / 195 / 194 FPS** in Silent / Balanced / Turbo respectively. In Turbo, the driver-reported ceiling rose to 55 W and `SW Power Cap` stopped triggering during the test. [Full table, raw data and Windows comparison](logs/tm2121-rtx2050-20261211T184835Z-hwyske9d/summary.md).
