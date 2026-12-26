# SPDX-License-Identifier: GPL-2.0-or-later
"""The one thing the tools ask the bootloader to do: start an image from memory."""
import subprocess
import sys

import tolinolib


def find_reader(sys_root="/sys"):
    """The one reader in bootloader mode. Refuses when there is none or several."""
    found = tolinolib.usb_devices(tolinolib.FASTBOOT_ID, sys_root)
    if len(found) != 1:
        raise SystemExit(f"expected one reader in bootloader mode (USB 18d1:0d02), "
                         f"found {len(found)}. See the README for the buttons.")
    return found[0]


def confirm(what, ask=None):
    print(what)
    print('This starts the image from memory. Type "boot" to go on.')
    try:
        answer = (ask or input)("> ")
    except EOFError:
        answer = ""
    if answer.strip() != "boot":
        raise SystemExit("stopped, nothing was sent")


def boot(device_dir, image_path):
    serial = tolinolib.usb_serial(device_dir)
    select = ["-s", serial] if serial else []
    r = subprocess.run(["fastboot", *select, "boot", image_path],
                       capture_output=True, text=True, errors="replace", timeout=120)
    sys.stderr.write(tolinolib.redact(r.stdout + r.stderr, [serial]))
    if r.returncode:
        raise SystemExit("fastboot could not start the image")
