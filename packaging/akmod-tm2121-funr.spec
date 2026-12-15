Name: akmod-tm2121-funr
Version: 0.2.0
Release: 1%{?dist}
Summary: Xiaomi TM2121 hardware profile indicator for KDE Plasma
Summary(ru): Индикатор режимов Fn+K для Xiaomi Book Pro 16 2022
License: GPL-2.0-only
ExclusiveArch: x86_64
# Keep the module release unchanged for desktop-only updates.
Source0: tm2121-funr-kmod-0.1.0-1%{?dist}.src.rpm
Source1: profile_indicator.py
Source2: org.tm2121.ProfileIndicator.desktop
Source3: tm2121-funr.service
Source4: org.tm2121.ProfileIndicator.svg
Source5: profile_events.py
Requires: akmods
Requires: kmod
Requires: python3-pyside6
Requires: systemd

%description
Display Silent, Balanced or Turbo in Plasma on the Xiaomi Book Pro 16
2022 with BIOS XMAAD6B0P1717. Reboot after installation. The read-only
module builds via akmods before the graphical session starts.

%description -l ru
Показывает Silent, Balanced или Turbo в трее Plasma на Xiaomi Book Pro 16
2022 с BIOS XMAAD6B0P1717. После установки перезагрузите ноутбук.
При загрузке akmods соберёт модуль чтения аппаратного режима.

%install
install -Dm0644 %{SOURCE0} %{buildroot}/usr/src/akmods/$(basename %{SOURCE0})
ln -s $(basename %{SOURCE0}) %{buildroot}/usr/src/akmods/tm2121-funr-kmod.latest
install -Dm0755 %{SOURCE1} %{buildroot}%{_libexecdir}/tm2121/profile_indicator.py
install -Dm0644 %{SOURCE5} %{buildroot}%{_libexecdir}/tm2121/profile_events.py
mkdir -p %{buildroot}%{_bindir}
ln -s ../libexec/tm2121/profile_indicator.py %{buildroot}%{_bindir}/tm2121-indicator
install -Dm0644 %{SOURCE2} %{buildroot}%{_datadir}/applications/org.tm2121.ProfileIndicator.desktop
install -Dm0644 %{SOURCE2} %{buildroot}/etc/xdg/autostart/org.tm2121.ProfileIndicator.desktop
install -Dm0644 %{SOURCE3} %{buildroot}%{_unitdir}/tm2121-funr.service
mkdir -p %{buildroot}%{_unitdir}/multi-user.target.wants
ln -s ../tm2121-funr.service %{buildroot}%{_unitdir}/multi-user.target.wants/tm2121-funr.service

install -Dm0644 %{SOURCE4} %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/org.tm2121.ProfileIndicator.svg

%files
%{_datadir}/icons/hicolor/scalable/apps/org.tm2121.ProfileIndicator.svg
/usr/src/akmods/tm2121-funr-kmod.latest
/usr/src/akmods/tm2121-funr-kmod-*.src.rpm
%{_bindir}/tm2121-indicator
%{_libexecdir}/tm2121/
%{_datadir}/applications/org.tm2121.ProfileIndicator.desktop
/etc/xdg/autostart/org.tm2121.ProfileIndicator.desktop
%{_unitdir}/tm2121-funr.service
%{_unitdir}/multi-user.target.wants/tm2121-funr.service

%changelog
* Tue Dec 15 2026 TM2121 project - 0.2.0-1
- Watch WMI events by default and support explicit polling with --poll

* Sun Dec 13 2026 TM2121 project - 0.1.0-2
- Add Xiaomi Performance launcher names and icon

* Sun Dec 13 2026 TM2121 project - 0.1.0-1
- Initial local Fedora 45 package
