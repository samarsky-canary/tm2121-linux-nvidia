# Xiaomi Book Pro 16 2022 — Linux hardware support

## Communication
- Communicate in Russian.
- Explain technical decisions.
- Verify assumptions against kernel source code and ACPI tables.
- Maintain documentation of findings.

## Hardware
- Manufacturer: TIMI
- Product: Xiaomi Book Pro 16 2022
- SKU: TM2121-40435
- Board: TM2121
- Board revision: V54N1
- BIOS: XMAAD6B0P1717
- BIOS date: 2022-12-13
- CPU: Intel Core i7-1260P
- GPU: Intel Iris Xe + NVIDIA RTX 2050 GA107M
- RAM: 16 GB
- Display: 4K OLED
- Touchpad: Goodix GXTP7863 (27C6:01E0)
- Windows dual boot is available for comparison.

## Software
- Fedora 45 KDE Plasma
- Kernel: 7.3.8-300.fc45.x86_64
- KDE Plasma: 6.8.4
- NVIDIA Open Kernel Module: 620.85.02
- Secure Boot: disabled
- SELinux: enforcing
- TuneD + tuned-ppd
- Kernel development headers installed.

## Problem 1: Platform profiles

The bitland_mifs_wmi kernel driver exposes:

- low-power
- balanced
- balanced-performance
- performance

Actual behavior:

- low-power: write succeeds, readback remains balanced.
- balanced: works.
- balanced-performance: EOPNOTSUPP.
- performance: EOPNOTSUPP.
- Fn+K does not change the reported profile.
- Stopping tuned and tuned-ppd does not resolve the issue.
- No module parameters are exposed.
- AC adapter ADP1 reports online=1.
- UCSI source reports online=0.

Investigate the bitland-mifs-wmi driver and upstream patches concerning TM2107 and USB-C adapter detection.

Do not assume TM2107 WMI codes are identical to TM2121.

## Problem 2: NVIDIA Dynamic Boost

NVIDIA reports:

- Notebook Dynamic Boost: Supported
- Runtime D3: Enabled (fine-grained)
- Video Memory: Off
- S0ix platform support: Supported
- S0ix status: Disabled
- Default GPU ceiling power: 40 W

Kernel errors:

- NV_ERR_INVALID_DATA (0x00000025)
- PlatformRequestHandler failed to get target temp from SBIOS
- PlatformRequestHandler failed to get platform power mode from SBIOS

nvidia-powerd errors:

- DC power limits table is not supported
- Failed to get SysPwrLimitGetInfo
- SBIOS requested disabling Dynamic Boost DC controller
- JpacCore::startUp() failed
- JPAC is not created/already destroyed

vkmark test:
- GPU utilization: 88–98%
- GPU clock: approximately 1700 MHz
- GPU temperature: 47–48 C
- Power draw: approximately 13 W
- No SW Power Cap or thermal slowdown registered.
- Reliability clock event active.

Actual GPU power limitation is not yet proven. Compare equivalent workloads with Windows before applying ACPI overrides.

Research reference:
https://github.com/afterallspace/dotfiles

## CPU diagnostics

stress-ng test:
- CPU utilization: 99.77%
- Package power: approximately 40 W
- Average frequency: approximately 3 GHz
- Temperature: 70–72 C
- No core thermal throttling observed.

RAPL limits:
- PL1: 52 W
- PL2: 64 W
- PL4: 140 W

Windows Xiaomi OSD observed power profiles:
- Silent: 16 W
- Balanced: 35 W
- Performance: 38–42 W

## ACPI investigation

ACPI tables were extracted successfully.

Combined disassembly using iasl -da failed with AE_ALREADY_EXISTS.

Disassemble DSDT and SSDT files individually, resolve external references as needed.

DSDT OEM Table ID: XMCC2121.

Relevant areas:
- Xiaomi WMI / MIFS
- WMI profile response format
- AC adapter type detection
- NVIDIA NVPCF
- NPCF, NVST, ATPP, DTPP
- EC interactions

## Objectives

1. Obtain the exact Fedora kernel driver source.
2. Compare with upstream patches.
3. Analyze local ACPI tables.
4. Identify correct WMI response structure.
5. Develop a minimal TM2121-specific driver quirk.
6. Build a standalone test module.
7. Validate switching hardware profiles.
8. Investigate NVIDIA Dynamic Boost separately.
9. Document changes and rollback procedures.

## Safety rules

- Never modify BIOS or flash firmware.
- Never execute arbitrary EC writes.
- Never disable thermal protection.
- Never increase hardware power limits beyond validated OEM values.
- Never execute sudo commands without explicit approval.
- Never replace the original Fedora kernel module without approval.
- Never modify GRUB or initramfs without approval.
- Preserve rollback options.
- Do not upload ACPI MSDM tables, Windows activation keys, credentials or other sensitive information.
- Prefer read-only diagnostics before making changes.
- Keep experimental changes isolated and tracked by Git.
- Do not blindly execute third-party installation scripts.
