// SPDX-License-Identifier: GPL-2.0-or-later
/*
 * Test tool for one RAM-only boot: "epd check I2CDEV MILLIVOLTS" reads the
 * TPS65185 and refuses unexpected values (MILLIVOLTS is the VCOM this unit must
 * hold; there is no default), "epd state I2CDEV" only logs them, "epd draw CARD"
 * shows one picture, "epd refresh CARD" measures single updates in several modes
 * (GlassineOS/linux include/uapi/drm/mxc_epdc_drm.h), "epd motion CARD" moves a page
 * in several ways, to compare by eye. Never writes to the TPS65185. Built against nolibc.
 */
#include <linux/i2c.h>
#include <linux/i2c-dev.h>
#include <drm/drm.h>
#include <drm/drm_mode.h>
#include <drm/mxc_epdc_drm.h>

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

static int fd = -1;
static struct drm_mode_crtc crtc;
static uint32_t conn, fb_id;

/* the panel's pipe, set to a white buffer */
static int start(const char *card)
{
	char name[32] = { 0 };
	struct drm_version ver = { .name = name, .name_len = sizeof(name) - 1 };
	struct drm_mode_card_res res = { 0 };
	struct drm_mode_get_connector con = { 0 };
	static struct drm_mode_modeinfo modes[8], mode;
	static uint32_t crtcs[4], conns[4], encs[4], fbs[4];
	struct drm_mode_create_dumb dumb = { .width = W, .height = H, .bpp = 32 };
	struct drm_mode_fb_cmd add = { 0 };
	struct drm_mode_map_dumb map = { 0 };

	fd = open(card, O_RDWR);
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
	fb_id = add.fb_id;
	crtc.fb_id = fb_id;
	crtc.set_connectors_ptr = (uintptr_t)&conn;
	crtc.count_connectors = 1;
	crtc.mode = mode;
	crtc.mode_valid = 1;
	IO(DRM_IOCTL_MODE_SETCRTC, &crtc);
	sleep(8);
	return 0;
}

static int stop(void)
{
	uint32_t id = crtc.crtc_id;

	memset(&crtc, 0, sizeof(crtc));
	crtc.crtc_id = id;
	IO(DRM_IOCTL_MODE_SETCRTC, &crtc);
	return 0;
}

static int draw(const char *card)
{
	struct drm_mode_fb_dirty_cmd dirty = { 0 };
	struct drm_clip_rect clip = { 0, 0, W, H };

	if (start(card))
		return 1;
	say("step 2: draw and send as damage");
	picture();
	dirty.fb_id = fb_id;
	dirty.clips_ptr = (uintptr_t)&clip;
	dirty.num_clips = 1;
	IO(DRM_IOCTL_MODE_DIRTYFB, &dirty);
	/* no completion event: disabling also waits for pending updates */
	sleep(8);

	say("step 3: disable the output");
	if (stop())
		return 1;
	sleep(10);
	say("step 4: done");
	close(fd);
	return 0;
}

/* ---- single updates ---- */

#define GC16 q.waveform_gc16
#define DU q.waveform_du
#define AUTO DRM_MXC_EPDC_WAVEFORM_AUTO
#define PARTIAL DRM_MXC_EPDC_UPDATE_PARTIAL
#define FULL DRM_MXC_EPDC_UPDATE_FULL

static struct drm_mxc_epdc_query q;
static uint64_t cookie;
static int outstanding;
static int merged, replaced;

static uint64_t now_ns(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return (uint64_t)t.tv_sec * 1000000000u + t.tv_nsec;
}

/* read events until none is outstanding; stamp gets the last one's time */
static int drain(uint64_t *stamp)
{
	static uint64_t buf[128];
	struct drm_mxc_epdc_event_done *e;
	struct pollfd p = { .fd = fd, .events = POLLIN };
	int n, i;

	while (outstanding) {
		/* longer than the driver's own 10 s watchdog */
		if (poll(&p, 1, 15000) <= 0) {
			say("no event for 15 s, %d outstanding: STOP", outstanding);
			return 1;
		}
		n = read(fd, buf, sizeof(buf));
		if (n <= 0) {
			say("read failed, errno %d: STOP", errno);
			return 1;
		}
		for (i = 0; i < n; i += e->base.length) {
			e = (void *)((char *)buf + i);
			if (e->base.length < sizeof(e->base) ||
			    e->base.type != DRM_MXC_EPDC_EVENT_UPDATE_DONE) {
				say("unexpected event %x: STOP", e->base.type);
				return 1;
			}
			outstanding--;
			merged += !!(e->flags & DRM_MXC_EPDC_DONE_MERGED);
			replaced += !!(e->flags & DRM_MXC_EPDC_DONE_REPLACED);
			if (e->status) {
				say("update %u failed, status %d: STOP",
				    (unsigned int)e->cookie, e->status);
				return 1;
			}
			if (stamp)
				*stamp = e->timestamp_ns;
		}
	}
	return 0;
}

