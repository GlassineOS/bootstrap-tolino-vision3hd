# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared parts of the tools. Python standard library only.

Nothing here talks to the bootloader: the one call that starts an image is in
tolinoboot.py, and tolino-info has its own read-only call.
"""
import gzip
import hashlib
import io
import os
import re
import struct
import tarfile
import urllib.request

FASTBOOT_ID = ("18d1", "0d02")  # the reader's bootloader
BACKUP_ID = ("18d1", "d0b1")    # our backup system

# -- output ------------------------------------------------------------------

_REDACTIONS = (
    (re.compile(r"(androidboot\.serialno=)\S+"), r"\1<redacted>"),
    (re.compile(r"(?im)^(\s*(?:\(bootloader\)\s*)?serial(?:no|number|-number)?\b[ \t]*:?[ \t]*)\S.*$"),
     r"\1<redacted>"),
    (re.compile(r"(SerialNumber: )\S+"), r"\1<redacted>"),
    (re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])"),
     "<redacted>"),
)


def redact(text, secrets=()):
    """Remove serial numbers and MAC addresses. `secrets` are removed wherever they are."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "<redacted>")
    for pattern, repl in _REDACTIONS:
        text = pattern.sub(repl, text)
    return text


# -- where private files may go ----------------------------------------------

def git_work_tree(path):
    """The git work tree that holds `path` (which need not exist yet), or None."""
    p = os.path.realpath(path)
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def refuse_in_git(path):
    tree = git_work_tree(path)
    if tree:
        raise SystemExit(f"refused: {path} is inside the git work tree {tree}.\n"
                         "This file holds data from your reader. Choose a place outside git.")


