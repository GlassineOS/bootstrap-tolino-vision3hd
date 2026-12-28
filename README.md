# GlassineOS/bootstrap-tolino-vision3hd

First steps of our own software on one e-book reader, the Tolino Vision 3 HD:
copy its whole storage, start a current Linux kernel from memory, and draw a test
picture. **Nothing here installs anything yet.**

## Read this first

- This is a hobby project. Most of the code and text was written with AI coding
  agents, and no kernel or hardware expert has reviewed it.
- It ran on **one** device, on 2026-12-26. Nothing is known about other units.
- The panel needs a negative voltage, VCOM, that is **different for every panel**.
  A wrong voltage may damage a panel for good. The tools take the value from your
  own reader and refuse without it. Do not type in a value from someone else.
- The tools here are a clean rewrite of the manual steps that ran. **The rewritten
  tools have not run on a device yet.** See the table below.
- Not affiliated with Tolino, its partners or the device's maker.
- Use it at your own risk. It may cost you your reader and your data.

## What works

| Step | State |
|---|---|
| Backup of the whole storage | Ran once with manual steps: the storage was read twice and both reads were identical. `tolino-backup` itself: host tests only. |
| Start of Linux 7.1.10 from memory | Ran three times on 2026-12-26, the last time with the published kernel branch and device tree. |
| Test picture on the panel | Appeared. The build and the start script that take the panel values from your own reader ran on 2026-12-26 as part of the refresh test. |
| Refresh test | Ran once on 2026-12-26, started by hand with fastboot: no error, clean by eye. |
| Restart test | Ran on 2026-12-26, started by hand with fastboot: Linux can ask the bootloader for its fastboot mode, or for one start of the second boot partition, after which the reader starts normally again. |
| The Reader's file tree from memory (`initramfs/reader`) | Run on 2026-12-26: sway and a terminal on the panel, sharp text, restart by itself. The touch chip reports taps and drags with the chip name `elan,ektf2232`, none with `elan,ektf2132`. Upright is sway's `transform 270`. Taps reached the terminal through sway, on the opposite side: the axes are corrected since and not yet tried again. |
| A whole desktop over USB (`initramfs/desktop`) | Ran on 2026-12-26: the computer serves the system read-only over the cable, and the Glassine bar and Settings ran on the panel, worked by touch. The input drivers had to be loaded by hand; the start script does that itself since, and did in the second run. Settings (Python, GTK 4) took 11 s to open; 270 MB of memory were left. |
| The same desktop, second run | Ran on 2026-12-26 with the kernel branch as merged that evening and more of the system: started on the first try, the bar was there after 29 s, Home and the widgets came up, and it restarted into the normal system by itself. The battery's charge and temperature, the charger and the front light (one colour, steps seen by eye) worked; the panel reported its size. In the first seconds Home sat partly under the bar (issue 27 of the Home repository). Not tried: joining a network, standby, power-off, charging from empty, any write to the storage. |
| A release's own system over USB (`initramfs/desktop`, `build --release`) | Ran on 2026-12-27: the kernel took the panel's voltage from the reader's own chip, which was checked against the backup's before the panel got power, and the system read the waveform itself. Bar after 32 s, Settings and KOReader worked by touch. Three starts before it gave up with the panel off, over mistakes in these scripts. A start that gives up now goes back to bootloader mode by itself. |
| Wi-Fi | Found networks on 2026-12-26 with the firmware of Alpine's `linux-firmware-brcm` and the board settings of the Shine 2 HD from the same package. No connection was tried. |
| `tolino-info`, `tolino-boot` | Host tests only. Which variables the bootloader answers is read from its binary, not tried. |
| Restoring a backup | **Not there.** Nothing here can write to the reader. |
| Installing GlassineOS | **Not there.** |
| Front light, battery, suspend, charging | Not run here. The kernel branch has changes for the light and the battery that wait for a run. |

## The device