static int submit(int x, int y, int w, int h, uint32_t mode, uint32_t update)
{
	struct drm_mxc_epdc_submit s = {
		.cookie = ++cookie, .fb_id = fb_id, .x = x, .y = y,
		.width = w, .height = h, .waveform_mode = mode,
		.update_mode = update,
	};

	if (ioctl(fd, DRM_IOCTL_MXC_EPDC_SUBMIT, &s) < 0) {
		say("submit %u failed, errno %d: STOP", (unsigned int)cookie, errno);
		return 1;
	}
	outstanding++;
	return 0;
}

/* one update, and how long it took from the submit to the panel's end */
static int timed(const char *what, int x, int y, int w, int h,
		 uint32_t mode, uint32_t update)
{
	uint64_t t0 = now_ns(), t1 = 0;

	if (submit(x, y, w, h, mode, update) || drain(&t1))
		return 1;
	say("%s: %d ms", what, (int)((uint32_t)(t1 - t0) / 1000000u));
	return 0;
}

static int refresh(const char *card)
{
	/* waits before a square, in ms: off, discharging, around the hold's end */
	static const int gaps[] = { 6000, 1000, 1000, 700, 600, 520, 500, 480,
				    505, 300, 100 };
	int i, k, x, y;

	if (start(card))
		return 1;
	IO(DRM_IOCTL_MXC_EPDC_QUERY, &q);
	say("query: version %d, %dx%d, %d running, %d modes, temperature range %d",
	    q.version, q.width, q.height, q.max_running, q.num_waveform_modes,
	    q.temperature_index);
	say("query: init %d du %d gc4 %d gc16 %d", q.waveform_init, q.waveform_du,
	    q.waveform_gc4, q.waveform_gc16);
	if (q.version != 1 || q.width != W || q.height != H ||
	    q.num_waveform_modes < 4 || q.waveform_init != 0 ||
	    q.waveform_du != 1 || q.waveform_gc16 != 2) {
		say("unexpected answer: STOP");
		return 1;
	}

	say("part 1: the picture, clean");
	picture();
	if (timed("picture", 0, 0, W, H, GC16, PARTIAL))
		return 1;
	sleep(2);

	say("part 2: a row of squares, with pauses that switch the supplies");
	for (i = 0; i < (int)(sizeof(gaps) / sizeof(gaps[0])); i++) {
		usleep(gaps[i] * 1000);
		x = 220 + i * 40;
		rect(x, 60, x + 30, 90, 0);
		say("pause %d ms", gaps[i]);
		if (timed("square", x, 60, 30, 30, GC16, PARTIAL))
			return 1;
	}
	sleep(1);

	say("part 3: the lower half, full");
	if (timed("full", 0, H / 2, W, H / 2, GC16, FULL))
		return 1;
	sleep(1);

	/* letters: black boxes on white, one after the other */
	say("part 4: typing, fast mode");
	rect(100, 700, 1348, 770, 255);
	if (timed("clear", 100, 700, 1248, 70, GC16, PARTIAL))
		return 1;
	for (i = 0; i < 30; i++) {
		x = 110 + i * 40;
		rect(x, 710, x + 26, 760, 0);
		if (timed("letter", x, 710, 26, 50, DU, PARTIAL))
			return 1;
		usleep(60000);
	}
	say("part 5: the driver's choice");
	rect(100, 700, 1348, 770, 255);
	if (timed("auto", 100, 700, 1248, 70, AUTO, PARTIAL))
		return 1;

	/* overlapping updates: the last content must stay */
	say("part 6: many at once");
	merged = replaced = 0;
	for (k = 0; k < 60; k++) {
		x = 100 + (k * 173) % 1000;
		y = 790 + (k * 37) % 100;
		rect(x, y, x + 240, y + 100, (k * 5 % 16) * 17);
		if (submit(x, y, 240, 100, k % 3 ? GC16 : AUTO, PARTIAL))
			return 1;
		if (outstanding >= 20 && drain(0))
			return 1;
		usleep(15000);
	}
	rect(20, 780, W - 20, 1000, 255);
	rect(100, 800, 420, 980, 0);
	rect(564, 800, 884, 980, 119);
	rect(1028, 800, 1348, 980, 187);
	if (submit(20, 780, W - 40, 220, GC16, PARTIAL) || drain(0))
		return 1;
	say("many at once: %d merged, %d replaced", merged, replaced);
	sleep(6);
	if (stop())
		return 1;
	sleep(6);
	say("refresh test: all parts done");
	return 0;
}

