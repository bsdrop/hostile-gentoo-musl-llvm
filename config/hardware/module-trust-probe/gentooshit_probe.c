// SPDX-License-Identifier: GPL-2.0-only
/* Disposable load probe for the external module signing trust path. */
#include <linux/init.h>
#include <linux/module.h>

static int __init gentooshit_probe_init(void)
{
	pr_info("gentooshit_probe: loaded\n");
	return 0;
}

static void __exit gentooshit_probe_exit(void)
{
	pr_info("gentooshit_probe: unloaded\n");
}

module_init(gentooshit_probe_init);
module_exit(gentooshit_probe_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Disposable external module signature probe");
