// SPDX-License-Identifier: GPL-2.0-only
#include <linux/capability.h>
#include <linux/delay.h>
#include <linux/jiffies.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/power_supply.h>
#include <linux/slab.h>
#include <linux/wmi.h>

#include "../tm2121-profile.h"

#define HQWI_GUID "657B6048-310C-4A90-A211-10A17922A0AF"
#define HQWI_SET_MODE 9

static bool allow_set;
module_param(allow_set, bool, 0400);
MODULE_PARM_DESC(allow_set, "Expose the single-attempt firmware SET attribute");

static DEFINE_MUTEX(set_lock);
static bool write_attempted;
static const char hqwi_context;

static int tm2121_ac_online(void)
{
	union power_supply_propval online;
	struct power_supply *adp1;
	int ret;

	adp1 = power_supply_get_by_name("ADP1");
	if (!adp1)
		return -ENODEV;
	if (adp1->desc->type != POWER_SUPPLY_TYPE_MAINS)
		ret = -ENODEV;
	else
		ret = power_supply_get_property(adp1, POWER_SUPPLY_PROP_ONLINE, &online);
	power_supply_put(adp1);
	if (ret)
		return ret;
	if (online.intval != 0 && online.intval != 1)
		return -EPROTO;
	return online.intval;
}

static bool hqwi_reply_matches(const struct wmi_buffer *out)
{
	static const u8 expected[] = "Set performance mode Success!";
	const struct wmi_string *reply = out->data;
	size_t i;

	if (out->length != sizeof(*reply) + sizeof(expected) * sizeof(__le16))
		return false;
	if (le16_to_cpu(reply->length) != out->length - sizeof(*reply))
		return false;
	for (i = 0; i < ARRAY_SIZE(expected); i++) {
		if (le16_to_cpu(reply->chars[i]) != expected[i])
			return false;
	}
	return true;
}

static int tm2121_confirm_stnm(u64 mode)
{
	unsigned long deadline = jiffies + msecs_to_jiffies(2000);
	unsigned int matches = 0;
	u64 stnm;
	int ret;

	do {
		ret = tm2121_read_stnm(&stnm);
		if (ret)
			return ret;
		matches = stnm == mode ? matches + 1 : 0;
		if (matches == 2)
			return 0;
		msleep(40);
	} while (time_before(jiffies, deadline));

	return -ETIMEDOUT;
}

static ssize_t set_mode_store(struct device *dev, struct device_attribute *attr,
			      const char *buf, size_t count)
{
	__le16 input[] = { cpu_to_le16(4), cpu_to_le16('1'), 0 };
	struct wmi_buffer request = { .length = sizeof(input), .data = input };
	struct wmi_buffer reply;
	u64 before, ecav;
	int online, ret, verify;
	bool reply_matches = false;

	if (!capable(CAP_SYS_ADMIN))
		return -EPERM;
	if ((count != 1 && (count != 2 || buf[1] != '\n')) || buf[0] != '1')
		return -EINVAL;

	guard(mutex)(&set_lock);
	if (write_attempted)
		return -EBUSY;

	ret = tm2121_read_stnm(&before);
	if (ret)
		return ret;
	if (before != TM2121_SILENT)
		return -EAGAIN;
	ret = tm2121_read_integer(TM2121_ECAV, NULL, &ecav);
	if (ret)
		return ret;
	if (ecav != 1)
		return -EAGAIN;
	online = tm2121_ac_online();
	if (online < 0)
		return online;
	if (!online)
		return -EAGAIN;

	write_attempted = true;
	dev_info(dev, "one HQWI SET attempt: STNM %#llx -> %d, ADP1 %d\n",
		 before, TM2121_BALANCED, online);
	ret = wmidev_invoke_method(to_wmi_device(dev), 0, HQWI_SET_MODE,
				   &request, &reply, sizeof(struct wmi_string));
	if (!ret) {
		reply_matches = hqwi_reply_matches(&reply);
		kfree(reply.data);
	}

	/* The firmware may change STNM before reporting a transport error. */
	verify = tm2121_confirm_stnm(TM2121_BALANCED);
	dev_info(dev, "HQWI transport %d, reply valid %d, FUNR confirmation %d\n",
		 ret, reply_matches, verify);
	if (ret)
		return ret;
	if (!reply_matches)
		return -EPROTO;
	if (verify)
		return verify;
	if (tm2121_ac_online() != online)
		return -EAGAIN;
	return count;
}
static DEVICE_ATTR_WO(set_mode);

static ssize_t ecav_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	u64 ecav;
	int ret;

	ret = tm2121_read_integer(TM2121_ECAV, NULL, &ecav);
	if (ret)
		return ret;
	if (ecav > 1)
		return -EPROTO;
	return sysfs_emit(buf, "0x%02llx\n", ecav);
}
static DEVICE_ATTR_RO(ecav);

static umode_t hqwi_is_visible(struct kobject *kobj, struct attribute *attr, int n)
{
	if (attr == &dev_attr_set_mode.attr && !allow_set)
		return 0;
	return attr->mode;
}

static struct attribute *tm2121_hqwi_attrs[] = {
	&dev_attr_ecav.attr,
	&dev_attr_set_mode.attr,
	NULL,
};

static const struct attribute_group tm2121_hqwi_group = {
	.attrs = tm2121_hqwi_attrs,
	.is_visible = hqwi_is_visible,
};

static int tm2121_hqwi_probe(struct wmi_device *wdev, const void *context)
{
	if (context != &hqwi_context || !tm2121_dmi_matches() ||
	    !tm2121_dsdt_matches() || !tm2121_hqwi_ssdt_matches() ||
	    wmidev_instance_count(wdev) != 1)
		return -ENODEV;
	return devm_device_add_group(&wdev->dev, &tm2121_hqwi_group);
}

static const struct wmi_device_id tm2121_hqwi_ids[] = {
	{ HQWI_GUID, &hqwi_context },
	{ }
};

static struct wmi_driver tm2121_hqwi_driver = {
	.driver = { .name = "tm2121-hqwi" },
	.id_table = tm2121_hqwi_ids,
	.probe = tm2121_hqwi_probe,
};
module_wmi_driver(tm2121_hqwi_driver);

MODULE_DESCRIPTION("Single-attempt Xiaomi TM2121 HQWI profile SET prototype");
MODULE_LICENSE("GPL");
