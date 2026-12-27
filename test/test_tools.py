# SPDX-License-Identifier: GPL-2.0-or-later
"""The tools, run against a fake fastboot, a fake sysfs and a file as the disk."""
import json
import os
import tempfile
import unittest
import zipfile
from unittest import mock

import support
import tolinoboot
import tolinolib

info = support.load("tools/tolino-info")
backup = support.load("tools/tolino-backup")
boot = support.load("tools/tolino-boot")
READER = ("1-2", "18d1", "0d02")
PANEL = {"vcom_chip_mv": 600, "vcom_drive_mv": 710, "waveform_size": 64}


class Info(unittest.TestCase):
    def test_sends_only_getvar_and_shows_no_serial(self):
        with tempfile.TemporaryDirectory() as tmp, support.fake_fastboot(tmp) as calls:
            root = support.fake_sysfs(tmp, usb=[READER])
            with support.captured() as out:
                info.main([], sys_root=root)
            self.assertEqual(calls(), [f"-s {support.SERIAL} getvar {v}" for v in info.VARIABLES])
            self.assertNotIn(support.SERIAL, out.getvalue())
            self.assertIn("product: value", out.getvalue())
            self.assertNotIn("serialno", " ".join(info.VARIABLES))

    def test_takes_no_arguments_and_needs_one_reader(self):
        with tempfile.TemporaryDirectory() as tmp, support.fake_fastboot(tmp) as calls:
            root = support.fake_sysfs(tmp)
            with support.captured():
                for argv in (["boot"], []):
                    with self.assertRaises(SystemExit):
                        info.main(argv, sys_root=root)
                with self.assertRaises(ValueError):
                    info.getvar("serialno", None)
            self.assertEqual(calls(), [])


class Boot(unittest.TestCase):
    def files(self, tmp, dtb, panel=None):
        argv = [support.write(os.path.join(tmp, "zImage"), support.zimage()),
                support.write(os.path.join(tmp, "a.dtb"), dtb)]
        if panel:
            argv += ["--panel", support.write(os.path.join(tmp, "p.json"), json.dumps(panel))]
        return argv

    def run_boot(self, tmp, argv, answer):
        root = support.fake_sysfs(tmp, usb=[READER])
        found = tolinoboot.find_reader(root)
        with mock.patch.object(tolinoboot, "find_reader", lambda: found), \
                mock.patch("builtins.input", lambda _: answer), support.captured() as out:
            boot.main(argv)
        return out.getvalue()

    def test_nothing_is_sent_without_the_word(self):
        with tempfile.TemporaryDirectory() as tmp, support.fake_fastboot(tmp) as calls:
            with self.assertRaises(SystemExit):
                self.run_boot(tmp, self.files(tmp, support.fdt()), "y")
            self.assertEqual(calls(), [])

    def test_starts_from_memory_only(self):
        with tempfile.TemporaryDirectory() as tmp, support.fake_fastboot(tmp) as calls:
            out = self.run_boot(tmp, self.files(tmp, support.fdt()), "boot")
            self.assertEqual(len(calls()), 1)
            self.assertEqual(calls()[0].split()[:3], ["-s", support.SERIAL, "boot"])
            self.assertNotIn(support.SERIAL, out)

    def test_tree_is_appended(self):
        image = boot.build_image(support.zimage(), support.fdt())
        parts = tolinolib.unpack_bootimg(image)
        self.assertEqual(parts["kernel"], support.zimage() + support.fdt())
        self.assertEqual(int.from_bytes(image[20:24], "little"), 0x84000000)

    def test_panel_voltage_must_be_the_units_own(self):
        tree = support.fdt(710000, status="okay")
        boot.build_image(support.zimage(), tree, PANEL)
        for panel in (None, {**PANEL, "vcom_drive_mv": 720}, {}):
            with self.assertRaises(ValueError):
                boot.build_image(support.zimage(), tree, panel)
        with self.assertRaises(ValueError):  # switched on, no voltage
            boot.build_image(support.zimage(), support.fdt(status="okay"), PANEL)
        with self.assertRaises(ValueError):
            boot.build_image(b"\0" * 4096, support.fdt())

    def test_a_panel_without_a_voltage_needs_the_units_own(self):
        with self.assertRaises(ValueError):
            boot.build_image(support.zimage(), support.fdt(status="okay"))
        boot.build_image(support.zimage(), support.fdt(status="okay", from_unit=True))

    def test_pack_only_refuses_a_git_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "repo/.git"))
            argv = self.files(tmp, support.fdt()) + ["--pack-only", os.path.join(tmp, "repo/x")]
            with self.assertRaises(SystemExit):
                boot.main(argv)


class FakeDisk:
    """Shows the status page until it is ejected, then the whole storage."""

    def __init__(self, tmp, report, storage):
        self.status = support.write(os.path.join(tmp, "status"),
                                    report.encode().ljust(backup.STATUS_SECTORS * 512, b"\0"))
        self.storage = support.write(os.path.join(tmp, "storage"), storage)
        self.ejected = False

    def wait(self, wanted, timeout, sleep=None):
        path = self.storage if self.ejected else self.status
        sectors = os.path.getsize(path) // 512
        assert wanted(sectors), sectors
        return path, sectors

    def eject(self, path):
        self.ejected = True


class Backup(unittest.TestCase):
    STORAGE = bytes(range(256)) * 16 * 512

    def test_two_reads_private_files_no_serial(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk = FakeDisk(tmp, support.report(sectors=len(self.STORAGE) // 512), self.STORAGE)
            out = os.path.join(tmp, "emmc")
            with support.captured() as log:
                backup.collect(disk, out)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), self.STORAGE)
            for path in (out, out + ".report.txt", out + ".panel.json"):
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600, path)
            with open(out + ".report.txt") as f:
                self.assertNotIn(support.SERIAL, f.read())
            with open(out + ".panel.json") as f:
                self.assertEqual(json.load(f), PANEL)
            self.assertFalse(os.path.exists(out + ".partial"))
            self.assertNotIn(support.SERIAL, log.getvalue())

    def test_no_panel_file_without_a_voltage(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = support.report(sectors=len(self.STORAGE) // 512).replace("vcom -", "x ")
            out = os.path.join(tmp, "emmc")
            with support.captured() as log:
                backup.collect(FakeDisk(tmp, text, self.STORAGE), out)
            self.assertFalse(os.path.exists(out + ".panel.json"))
            self.assertIn("warning", log.getvalue())

    def test_reads_that_differ_keep_nothing(self):
        reads = iter([b"a" * 512, b"b" * 512])
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(backup, "read_chunks", lambda *a: iter([next(reads)])):
            with self.assertRaises(SystemExit):
                backup.copy_twice("disk", 512, os.path.join(tmp, "x"), progress=lambda _: None)
            self.assertEqual(os.listdir(tmp), [])

    def test_output_in_git_or_existing_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "repo/.git"))
            support.write(os.path.join(tmp, "old"), b"x")
            for path in ("repo/emmc", "old", "missing/emmc"):
                with self.assertRaises(SystemExit):
                    backup.check_output(os.path.join(tmp, path))

    def test_image_is_the_makers_kernel_and_our_init(self):
        kernel = b"makers kernel" * 100
        recovery = tolinolib.pack_bootimg(kernel, b"theirs")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "update.zip")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("recovery.img", recovery)
            image, _ = backup.build_image(path, b"busybox")
        parts = tolinolib.unpack_bootimg(image)
        self.assertEqual(parts["kernel"], kernel)
        self.assertNotIn(b"theirs", parts["ramdisk"])


if __name__ == "__main__":
    unittest.main()