| Part | |
|---|---|
| Board | Netronix 60Q52 (hardware configuration: PCB 40) |
| Processor, memory | i.MX6SL, 512 MB, eMMC 3.7 GB |
| Panel | ED060KC1, 1448x1072 |
| Panel power, system power | TPS65185, Ricoh 619 |
| Touch, controller | Elan, Netronix controller firmware e711 |
| Bootloader | U-Boot 2009.08 with fastboot (USB `18d1:0d02`) |

`fastboot boot` on this bootloader runs unsigned images from memory. It knows no
device tree, so the tree is appended to the kernel and our start files are built
into it.

## Buttons

**To get into bootloader mode:**

1. Switch the reader off and wait 10 seconds.
2. Connect it to your computer with USB.
3. Hold the light button, then also hold power.
4. Keep holding both until the Home light has gone **on, off, on again**.

> **Warning:** if you let go of power too early, the maker's recovery menu starts.
> Its entries "Wipe data" and "Recover the system" **erase everything**. Do not
> choose them.

**To force it off:** hold power for 15 to 20 seconds. After a restart the reader
starts its own system as before.

German Wikipedia reports a reset pinhole. We have not confirmed it.

## Step by step

You need a Linux computer, Python 3, `fastboot` (package `android-tools`), about
8 GB of free space and a charged reader. No Python packages are needed.

Keep everything that comes from your reader **outside any git folder** and do not
share it. The tools refuse to write into a git work tree.

### 1. Look at the bootloader

In bootloader mode:

```sh
tools/tolino-info
```

It only reads variables. It asks for no serial number.

### 2. Back up the storage

Get the official `update.zip` for your reader from the maker's software update
page. It is not included here and we cannot give it to you.

```sh
mkdir -p ~/tolino
sudo tools/tolino-backup path/to/update.zip -o ~/tolino/emmc.img
```

What happens:

1. The tool takes the maker's kernel from your `update.zip`, adds our small start
   program and a pinned busybox from Alpine Linux (downloaded once per run).
2. It asks you to type `boot`, then starts this from memory.
3. The reader shows up as a USB disk, first with a status page, then, when the
   page is ejected or after 90 seconds, with its whole storage, **read-only**.
   **Do not mount or open anything your desktop offers.**
4. The tool reads the storage twice and keeps the file only if both reads match.

