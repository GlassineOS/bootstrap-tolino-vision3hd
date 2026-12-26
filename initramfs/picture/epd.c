// SPDX-License-Identifier: GPL-2.0-or-later
/*
 * Test tool for one RAM-only boot: "epd check I2CDEV MILLIVOLTS" reads the
 * TPS65185 and refuses unexpected values (MILLIVOLTS is the VCOM this unit must
 * hold; there is no default), "epd state I2CDEV" only logs them, "epd draw CARD"
 * shows one picture. Never writes to the TPS65185. Built against nolibc.
 */
#include <linux/i2c.h>
#include <linux/i2c-dev.h>
#include <drm/drm.h>
#include <drm/drm_mode.h>

static int kfd = -1;

#define say(fmt, ...) do {						\
	char b_[256];							\
	int n_ = snprintf(b_, sizeof(b_), "<4>epd: " fmt "\n", ##__VA_ARGS__); \
	if (kfd >= 0)							\
		write(kfd, b_, n_);					\
	write(1, b_ + 3, n_ - 3);					\
} while (0)

/* ---- TPS65185, read only ---- */

static int rd(int fd, unsigned char reg)
{
	unsigned char val = 0;
	struct i2c_msg m[2] = {
		{ .addr = 0x68, .flags = 0, .len = 1, .buf = &reg },
		{ .addr = 0x68, .flags = I2C_M_RD, .len = 1, .buf = &val },
	};
	struct i2c_rdwr_ioctl_data x = { .msgs = m, .nmsgs = 2 };

	if (ioctl(fd, I2C_RDWR, &x) != 2)
		return -1;
	return val;
}

static int pmic(const char *dev, int enforce, int want)
{
	int fd = open(dev, O_RDWR);
	int en, vadj, v1, v2, up0, up1, dn0, dn1, pg, rev, vcom, bad = 0;

	if (fd < 0) {
		say("cannot open %s: REFUSE", dev);
		return 1;
	}
	en = rd(fd, 0x01);
	vadj = rd(fd, 0x02);
	v1 = rd(fd, 0x03);
	v2 = rd(fd, 0x04);
	up0 = rd(fd, 0x09);
	up1 = rd(fd, 0x0a);
	dn0 = rd(fd, 0x0b);
	dn1 = rd(fd, 0x0c);
	pg = rd(fd, 0x0f);
	rev = rd(fd, 0x10);
	close(fd);
	if (en < 0 || vadj < 0 || v1 < 0 || v2 < 0 || up0 < 0 || up1 < 0 ||
	    dn0 < 0 || dn1 < 0 || pg < 0 || rev < 0) {
		say("TPS65185 not readable: REFUSE");
		return 1;
	}
	vcom = (v1 | (v2 & 1) << 8) * 10;
	say("TPS65185 ENABLE=%x VADJ=%x VCOM1=%x VCOM2=%x (-%d mV)",
	    en, vadj, v1, v2, vcom);
	say("TPS65185 UPSEQ=%x,%x DWNSEQ=%x,%x PG=%x REVID=%x",
	    up0, up1, dn0, dn1, pg, rev);
	if (!enforce)
		return 0;
	if (vcom != want) {
		say("VCOM is not -%d mV", want);
		bad = 1;
	}
	if (v2 & 0xc0) {
		say("VCOM2 has ACQ or PROG set");
		bad = 1;
	}
	if (rev != 0x65) {
		say("REVID is not 0x65");
		bad = 1;
	}
	if ((vadj & 7) != 3) {
		say("VADJ is not 15 V");
		bad = 1;
	}
	if (up0 != 0xe4 || up1 != 0x55 || dn0 != 0x1e || dn1 != 0xe0) {
		say("power sequence registers differ from the expected e4,55,1e,e0");
		bad = 1;
	}
	if (pg != 0 || (en & 0x80)) {
		say("rails already on");
		bad = 1;
	}
	say("PMIC check: %s", bad ? "REFUSE" : "ok");
	return bad;
}

/* ---- picture ---- */

#define W 1448
#define H 1072

static unsigned int *fb;
static int stride;

static void rect(int x0, int y0, int x1, int y1, int grey)
{
	int x, y;

	for (y = y0; y < y1; y++)
		for (x = x0; x < x1; x++)
			fb[y * stride + x] = grey * 0x010101u;
}

static void picture(void)
{
	int i, y;

	rect(0, 0, W, H, 255);
	/* border */
	rect(0, 0, W, 12, 0);
	rect(0, H - 12, W, H, 0);
	rect(0, 0, 12, H, 0);
	rect(W - 12, 0, W, H, 0);
	/* arrow pointing at row 0 */
	for (y = 0; y < 180; y++)
		rect(W / 2 - y, 50 + y, W / 2 + y + 1, 51 + y, 0);
	rect(W / 2 - 60, 230, W / 2 + 60, 390, 0);
	/* one square, top left only: shows mirroring */
	rect(50, 50, 210, 210, 0);
	/* 16 grey steps, black on the left */
	rect(44, 446, W - 44, 450, 0);
	for (i = 0; i < 16; i++)
		rect(44 + i * 85, 450, 44 + (i + 1) * 85, 690, i * 17);
	rect(44, 690, W - 44, 694, 0);
	/* blocks */
	rect(100, 780, 420, 1000, 0);
	rect(564, 780, 884, 1000, 85);
	rect(1028, 780, 1348, 1000, 170);
}

#define IO(req, arg) do {						\
	if (ioctl(fd, req, arg) < 0) {					\
		say(#req " failed, errno %d", errno);			\
		return 1;						\
	}								\
} while (0)

