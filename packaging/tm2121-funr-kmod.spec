%global debug_package %{nil}
%{!?kernels:%global kernels %(uname -r)}
Name: tm2121-funr-kmod
Version: 0.1.0
Release: 1%{?dist}
Summary: Read-only TM2121 firmware profile module
License: GPL-2.0-only
ExclusiveArch: x86_64
Source0: tm2121-funr.c
Source1: tm2121-profile.h
Source2: Makefile

%description
Build the FUNR reader for the single kernel selected by Fedora akmods.

%package -n kmod-tm2121-funr-%{kernels}
Summary: Xiaomi TM2121 profile reader for %{kernels}
Requires: kernel-uname-r = %{kernels}
Requires: akmod-tm2121-funr
Requires(post): kmod
Requires(postun): kmod

%description -n kmod-tm2121-funr-%{kernels}
Read STNM through the firmware method on the supported board and BIOS.

%prep
mkdir funr
cp %{SOURCE0} %{SOURCE2} funr/
cp %{SOURCE1} .

%build
make -C /usr/src/kernels/%{kernels} M="$PWD/funr" W=1 modules

%check
test "$(modinfo -F vermagic funr/tm2121-funr.ko)" = "$(modinfo -k %{kernels} -F vermagic bitland_mifs_wmi)"

%install
install -Dm0644 funr/tm2121-funr.ko %{buildroot}/usr/lib/modules/%{kernels}/extra/tm2121-funr/tm2121-funr.ko

%post -n kmod-tm2121-funr-%{kernels}
/usr/bin/depmod -a %{kernels}

%postun -n kmod-tm2121-funr-%{kernels}
if test -d /usr/lib/modules/%{kernels}; then /usr/bin/depmod -a %{kernels}; fi

%files -n kmod-tm2121-funr-%{kernels}
/usr/lib/modules/%{kernels}/extra/tm2121-funr/

%changelog
* Sun Dec 13 2026 TM2121 project - 0.1.0-1
- Initial local Fedora 45 package