/* ---- a moving page: today's way, two fast modes, and strips one after the other ---- */

/* the maker's file, by its frame counts: 6 drives only black <-> white, 7 four greys.
 * They have no name in the driver's answer. */
#define A2 6
#define GREY4 7

#define PERIOD 960	/* the page repeats after this many pixels: 20 lines of 48 */
#define AX 160		/* the moving area, a multiple of the strips */
#define AW 1280
#define AY 40
#define AH 992
#define STRIPS 16
#define SPEED 500	/* pixels a second, a third of the page */
#define RUN_MS 7000

static unsigned int page[2][AH][PERIOD + AW];	/* 0: grey edges, 1: black and white */

/* lines of made-up letters; they run along y, so the page moves along its height when
 * the reader is held upright */
static void make_page(void)
{
	unsigned int r = 0x2545f491;
	int l, y, i, k, x, g;

	for (y = 0; y < AH; y++)
		for (x = 0; x < PERIOD; x++)
			page[0][y][x] = 0xffffff;
	for (l = 0; l < PERIOD / 48; l++) {
		for (y = 10; y < AH - 24; y += 15) {
			r ^= r << 13; r ^= r >> 17; r ^= r << 5;
			if (!(r % 6))
				continue;	/* between words */
			for (i = 0; i < 3; i++) {
				int up = (r >> (4 + i)) & 1;	/* a stem, or a bar across */
				int at = i * 4;

				for (k = 0; k < (up ? 24 : 10); k++)
					for (g = 0; g < 4; g++) {
						int px = l * 48 + 10 + (up ? k : at * 2 + g);
						int py = y + (up ? at + g : k);

						if (g == 0 || g == 3)
							page[0][py][px] &= 0x808080;
						else
							page[0][py][px] = 0;
					}
			}
		}
	}
	for (y = 0; y < AH; y++) {
		for (x = 0; x < PERIOD; x++)
			page[1][y][x] = (page[0][y][x] & 0xff) > 128 ? 0xffffff : 0;
		for (i = 0; i < 2; i++)
			for (x = PERIOD; x < PERIOD + AW; x++)
				page[i][y][x] = page[i][y][x - PERIOD];
	}
}

/* the page, moved by off, into the columns x .. x + w of the area */
static void show_page(int bw, int off, int x, int w)
{
	int y;

	for (y = 0; y < AH; y++)
		memcpy(&fb[(AY + y) * stride + AX + x], &page[bw][y][off % PERIOD + x], w * 4);
}

static int ms_since(uint64_t t0)
{
	return (int)((uint32_t)((now_ns() - t0) >> 10) / 977u);	/* 1024 * 977 ns = 1 ms */
}

/* take the events that are there, or wait up to wait_ms for one; strips become free */
static int collect(int wait_ms, unsigned int *busy, int *done)
{
	static uint64_t buf[128];
	struct drm_mxc_epdc_event_done *e;
	struct pollfd p = { .fd = fd, .events = POLLIN };
	int n, i;

	if (poll(&p, 1, wait_ms) <= 0)
		return 0;
	n = read(fd, buf, sizeof(buf));
	for (i = 0; i < n; i += e->base.length) {
		e = (void *)((char *)buf + i);
		if (e->base.length < sizeof(e->base) ||
		    e->base.type != DRM_MXC_EPDC_EVENT_UPDATE_DONE || e->status) {
			say("bad event: STOP");
			return 1;
		}
		outstanding--;
		(*done)++;
		*busy &= ~(1u << (e->cookie % STRIPS));
	}
	return 0;
}

/* n black squares name the run; the page stands still and clean */
static int rest(int n, int off)
{
	int i;

	rect(0, 0, W, H, 255);
	for (i = 0; i < n; i++)
		rect(50, 60 + i * 90, 110, 120 + i * 90, 0);
	show_page(0, off, 0, AW);
	return timed("clean page", 0, 0, W, H, GC16, FULL);
}

