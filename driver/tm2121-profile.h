/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _TM2121_PROFILE_H
#define _TM2121_PROFILE_H

#include <linux/acpi.h>
#include <linux/crc32.h>
#include <linux/dmi.h>

#define TM2121_EC "\\_SB.PC00.LPCB.H_EC."
#define TM2121_FUNR TM2121_EC "FUNR"
#define TM2121_ECAV TM2121_EC "ECAV"
#define TM2121_MITE "\\MITE"

#define TM2121_BALANCED 1
#define TM2121_SILENT 2
#define TM2121_TURBO 3

static inline bool tm2121_dmi_matches(void)
{
	return !acpi_disabled && dmi_match(DMI_SYS_VENDOR, "TIMI") &&
	       dmi_match(DMI_PRODUCT_NAME, "Xiaomi Book Pro 16 2022") &&
	       dmi_match(DMI_BOARD_NAME, "TM2121") &&
	       dmi_match(DMI_BIOS_VERSION, "XMAAD6B0P1717");
}

static inline bool tm2121_table_matches(char *signature, u32 instance,
					u32 length, u32 crc)
{
	struct acpi_table_header *table;
	bool matches;

	if (ACPI_FAILURE(acpi_get_table(signature, instance, &table)))
		return false;

	matches = table->length == length &&
		  (crc32_le(~0U, (const u8 *)table, length) ^ ~0U) == crc;
	acpi_put_table(table);
	return matches;
}

static inline bool tm2121_dsdt_matches(void)
{
	return tm2121_table_matches(ACPI_SIG_DSDT, 1, 429104, 0xff4e9294U);
}

static inline bool tm2121_hqwi_ssdt_matches(void)
{
	struct acpi_table_header header;
	u32 instance;

	/* SSDT numbering in acpixtract is independent of the live instance. */
	for (instance = 1; ACPI_SUCCESS(acpi_get_table_header(ACPI_SIG_SSDT,
							     instance, &header)); instance++) {
		if (header.length == 3676 && !memcmp(header.oem_table_id, "ADL-P-M", 8))
			return tm2121_table_matches(ACPI_SIG_SSDT, instance, 3676,
						    0xb4897252U);
	}

	return false;
}

static inline int tm2121_read_integer(const char *path,
				      struct acpi_object_list *args, u64 *value)
{
	union acpi_object object = {};
	struct acpi_buffer result = { sizeof(object), &object };
	acpi_status status;

	status = acpi_evaluate_object(NULL, (acpi_string)path, args, &result);
	if (status == AE_NOT_FOUND || status == AE_NOT_EXIST)
		return -ENODEV;
	if (status == AE_NO_MEMORY)
		return -ENOMEM;
	if (status == AE_BUFFER_OVERFLOW)
		return -EPROTO;
	if (ACPI_FAILURE(status)) {
		pr_warn_ratelimited("tm2121: read %s failed: %s\n", path,
				    acpi_format_exception(status));
		return -EIO;
	}
	if (result.length != sizeof(object) || object.type != ACPI_TYPE_INTEGER)
		return -EPROTO;

	*value = object.integer.value;
	return 0;
}

static inline int tm2121_read_stnm(u64 *stnm)
{
	union acpi_object function = {
		.integer = { .type = ACPI_TYPE_INTEGER, .value = 0x16 },
	};
	struct acpi_object_list args = { .count = 1, .pointer = &function };
	int ret;

	ret = tm2121_read_integer(TM2121_FUNR, &args, stnm);
	if (ret)
		return ret;
	if (*stnm < TM2121_BALANCED || *stnm > TM2121_TURBO) {
		pr_warn_ratelimited("tm2121: unexpected STNM: %#llx\n", *stnm);
		return -EPROTO;
	}

	return 0;
}

static inline int tm2121_read_mite(u64 *mite)
{
	int ret = tm2121_read_integer(TM2121_MITE, NULL, mite);

	if (ret)
		return ret;
	return *mite <= U8_MAX ? 0 : -EPROTO;
}

#endif
