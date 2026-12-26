# SPDX-License-Identifier: GPL-2.0-or-later
.PHONY: check

# Host tests with simulated input. No device, no network.
# The QEMU run is separate: test/qemu-first KERNEL_IMAGE
check:
	PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s test -v
