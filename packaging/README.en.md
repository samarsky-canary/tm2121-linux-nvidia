# Fn+K indicator for Fedora 45 KDE

[Русский](README.md) · **English**

This local x86_64 RPM targets the Xiaomi Book Pro 16 2022, board TM2121, BIOS XMAAD6B0P1717. It requires akmods and kernel-devel matching the running kernel. Testing used a machine with Secure Boot disabled. Do not disable Secure Boot to install this package.

## Installation

1. Download the RPM and SHA256SUMS from the [release](https://github.com/samarsky-canary/tm2121-linux-nvidia/releases/tag/v0.1.0-2) into one folder. Run `sha256sum -c SHA256SUMS` there. The RPM is unsigned. For a local build, use `dist/akmod-tm2121-funr-0.1.0-2.fc45.x86_64.rpm` and calculate its checksum with `sha256sum dist/*.rpm`.
2. From Dolphin, open the RPM in Discover. Check the package name and proposed changes, then select Install and confirm. If Discover rejects the file, save the error message. Keep the system signature policy unchanged.
3. Reboot after initial installation. The first build can delay login. Sign in to Plasma, check the tray icon and press Fn+K. Compare the result with `tm2121-indicator --status`.

## System changes

The RPM installs a source RPM under `/usr/src/akmods`, the `tm2121-funr` service, a menu entry and KDE autostart for all users. During startup, akmods builds a missing kmod for the running kernel. The service runs modprobe after akmods and before graphical login. Kernel upgrades use the standard akmods mechanism. Builds require compatible headers and the Bitland module for the vermagic comparison. The module checks the model, BIOS and DSDT. Future kernel support depends on API compatibility.

In the reviewed dkms-3.4.3-2.fc45 RPM, the default `/etc/dkms/framework.conf` enables a full initramfs rebuild after a transaction. This project uses the already installed akmods 0.6.2. The indicator package does not invoke dracut or modify GRUB, TuneD or the stock Bitland module.

## Diagnostics and rollback

Run these read-only checks after reboot.

```bash
systemctl status akmods tm2121-funr --no-pager
journalctl -b -u akmods -u tm2121-funr --no-pager
rpm -qa 'kmod-tm2121-funr-*' 'akmod-tm2121-funr'
tm2121-indicator --status
```

Choose “Выход” (Exit) in the tray. To uninstall, select the package in Discover or, with approval, run `dnf remove akmod-tm2121-funr` as administrator. Review the transaction before confirming. Generated kmods depend on this package and should be removed with it. Keep akmods and NVIDIA packages. Reboot, run the RPM query above and verify that the packages and `/sys/kernel/tm2121_funr` are gone. Logs and build cache may remain under `/var/cache/akmods/tm2121-funr`.

## Build verification

From the repository root as a regular user, run `packaging/build-rpm`, then `packaging/check-rpm dist/akmod-tm2121-funr-0.1.0-2.fc45.x86_64.rpm`. Use the check script only with your own RPM because it builds the embedded sources.

On December 13, 2026 we checked RPM digests, the desktop entry, the systemd unit, an akmodsbuild rebuild for 7.3.8-300.fc45.x86_64, module name and vermagic, and module discovery with `modprobe --show-depends` in a temporary tree. DNF with `--assumeno` proposed one package without dependency downloads. On 0.1.0-1 we verified autostart after reboot, Fn+K, tray icon changes and on-screen notifications.

The DNF upgrade to 0.1.0-2 renames the KDE menu and autostart entry to Xiaomi Performance and installs an SVG in hicolor. The tray mode icons stay the same. The kmod version remains 0.1.0-1. Restart the indicator to apply the change. To revert the appearance with the previous local RPM, run `dnf downgrade ./dist/akmod-tm2121-funr-0.1.0-1.fc45.x86_64.rpm` as administrator and restart the indicator. Kernel upgrades and uninstallation remain untested.
