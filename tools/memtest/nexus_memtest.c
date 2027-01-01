// SPDX-License-Identifier: GPL-2.0
/* Temporary test: request CPU-to-memory bandwidth; gone again on unload. */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/interconnect.h>
#include <linux/mutex.h>
#include "ov.h"

static DEFINE_MUTEX(lock);
static struct icc_path *path;
static unsigned int kbps;
static int ovcs;

static int kbps_set(const char *val, const struct kernel_param *kp)
{
	unsigned int v;
	int ret = kstrtouint(val, 0, &v);

	if (ret)
		return ret;
	if (v > 12784000) /* highest step listed for this chip */
		return -ERANGE;
	mutex_lock(&lock);
	ret = path ? icc_set_bw(path, 0, v) : -ENODEV;
	if (!ret)
		kbps = v;
	mutex_unlock(&lock);
	return ret;
}
static const struct kernel_param_ops kbps_ops = { .set = kbps_set, .get = param_get_uint };
module_param_cb(kbps, &kbps_ops, &kbps, 0600);

static int nxm_probe(struct platform_device *pdev)
{
	struct icc_path *p = of_icc_get(&pdev->dev, NULL);

	if (IS_ERR(p))
		return dev_err_probe(&pdev->dev, PTR_ERR(p), "no path\n");
	if (!p)
		return -ENODEV;
	mutex_lock(&lock);
	path = p;
	mutex_unlock(&lock);
	dev_info(&pdev->dev, "ready\n");
	return 0;
}
static void nxm_remove(struct platform_device *pdev)
{
	mutex_lock(&lock);
	icc_set_bw(path, 0, 0);
	icc_put(path);
	path = NULL;
	mutex_unlock(&lock);
}
static const struct of_device_id nxm_of[] = { { .compatible = "nexus,mem-test" }, { } };
static struct platform_driver nxm_driver = {
	.probe = nxm_probe, .remove = nxm_remove,
	.driver = { .name = "nexus-mem-test", .of_match_table = nxm_of, .suppress_bind_attrs = true },
};
static int __init nxm_init(void)
{
	int ret = platform_driver_register(&nxm_driver);

	if (ret)
		return ret;
	ret = of_overlay_fdt_apply(ov_dtbo, ov_dtbo_len, &ovcs, NULL);
	if (ret) {
		of_overlay_remove(&ovcs);
		platform_driver_unregister(&nxm_driver);
	}
	return ret;
}
static void __exit nxm_exit(void)
{
	of_overlay_remove(&ovcs);
	platform_driver_unregister(&nxm_driver);
}
module_init(nxm_init);
module_exit(nxm_exit);
MODULE_DESCRIPTION("Nexus-OS temporary memory bandwidth test");
MODULE_LICENSE("GPL");
