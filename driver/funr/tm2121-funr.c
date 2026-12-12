// SPDX-License-Identifier: GPL-2.0-only
#include <linux/kobject.h>
#include <linux/module.h>
#include <linux/sysfs.h>

#include "../tm2121-profile.h"

static struct kobject *funr_kobj;
static bool mite_available;

static ssize_t stnm_show(struct kobject *kobj, struct kobj_attribute *attr,
			 char *buf)
{
	u64 stnm;
	int ret;

	ret = tm2121_read_stnm(&stnm);
	if (ret)
		return ret;
	return sysfs_emit(buf, "0x%02llx\n", stnm);
}
static struct kobj_attribute stnm_attr = __ATTR_RO(stnm);

static ssize_t mite_show(struct kobject *kobj, struct kobj_attribute *attr,
			 char *buf)
{
	u64 mite;
	int ret;

	ret = tm2121_read_mite(&mite);
	if (ret)
		return ret;
	return sysfs_emit(buf, "0x%02llx\n", mite);
}
static struct kobj_attribute mite_attr = __ATTR_RO(mite);

static umode_t funr_is_visible(struct kobject *kobj, struct attribute *attr, int n)
{
	if (attr == &mite_attr.attr && !mite_available)
		return 0;
	return attr->mode;
}

static struct attribute *funr_attrs[] = {
	&stnm_attr.attr,
	&mite_attr.attr,
	NULL,
};

static const struct attribute_group funr_group = {
	.attrs = funr_attrs,
	.is_visible = funr_is_visible,
};

static int __init tm2121_funr_init(void)
{
	acpi_handle method;
	acpi_object_type type;
	int ret;

	if (!tm2121_dmi_matches())
		return -ENODEV;
	if (!tm2121_dsdt_matches()) {
		pr_warn("tm2121-funr: unsupported DSDT\n");
		return -ENODEV;
	}

	if (ACPI_FAILURE(acpi_get_handle(NULL, TM2121_FUNR, &method)) ||
	    ACPI_FAILURE(acpi_get_type(method, &type)) || type != ACPI_TYPE_METHOD)
		return -ENODEV;

	mite_available = tm2121_hqwi_ssdt_matches();
	funr_kobj = kobject_create_and_add("tm2121_funr", kernel_kobj);
	if (!funr_kobj)
		return -ENOMEM;

	ret = sysfs_create_group(funr_kobj, &funr_group);
	if (ret)
		kobject_put(funr_kobj);
	else
		pr_info("tm2121-funr: verified DSDT, MITE attribute %s\n",
			mite_available ? "enabled" : "unavailable");
	return ret;
}

static void __exit tm2121_funr_exit(void)
{
	sysfs_remove_group(funr_kobj, &funr_group);
	kobject_put(funr_kobj);
}

module_init(tm2121_funr_init);
module_exit(tm2121_funr_exit);

MODULE_DESCRIPTION("Read Xiaomi TM2121 firmware profile via FUNR");
MODULE_LICENSE("GPL");
