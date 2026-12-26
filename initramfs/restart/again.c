// SPDX-License-Identifier: GPL-2.0-or-later
/*
 * What the restart test needs beyond busybox. Built against nolibc.
 *   again REASON           restart through the kernel, with a reason for the bootloader
 *   again peek32|peek16 ADDR          read a register
 *   again poke32|poke16 ADDR VALUE    write a register
 *   again i2c /dev/i2c-N ADDR REG     read a byte from a chip
 */
#include <linux/i2c.h>
#include <linux/i2c-dev.h>
#include <linux/reboot.h>
#include <sys/ioctl.h>
#include <sys/mman.h>

static unsigned long num(const char *s)
{
	return strtoul(s, NULL, 0);
}

static int reg(int argc, char **argv)
{
	unsigned long addr = num(argv[2]);
	int narrow = !strcmp(argv[1] + 4, "16");
	int fd = open("/dev/mem", O_RDWR | O_SYNC);
	volatile char *p;

	if (fd < 0)
		return 3;
	p = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, addr & ~4095UL);
	if (p == MAP_FAILED)
		return 4;
	p += addr & 4095;
	if (argc == 4 && narrow)
		*(volatile unsigned short *)p = num(argv[3]);
	else if (argc == 4)
		*(volatile unsigned int *)p = num(argv[3]);
	else
		printf("0x%x\n", narrow ? *(volatile unsigned short *)p : *(volatile unsigned int *)p);
	return 0;
}

static int i2c(char **argv)
{
	union i2c_smbus_data data;
	struct i2c_smbus_ioctl_data args = {
		.read_write = I2C_SMBUS_READ, .command = num(argv[4]),
		.size = I2C_SMBUS_BYTE_DATA, .data = &data,
	};
	int fd = open(argv[2], O_RDWR);

	if (fd < 0 || ioctl(fd, I2C_SLAVE_FORCE, num(argv[3])) < 0 || ioctl(fd, I2C_SMBUS, &args) < 0)
		return 3;
	printf("0x%x\n", data.byte);
	return 0;
}

int main(int argc, char **argv)
{
	if (argc >= 3 && (!strncmp(argv[1], "peek", 4) || !strncmp(argv[1], "poke", 4)))
		return (argc == 4) == !strncmp(argv[1], "poke", 4) ? reg(argc, argv) : 2;
	if (argc == 5 && !strcmp(argv[1], "i2c"))
		return i2c(argv);
	if (argc != 2)
		return 2;
	_sys_reboot(LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2, LINUX_REBOOT_CMD_RESTART2, argv[1]);
	return 1;
}
