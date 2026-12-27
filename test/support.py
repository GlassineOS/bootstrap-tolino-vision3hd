# SPDX-License-Identifier: GPL-2.0-or-later
"""Simulated input for the host tests. No device, no network."""
import contextlib
import io
import os
import struct
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS)

SERIAL = "EXAMPLE0SERIAL42"


def load(path):
    """Import an executable without extension."""
    name = os.path.basename(path).replace("-", "_")
    loader = SourceFileLoader(name, os.path.join(ROOT, path))
    module = module_from_spec(spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


def write(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    os.chmod(path, mode)
    return path


def fake_sysfs(tmp, usb=(), disks=()):
    """usb: (name, vendor, product); disks: (block name, usb name, sectors)."""
    root = os.path.join(tmp, "sys")
    os.makedirs(os.path.join(root, "bus/usb/devices"), exist_ok=True)
    os.makedirs(os.path.join(root, "block"), exist_ok=True)
    for name, vendor, product in usb:
        real = os.path.join(root, "devices", name)
        write(os.path.join(real, "idVendor"), vendor + "\n")
        write(os.path.join(real, "idProduct"), product + "\n")
        write(os.path.join(real, "serial"), SERIAL + "\n")
        os.symlink(real, os.path.join(root, "bus/usb/devices", name))
    for block, usb_name, sectors in disks:
        scsi = os.path.join(root, "devices", usb_name, "if0/host0/target0/0:0:0:0")
        os.makedirs(scsi, exist_ok=True)
        write(os.path.join(root, "block", block, "size"), f"{sectors}\n")
        os.symlink(scsi, os.path.join(root, "block", block, "device"))
    return root


@contextlib.contextmanager
def fake_fastboot(tmp):
    """A fastboot on PATH that records its arguments, one line per call."""
    calls = os.path.join(tmp, "calls")
    write(os.path.join(tmp, "bin", "fastboot"),
          '#!/bin/sh\nprintf "%s\\n" "$*" >> "' + calls + '"\n'
          'case "$*" in *getvar*) echo "${*##* }: value" >&2; '
          'echo "serialno: ' + SERIAL + '" >&2 ;; '
          '*) echo "downloading to ' + SERIAL + '" >&2 ;; esac\n', 0o755)
    old = os.environ["PATH"]
    os.environ["PATH"] = os.path.join(tmp, "bin") + os.pathsep + old

    def read():
        if not os.path.exists(calls):
            return []
        with open(calls) as f:
            return f.read().splitlines()
    try:
        yield read
    finally:
        os.environ["PATH"] = old


@contextlib.contextmanager
def captured():
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        yield out


def _node(name, props, children, strings):
    out = bytearray(struct.pack(">I", 1) + name.encode() + b"\0")
    out += b"\0" * (-len(out) % 4)
    for key, value in props.items():
        offset = len(strings)
        strings.extend(key.encode() + b"\0")
        out += struct.pack(">3I", 3, len(value), offset) + value + b"\0" * (-len(value) % 4)
    for child in children:
        out += _node(*child, strings)
    return out + struct.pack(">I", 2)


def fdt(vcom_uv=None, panel=True, status="disabled", from_unit=False):
    """A small flattened device tree with the panel's parts (or without any)."""
    strings = bytearray()
    children = []
    if panel:
        vcom = {"regulator-name": b"vcom\0"}
        if vcom_uv is not None:
            vcom["regulator-min-microvolt"] = vcom["regulator-max-microvolt"] = struct.pack(">I", vcom_uv)
        state = status.encode() + b"\0"
        pmic = {"compatible": b"ti,tps65185\0", "status": state}
        if from_unit:
            pmic["ti,vcom-stored-offset-microvolt"] = struct.pack(">I", 250000)
        children = [("epdc@1", {"compatible": b"fsl,imx6sl-epdc\0", "status": state}, []),
                    ("pmic@2", pmic,
                     [("regulators", {}, [("vcom", vcom, [])])])]
    body = _node("", {}, children, strings) + struct.pack(">I", 9)
    start = 56
    total = start + len(body) + len(strings)
    head = struct.pack(">10I", 0xD00DFEED, total, start, start + len(body), 40, 17, 16, 0,
                       len(strings), len(body))
    return head + b"\0" * 16 + bytes(body) + bytes(strings)


def zimage(size=4096):
    z = bytearray(size)
    struct.pack_into("<I", z, 0x24, 0x016F2818)
    return bytes(z)


def report(chip=600, drive=710, sectors=4096, waveform=64, serial=SERIAL):
    """What the backup system shows, with invented values."""
    return (f"TOLINO-STATUS\nLinux\nconsole=x waveform_sz={waveform} "
            f"androidboot.serialno={serial}\nSerial\t\t: {serial}\n"
            f"/sys/block/mmcblk0/size {sectors}\nDMESG\n"
            f"usb 1-1: SerialNumber: {serial}\nwlan0 00:00:5e:00:53:01\n"
            f"vcom -{chip}000 ==> -{drive}000 uV (vcd offset:0x0000=0uV,force -110000 uV)\n"
            "TOLINO-END\n")