def write_private(path, data):
    """Create a new file that only its owner can read. Never overwrites."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(data)


# -- USB, found by id through sysfs ------------------------------------------

def _attr(directory, name):
    try:
        with open(os.path.join(directory, name)) as f:
            return f.read().strip()
    except OSError:
        return None


def usb_devices(usb_id, sys_root="/sys"):
    """Directories of the USB devices with this (vendor, product) id."""
    base = os.path.join(sys_root, "bus/usb/devices")
    found = []
    for name in sorted(os.listdir(base) if os.path.isdir(base) else []):
        d = os.path.join(base, name)
        if (_attr(d, "idVendor"), _attr(d, "idProduct")) == usb_id:
            found.append(d)
    return found


def usb_serial(device_dir):
    return _attr(device_dir, "serial")


def usb_disks(usb_id, sys_root="/sys"):
    """Names of the block devices that hang below a USB device with this id."""
    base = os.path.join(sys_root, "block")
    top = os.path.realpath(sys_root)
    found = []
    for name in sorted(os.listdir(base) if os.path.isdir(base) else []):
        link = os.path.join(base, name, "device")
        if not os.path.exists(link):
            continue
        p = os.path.realpath(link)
        while p.startswith(top) and p != top:
            vendor = _attr(p, "idVendor")
            if vendor is not None:
                if (vendor, _attr(p, "idProduct")) == usb_id:
                    found.append(name)
                break
            p = os.path.dirname(p)
    return found


def disk_sectors(name, sys_root="/sys"):
    value = _attr(os.path.join(sys_root, "block", name), "size")
    return int(value) if value else 0


# -- initramfs ---------------------------------------------------------------

def read_list(path, root):
    """Parse a list file (the kernel's gen_init_cpio format). @DIR@ becomes `root`."""
    entries = []
    with open(path) as f:
        for line in f:
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            words = [w.replace("@DIR@", root) for w in words]
            if words[0] not in ("dir", "nod", "file"):
                raise ValueError(f"{path}: unknown entry {words[0]}")
            entries.append(words)
    return entries


def cpio(entries):
    """A newc cpio archive, everything owned by root."""
    out = bytearray()

    def add(ino, name, mode, data=b"", major=0, minor=0):
        fields = (ino, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(name) + 1, 0)
        out.extend(b"070701" + b"".join(b"%08X" % v for v in fields))
        out.extend(name.encode() + b"\0")
        out.extend(b"\0" * (-len(out) % 4))
        out.extend(data)
        out.extend(b"\0" * (-len(out) % 4))

    for ino, e in enumerate(entries, 1):
        kind, name = e[0], e[1].lstrip("/")
        if kind == "dir":
            add(ino, name, 0o040000 | int(e[2], 8))
        elif kind == "nod":
            fmt = {"c": 0o020000, "b": 0o060000}[e[5]]
            add(ino, name, fmt | int(e[2], 8), major=int(e[6]), minor=int(e[7]))
        else:
            with open(e[2], "rb") as f:
                add(ino, name, 0o100000 | int(e[3], 8), f.read())
    add(0, "TRAILER!!!", 0)
    out.extend(b"\0" * (-len(out) % 512))
    return bytes(out)


def pack_ramdisk(entries):
    return gzip.compress(cpio(entries), 9, mtime=0)


# -- Android boot image ------------------------------------------------------

_HDR = struct.Struct("<8s10I16s512s32s")
PAGE = 2048
# Addresses and command line as in the maker's own images for this board.
KERNEL_ADDR = 0x80808000
RAMDISK_ADDR = 0x81800000
RAMDISK_ADDR_APPENDED = 0x84000000  # for the empty ramdisk next to a large kernel
SECOND_ADDR = 0x81700000
TAGS_ADDR = 0x80800100
BOARD_NAME = b"ntx_6sl"
CMDLINE = (b"console=ttymxc0,115200 init=/init androidboot.console=ttymxc0 "
           b"max17135:pass=2, fbmem=6M video=mxcepdcfb:E060SCM,bpp=16 no_console_suspend")


def command_line(append):
    """Our own short command line. The bootloader builds the whole line in a small buffer without
    checking its length (read from its binary), so ours stays under 150 characters and 12 words."""
    line = "console=ttymxc0,115200 init=/init " + append
    if len(line) >= 150 or len(line.split()) > 12 or not re.fullmatch(r"[A-Za-z0-9 =,./:_@+-]+", line):
        raise ValueError("the command line is too long for this bootloader or has unsafe characters")
    return line.encode()


def _pad(data):
    return data + b"\0" * (-len(data) % PAGE)


def pack_bootimg(kernel, ramdisk, ramdisk_addr=RAMDISK_ADDR, cmdline=CMDLINE, name=BOARD_NAME):
    digest = hashlib.sha1()
    for part in (kernel, ramdisk, b""):
        digest.update(part)
        digest.update(struct.pack("<I", len(part)))
    header = _HDR.pack(b"ANDROID!", len(kernel), KERNEL_ADDR, len(ramdisk), ramdisk_addr,
                       0, SECOND_ADDR, TAGS_ADDR, PAGE, 0, 0, name, cmdline, digest.digest())
    return _pad(header) + _pad(kernel) + _pad(ramdisk)


def unpack_bootimg(img):
    if len(img) < _HDR.size or img[:8] != b"ANDROID!":
        raise ValueError("not an Android boot image")
    h = _HDR.unpack_from(img)
    ksize, rsize, page = h[1], h[3], h[8]
    if page not in (2048, 4096):
        raise ValueError(f"unexpected page size {page}")
    kstart = page
    rstart = kstart + (ksize + page - 1) // page * page
    if rstart + rsize > len(img):
        raise ValueError("the boot image is cut short")
    return {"kernel": img[kstart:kstart + ksize], "ramdisk": img[rstart:rstart + rsize],
            "name": h[11].rstrip(b"\0"), "cmdline": h[12].rstrip(b"\0")}


# -- the backup system's report ----------------------------------------------

# The line the maker's kernel prints when it sets the panel voltage.
_VCOM = re.compile(r"vcom -(\d+) ==> -(\d+) uV")
_SECTORS = re.compile(r"(?m)^/sys/block/mmcblk0/size (\d+)\s*$")
_WAVEFORM = re.compile(r"\bwaveform_sz=(\d+)")


def _one(pattern, text, what):
    values = set(pattern.findall(text))
    if len(values) != 1:
        raise ValueError(f"the report has {'no' if not values else 'more than one'} {what}")
    return values.pop()


def parse_vcom(report):
    """(chip mV, driven mV), magnitudes of negative voltages, from this unit's report."""
    chip, drive = (int(v) for v in _one(_VCOM, report, "VCOM line"))
    for microvolt in (chip, drive):
        # a plausibility check of what was read, never a value to fall back on
        if microvolt % 10000 or not 500000 <= microvolt <= 5000000:
            raise ValueError("the report's VCOM value is not plausible")
    return chip // 1000, drive // 1000


def parse_sectors(report):
    return int(_one(_SECTORS, report, "disk size"))


def parse_waveform_size(report):
    return int(_one(_WAVEFORM, report, "waveform size"))


PANEL_KEYS = ("vcom_chip_mv", "vcom_drive_mv", "waveform_size")


def panel_from_report(report):
    chip, drive = parse_vcom(report)
    return {"vcom_chip_mv": chip, "vcom_drive_mv": drive,
            "waveform_size": parse_waveform_size(report)}


def check_panel(values):
    """Refuse a panel file that lacks a value. There are no defaults."""
    for key in PANEL_KEYS:
        v = values.get(key) if isinstance(values, dict) else None
        if type(v) is not int or v <= 0:
            raise ValueError(f"the panel file has no usable {key}")
    for key in ("vcom_chip_mv", "vcom_drive_mv"):
        if not 500 <= values[key] <= 5000:
            raise ValueError(f"{key} is not plausible")
    return values


# -- the waveform, from the user's own backup --------------------------------

WAVEFORM_OFFSET = 0x700000  # where this board keeps it in the eMMC
_WAVEFORM_MAGIC = bytes.fromhex("fff5afff78563412")


def read_waveform(image, expected_size):
    with open(image, "rb") as f:
        f.seek(WAVEFORM_OFFSET - 16)
        head = f.read(16)
        if len(head) != 16 or head[:8] != _WAVEFORM_MAGIC:
            raise ValueError("no waveform where this board keeps it: wrong image or wrong board")
        size = struct.unpack_from("<I", head, 8)[0]
        if size != expected_size:
            raise ValueError("the waveform's size differs from the one in the report")
        data = f.read(size)
    if len(data) != size:
        raise ValueError("the image is cut short")
    return data


# -- the panel's parts in a device tree --------------------------------------

PMIC_COMPATIBLE = "ti,tps65185"
EPDC_COMPATIBLE = "fsl,imx6sl-epdc"


def fdt_nodes(dtb):
    """{node path: {property: value bytes}} of a flattened device tree."""
    if len(dtb) < 40 or struct.unpack_from(">I", dtb)[0] != 0xD00DFEED:
        raise ValueError("not a device tree blob")
    pos, strings = struct.unpack_from(">2I", dtb, 8)
    stack, nodes = [], {}
    while True:
        token = struct.unpack_from(">I", dtb, pos)[0]
        pos += 4
        if token == 1:
            end = dtb.index(b"\0", pos)
            stack.append(dtb[pos:end].decode())
            nodes["/".join(stack) or "/"] = {}
            pos = (end + 4) & ~3
        elif token == 2:
            stack.pop()
        elif token == 3:
            length, nameoff = struct.unpack_from(">2I", dtb, pos)
            start = strings + nameoff
            name = dtb[start:dtb.index(b"\0", start)].decode()
            nodes["/".join(stack) or "/"][name] = dtb[pos + 8:pos + 8 + length]
            pos += 8 + ((length + 3) & ~3)
        elif token == 9:
            return nodes
        elif token != 4:
            raise ValueError("damaged device tree blob")


def _strings(value):
    return value.rstrip(b"\0").decode("utf-8", "replace").split("\0")


def panel_nodes(dtb):
    """Paths of (power chip, display controller, VCOM regulator), found by what they are."""
    nodes = fdt_nodes(dtb)

    def one(found, what):
        if len(found) != 1:
            raise ValueError(f"expected one {what} in the device tree, found {len(found)}")
        return found[0]

    def compatible(name):
        return [p for p, props in nodes.items() if name in _strings(props.get("compatible", b""))]

    pmic = one(compatible(PMIC_COMPATIBLE), "panel power chip")
    epdc = one(compatible(EPDC_COMPATIBLE), "display controller")
    vcom = one([p for p, props in nodes.items() if p.startswith(pmic + "/")
                and _strings(props.get("regulator-name", b"")) == ["vcom"]], "VCOM regulator")
    return pmic, epdc, vcom


def dtb_panel(dtb):
    """(is any panel part switched on, VCOM microvolts or None)."""
    nodes = fdt_nodes(dtb)
    wanted = (PMIC_COMPATIBLE, EPDC_COMPATIBLE)
    if not any(set(wanted) & set(_strings(p.get("compatible", b""))) for p in nodes.values()):
        return False, None
    pmic, epdc, vcom = panel_nodes(dtb)
    on = any(_strings(nodes[p].get("status", b"okay")) != ["disabled"] for p in (pmic, epdc))
    values = [nodes[vcom].get(f"regulator-{end}-microvolt") for end in ("min", "max")]
    if values == [None, None]:
        return on, None
    if None in values or values[0] != values[1] or len(values[0]) != 4:
        raise ValueError("the device tree does not set VCOM to one value")
    return on, struct.unpack(">I", values[0])[0]


def dtb_vcom_from_unit(dtb):
    """Whether the kernel takes VCOM from the unit's own power chip (GlassineOS/linux)."""
    pmic = panel_nodes(dtb)[0]
    return "ti,vcom-stored-offset-microvolt" in fdt_nodes(dtb)[pmic]


# -- busybox, from Alpine, pinned --------------------------------------------

BUSYBOX_URL = ("https://dl-cdn.alpinelinux.org/alpine/v3.22/main/armv7/"
               "busybox-static-1.37.0-r24.apk")
BUSYBOX_APK_SHA256 = "c86ef10e64a19f80279c58e092599468100d2e6b771ff3cdfac7354f5c161bc9"
BUSYBOX_SHA256 = "6f625168f902a63ad6e3e1d0af89a75fb220b2adb80e975b528dcd6d989b9fc4"


def busybox(path=None):
    """The pinned armv7 busybox: from `path` (the .apk or the binary), else downloaded."""
    if path:
        with open(path, "rb") as f:
            data = f.read()
    else:
        with urllib.request.urlopen(BUSYBOX_URL, timeout=60) as r:
            data = r.read()
    if hashlib.sha256(data).hexdigest() == BUSYBOX_SHA256:
        return data
    if hashlib.sha256(data).hexdigest() != BUSYBOX_APK_SHA256:
        raise ValueError("busybox does not match the pinned hash")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz", ignore_zeros=True) as tar:
        binary = tar.extractfile("bin/busybox.static").read()
    if hashlib.sha256(binary).hexdigest() != BUSYBOX_SHA256:
        raise ValueError("busybox does not match the pinned hash")
    return binary