static int whole(const char *what, int bw, uint32_t mode)
{
	uint64_t t0;
	int t, n = 0;

	/* the fastest mode only leaves black and white: get there first */
	if (bw) {
		show_page(1, 0, 0, AW);
		if (timed("to black and white", AX, AY, AW, AH, DU, PARTIAL))
			return 1;
	}
	t0 = now_ns();
	while ((t = ms_since(t0)) < RUN_MS) {
		show_page(bw, t * SPEED / 1000, 0, AW);
		if (submit(AX, AY, AW, AH, mode, PARTIAL) || drain(0))
			return 1;
		n++;
	}
	say("%s: %d pictures in %d ms", what, n, t);
	return 0;
}

static int strips(const char *what, uint32_t mode, int tick)
{
	unsigned int busy = 0;
	uint64_t t0;
	int t, next = 0, k = 0, n = 0, late = 0, done = 0, w = AW / STRIPS;

	show_page(1, 0, 0, AW);
	if (timed("to black and white", AX, AY, AW, AH, DU, PARTIAL))
		return 1;
	/* the strip is told by the cookie */
	cookie = (cookie / STRIPS + 1) * STRIPS;
	t0 = now_ns();
	while ((t = ms_since(t0)) < RUN_MS) {
		if (t < next) {
			if (collect(next - t, &busy, &done))
				return 1;
			continue;
		}
		if (busy & (1u << k)) {		/* still being driven */
			late++;
			if (collect(20, &busy, &done))
				return 1;
			continue;
		}
		show_page(1, t * SPEED / 1000, k * w, w);
		cookie = (cookie / STRIPS + 1) * STRIPS + k - 1;
		if (submit(AX + k * w, AY, w, AH, mode, PARTIAL))
			return 1;
		busy |= 1u << k;
		n++;
		k = (k + 7) % STRIPS;		/* neighbours far apart in time */
		next = t + tick;
		if (collect(0, &busy, &done))
			return 1;
	}
	say("%s: %d strips in %d ms, %d waits, %d done", what, n, t, late, done);
	return drain(0);
}

static int letters(const char *what, uint32_t mode, int y)
{
	int i;

	for (i = 0; i < 12; i++) {
		rect(200 + i * 40, y, 226 + i * 40, y + 50, 0);
		if (timed(what, 200 + i * 40, y, 26, 50, mode, PARTIAL))
			return 1;
		usleep(60000);
	}
	return 0;
}

static int motion(const char *card)
{
	int round;

	if (start(card))
		return 1;
	IO(DRM_IOCTL_MXC_EPDC_QUERY, &q);
	say("query: %d running, %d modes, temperature range %d", q.max_running,
	    q.num_waveform_modes, q.temperature_index);
	if (q.version != 1 || q.width != W || q.height != H ||
	    q.num_waveform_modes != 8 || q.max_running < STRIPS ||
	    q.waveform_init != 0 || q.waveform_du != 1 || q.waveform_gc16 != 2) {
		say("unexpected answer: STOP");
		return 1;
	}
	make_page();
	say("part 1: how long a letter takes");
	if (letters("letter, fast", DU, 200) || letters("letter, fastest", A2, 400) ||
	    letters("letter, four greys", GREY4, 600))
		return 1;
	for (round = 1; round <= 2; round++) {
		say("part 2, round %d", round);
		if (rest(1, 0) || sleep(2) || whole("1 the driver's choice", 0, AUTO) ||
		    rest(2, 0) || sleep(2) || whole("2 fast", 1, DU) ||
		    rest(3, 0) || sleep(2) || whole("3 fastest", 1, A2) ||
		    rest(4, 0) || sleep(2) || strips("4 fastest, strips", A2, 10))
			return 1;
		if (rest(0, 0))
			return 1;
		sleep(3);
	}
	if (stop())
		return 1;
	sleep(6);
	say("motion test: all parts done");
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
	if (argc == 3 && !strcmp(argv[1], "refresh"))
		return refresh(argv[2]);
	if (argc == 3 && !strcmp(argv[1], "motion"))
		return motion(argv[2]);
	say("usage: epd check I2CDEV MILLIVOLTS, epd state I2CDEV, epd draw|refresh|motion CARD");
	return 2;
}