static int draw(const char *card)
{
	int fd = open(card, O_RDWR);
	char name[32] = { 0 };
	struct drm_version ver = { .name = name, .name_len = sizeof(name) - 1 };
	struct drm_mode_card_res res = { 0 };
	struct drm_mode_get_connector con = { 0 };
	static struct drm_mode_modeinfo modes[8], mode;
	static uint32_t crtcs[4], conns[4], encs[4], fbs[4];
	struct drm_mode_create_dumb dumb = { .width = W, .height = H, .bpp = 32 };
	struct drm_mode_fb_cmd add = { 0 };
	struct drm_mode_map_dumb map = { 0 };
	struct drm_mode_crtc crtc = { 0 };
	struct drm_mode_fb_dirty_cmd dirty = { 0 };
	struct drm_clip_rect clip = { 0, 0, W, H };
	uint32_t conn;

	if (fd < 0) {
		say("cannot open %s", card);
		return 1;
	}
	IO(DRM_IOCTL_VERSION, &ver);
	if (strcmp(name, "mxc_epdc")) {
		say("driver is %s, not mxc_epdc: REFUSE", name);
		return 1;
	}
	IO(DRM_IOCTL_MODE_GETRESOURCES, &res);
	if (res.count_crtcs != 1 || res.count_connectors != 1 ||
	    res.count_encoders > 4 || res.count_fbs > 4) {
		say("unexpected resources");
		return 1;
	}
	res.crtc_id_ptr = (uintptr_t)crtcs;
	res.connector_id_ptr = (uintptr_t)conns;
	res.encoder_id_ptr = (uintptr_t)encs;
	res.fb_id_ptr = (uintptr_t)fbs;
	IO(DRM_IOCTL_MODE_GETRESOURCES, &res);
	conn = conns[0];
	con.connector_id = conn;
	IO(DRM_IOCTL_MODE_GETCONNECTOR, &con);
	if (con.count_modes != 1) {
		say("expected one mode, got %d", con.count_modes);
		return 1;
	}
	memset(&con, 0, sizeof(con));
	con.connector_id = conn;
	con.count_modes = 1;
	con.modes_ptr = (uintptr_t)modes;
	IO(DRM_IOCTL_MODE_GETCONNECTOR, &con);
	mode = modes[0];
	say("mode %dx%d clock %d kHz h %d %d %d v %d %d %d",
	    mode.hdisplay, mode.vdisplay, mode.clock, mode.hsync_start,
	    mode.hsync_end, mode.htotal, mode.vsync_start, mode.vsync_end,
	    mode.vtotal);
	if (mode.hdisplay != W || mode.vdisplay != H || mode.clock != 80000 ||
	    mode.hsync_start != W + 16 || mode.hsync_end != W + 44 ||
	    mode.htotal != W + 146 || mode.vsync_start != H + 4 ||
	    mode.vsync_end != H + 6 || mode.vtotal != H + 10) {
		say("unexpected mode: REFUSE");
		return 1;
	}
	IO(DRM_IOCTL_MODE_CREATE_DUMB, &dumb);
	add.width = W;
	add.height = H;
	add.pitch = dumb.pitch;
	add.bpp = 32;
	add.depth = 24;
	add.handle = dumb.handle;
	IO(DRM_IOCTL_MODE_ADDFB, &add);
	map.handle = dumb.handle;
	IO(DRM_IOCTL_MODE_MAP_DUMB, &map);
	fb = mmap(0, dumb.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, map.offset);
	if (fb == MAP_FAILED) {
		say("mmap failed, errno %d", errno);
		return 1;
	}
	stride = dumb.pitch / 4;
	rect(0, 0, W, H, 255);

	say("step 1: set mode (clears the panel to white)");
	crtc.crtc_id = crtcs[0];
	crtc.fb_id = add.fb_id;
	crtc.set_connectors_ptr = (uintptr_t)&conn;
	crtc.count_connectors = 1;
	crtc.mode = mode;
	crtc.mode_valid = 1;
	IO(DRM_IOCTL_MODE_SETCRTC, &crtc);
	sleep(8);

	say("step 2: draw and send as damage");
	picture();
	dirty.fb_id = add.fb_id;
	dirty.clips_ptr = (uintptr_t)&clip;
	dirty.num_clips = 1;
	IO(DRM_IOCTL_MODE_DIRTYFB, &dirty);
	/* no completion event: disabling also waits for pending updates */
	sleep(8);

	say("step 3: disable the output");
	memset(&crtc, 0, sizeof(crtc));
	crtc.crtc_id = crtcs[0];
	IO(DRM_IOCTL_MODE_SETCRTC, &crtc);
	sleep(10);
	say("step 4: done");
	close(fd);
	return 0;
}

/* digits only; 0 for anything else */
static int millivolts(const char *s)
{
	int v = 0;

	while (*s >= '0' && *s <= '9' && v <= 5000)
		v = v * 10 + (*s++ - '0');
	return !*s && v >= 500 && v <= 5000 ? v : 0;
}

int main(int argc, char **argv)
{
	kfd = open("/dev/kmsg", O_WRONLY);
	if (argc == 4 && !strcmp(argv[1], "check")) {
		if (!millivolts(argv[3])) {
			say("no usable VCOM given: REFUSE");
			return 2;
		}
		return pmic(argv[2], 1, millivolts(argv[3]));
	}
	if (argc == 3 && !strcmp(argv[1], "state"))
		return pmic(argv[2], 0, 0);
	if (argc == 3 && !strcmp(argv[1], "draw"))
		return draw(argv[2]);
	say("usage: epd check I2CDEV MILLIVOLTS, epd state I2CDEV, epd draw CARD");
	return 2;
}