You get three files that only you can read: `emmc.img` (your whole storage),
`emmc.img.report.txt` (the status page, serial numbers removed) and
`emmc.img.panel.json` (your panel's voltage and waveform size). Then hold power
to switch the reader off. Make a second copy of the backup.

### 3. Build the kernel

You also need an ARM cross compiler (`arm-linux-gnueabihf-gcc`), `make`, `bc`,
`bison`, `flex`, the OpenSSL headers and `dtc`.

- The kernel source, with the device tree and driver changes, is **not in this
  repository**. It is branch `glassine/imx6sl-7.1` of
  [GlassineOS/linux](https://github.com/GlassineOS/linux). Keep that tree clean:
  the build writes to its own folder.
- The configuration is `glassine_imx6sl_defconfig` in that tree. It starts from the
  one postmarketOS uses for this kernel. `initramfs/kernel.config` lists the
  settings these images depend on; the build stops if one is missing.

```sh
initramfs/build first --kernel ../linux --config ../linux/arch/arm/configs/glassine_imx6sl_defconfig \
    --out ~/tolino/first
```

Optional: check it on QEMU first (see [Tests](#tests)).

### 4. Start Linux from memory

In bootloader mode:

```sh
tools/tolino-boot ~/tolino/first/first.zImage ~/tolino/first/first.dtb
```

The panel stays off, and nothing changes on the screen. After some seconds a 1 MiB
USB disk appears (USB `18d1:d0b2`) that holds a text page with the kernel's log.
Find its name with `lsblk -o NAME,SIZE,TRAN`, then read it:

```sh
sudo head -c 1M /dev/sdX | tr -d '\0' > ~/tolino/first.txt
```

The serial number is left out of the page, but look through it before you share
it: it is your reader's log. The reader restarts its own system after 10 minutes.

### 5. Draw the test picture

This is the step that powers the panel. Read [Read this first](#read-this-first)
again.

```sh
initramfs/build picture --kernel ../linux --config ../linux/arch/arm/configs/glassine_imx6sl_defconfig \
    --panel ~/tolino/emmc.img.panel.json --backup ~/tolino/emmc.img --out ~/tolino/picture
tools/tolino-boot ~/tolino/picture/picture.zImage ~/tolino/picture/picture.dtb \
    --panel ~/tolino/emmc.img.panel.json
```

The device tree in the kernel source has the panel switched off and sets no
voltage. For the picture, and only for it, the build changes the built copy: it
switches the panel's parts on and sets the voltage that your reader's own report
recorded. It shows that number and asks you to type it. It also reads the panel's
waveform from **your** backup and builds it into the kernel. Keep the whole output
folder private.

The build asks on the terminal, so run it where you can type.

The panel is mounted turned: its left edge is at the top when you hold the reader
upright. The pictures here are drawn as the panel sees them, in landscape, so their top
is on your right.

The `restart` build powers no panel and writes nothing: it reports over USB, then restarts into
fastboot mode without the buttons. With `--separate` the start files are a ramdisk of their own
(`tolino-boot --ramdisk`). `tolino-boot --append why=recovery` starts the second boot partition once
instead: on an unchanged reader that is the maker's recovery menu, so choose only "Start the system".

To measure single refreshes instead, build `refresh` in place of `picture` (the other
arguments stay the same; the kernel needs `include/uapi/drm/mxc_epdc_drm.h`). It
shows the picture, small squares with pauses between them, a full refresh of one half,
30 boxes as if typed and many overlapping rectangles. At the end three blocks remain:
black, dark grey and light grey. The times are in the second report.

To see how the panel copes with motion, build `motion` the same way. After a few boxes in
the fast modes it moves a page of made-up text for seven seconds in four ways, twice. Black
squares beside the page tell which: one, the controller picks the mode, with grey edges;
two, its fast black and white mode (DU); three, the fastest one in the maker's file (mode
6); four, the same in 16 strips that start one after another. Not yet run on a reader.

Before it draws, the start script refuses unless the voltage that the power chip
holds is the one in your backup, the chip's other settings are the expected ones,
the temperature is between 10 and 40 degrees and the board is this model. A first
report appears on USB (`18d1:d0b3`); eject it, or wait 60 seconds. Then the panel
turns white and shows a border, an arrow, a square, 16 grey steps and three
blocks. A second report follows. The reader restarts after about two minutes.

## Tests

```sh
make check                                      # host tests, simulated input, no device
test/qemu-first ~/tolino/first/first.zImage imx6ul-14x14-evk.dtb
```

The second runs a built kernel on QEMU's `mcimx6ul-evk` with its display
controller switched off. It is not the same processor and it has no panel: it only
shows that the kernel starts and runs our script.

## What is where

| Folder | |
|---|---|
| `tools/` | `tolino-info`, `tolino-backup`, `tolino-boot`. None of them can write to the reader's storage. |
| `initramfs/` | The start scripts of the backup, first start and picture, and the build script |
| `specs/` | What the backup and the start from memory have to do (drafts) |
| `test/` | Host tests and the QEMU run |

No firmware, waveform, maker's kernel, disk image or log from a device is in this
repository, and none will be.

## Credits

This stands on other people's work:

- **Andreas Kemnade's** Linux tree and device trees for these readers, on which
  the kernel branch builds.
- **postmarketOS**, for the kernel configuration for i.MX e-book readers.
- **Alexander Kurz's** barebox patches for the Tolino Vision family.
- **Ryogo-X's** [TWRP port](https://github.com/Ryogo-X/tolino_ntx_6sl_twrp) for
  these readers.
- The guides that showed that `fastboot` works on these readers, among them
  **cweiske's** notes at [cweiske.de](https://cweiske.de/tagebuch/) and
  **roms3700's** guide in the German e-reader-forum.de.

## License

GPL-2.0-or-later (`LICENSE`).
