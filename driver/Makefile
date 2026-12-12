ifneq ($(KERNELRELEASE),)
obj-m := bitland-mifs-wmi-tm2121-diag.o
else
KDIR ?= /lib/modules/$(shell uname -r)/build

build_dir := $(CURDIR)/build
diagnostic_source := $(build_dir)/bitland-mifs-wmi-tm2121-diag.c
diagnostic_patch := ../patches/0001-bitland-mifs-wmi-tm2121-diagnostics.patch

.PHONY: all
all: $(diagnostic_source) $(build_dir)/Makefile
	$(MAKE) -C "$(KDIR)" M="$(build_dir)" modules

$(diagnostic_source): bitland-mifs-wmi.c $(diagnostic_patch)
	mkdir -p "$(@D)"
	patch --batch --forward --fuzz=0 --output="$@.tmp" "$<" "$(diagnostic_patch)"
	mv "$@.tmp" "$@"

$(build_dir)/Makefile: Makefile
	mkdir -p "$(@D)"
	cp "$<" "$@"
endif
