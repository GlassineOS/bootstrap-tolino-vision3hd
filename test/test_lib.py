# SPDX-License-Identifier: GPL-2.0-or-later
import gzip
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest

import support
import tolinolib


class Redaction(unittest.TestCase):
    def test_serials_and_addresses_go(self):
        text = tolinolib.redact(support.report() + f"serialno: {support.SERIAL}\n")
        self.assertNotIn(support.SERIAL, text)
        self.assertNotIn("00:53:01", text)
        self.assertIn("vcom -600000", text)

    def test_named_secret(self):
        self.assertNotIn("abc123", tolinolib.redact("waiting for abc123", ["abc123"]))


class GitWorkTree(unittest.TestCase):
    def test_refused_inside_allowed_outside(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "repo/.git"))
            os.makedirs(os.path.join(tmp, "plain"))
            write = support.write(os.path.join(tmp, "worktree/.git"), "gitdir: x\n")
            for path in ("repo/a.img", "repo/sub/deep/a.img", "worktree/a.img"):
                with self.assertRaises(SystemExit):
                    tolinolib.refuse_in_git(os.path.join(tmp, path))
            os.symlink(os.path.join(tmp, "repo"), os.path.join(tmp, "plain/link"))
            with self.assertRaises(SystemExit):
                tolinolib.refuse_in_git(os.path.join(tmp, "plain/link/a.img"))
            tolinolib.refuse_in_git(os.path.join(tmp, "plain/a.img"))
            self.assertTrue(os.path.exists(write))

    def test_private_file_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "f")
            tolinolib.write_private(path, b"x")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                tolinolib.write_private(path, b"y")


class Sysfs(unittest.TestCase):
    def test_found_by_id_not_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = support.fake_sysfs(
                tmp, usb=[("1-1", "1234", "5678"), ("1-2", "18d1", "d0b1")],
                disks=[("sda", "1-1", 100), ("sdq", "1-2", 2048)])
            self.assertEqual(tolinolib.usb_disks(tolinolib.BACKUP_ID, root), ["sdq"])
            self.assertEqual(tolinolib.disk_sectors("sdq", root), 2048)
            self.assertEqual(tolinolib.usb_devices(tolinolib.FASTBOOT_ID, root), [])


class Images(unittest.TestCase):
    def test_boot_image_round_trip(self):
        img = tolinolib.pack_bootimg(b"k" * 5000, b"r" * 10)
        self.assertEqual(len(img) % 2048, 0)
        got = tolinolib.unpack_bootimg(img)
        self.assertEqual((got["kernel"], got["ramdisk"], got["name"]),
                         (b"k" * 5000, b"r" * 10, b"ntx_6sl"))
        self.assertEqual(int.from_bytes(img[12:16], "little"), 0x80808000)
        with self.assertRaises(ValueError):
            tolinolib.unpack_bootimg(img[:4096])
        with self.assertRaises(ValueError):
            tolinolib.unpack_bootimg(b"no image" * 600)

    def test_ramdisk_is_a_cpio_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            support.write(os.path.join(tmp, "init"), "#!/bin/sh\n")
            lst = support.write(os.path.join(tmp, "list"),
                                "# c\ndir /dev 0755 0 0\nnod /dev/console 0600 0 0 c 5 1\n"
                                "file /init @DIR@/init 0755 0 0\n")
            data = gzip.decompress(tolinolib.pack_ramdisk(tolinolib.read_list(lst, tmp)))
            self.assertEqual(data[:6], b"070701")
            self.assertEqual(len(data) % 512, 0)
            if shutil.which("cpio"):
                names = subprocess.run(["cpio", "-t"], input=data, capture_output=True, check=True)
                self.assertEqual(names.stdout.split(), [b"dev", b"dev/console", b"init"])

    def test_command_line_limits(self):
        self.assertEqual(tolinolib.command_line("why=recovery"),
                         b"console=ttymxc0,115200 init=/init why=recovery")
        for bad in ("a=" + "x" * 150, " ".join("abcdefghijklm"), "a;b", "a=$b", 'a="b"', "a\nb"):
            with self.assertRaises(ValueError):
                tolinolib.command_line(bad)

    def test_list_files_parse(self):
        for name in ("backup", "first", "picture", "restart"):
            folder = os.path.join(support.ROOT, "initramfs", name)
            entries = tolinolib.read_list(os.path.join(folder, "list"), folder)
            paths = [e[1] for e in entries]
            self.assertIn("/init", paths)
            self.assertIn("/bin/busybox", paths)
            for entry in entries:  # parents come first
                parent = os.path.dirname(entry[1])
                self.assertTrue(parent == "/" or parent in paths[:paths.index(entry[1])], entry)

    def test_busybox_must_match_the_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                tolinolib.busybox(support.write(os.path.join(tmp, "bb"), b"something else"))


class Report(unittest.TestCase):
    def test_unit_values_come_from_the_report(self):
        panel = tolinolib.panel_from_report(support.report(chip=600, drive=710, waveform=64))
        self.assertEqual(panel, {"vcom_chip_mv": 600, "vcom_drive_mv": 710, "waveform_size": 64})
        self.assertEqual(tolinolib.parse_sectors(support.report(sectors=4096)), 4096)

    def test_no_default_when_missing_or_contradictory(self):
        good = support.report()
        for text in (good.replace("vcom -", "nothing "),
                     good + "vcom -620000 ==> -730000 uV\n",
                     good.replace("waveform_sz=", "x="),
                     support.report(chip=9999)):
            with self.assertRaises(ValueError):
                tolinolib.panel_from_report(text)

    def test_panel_file(self):
        good = {"vcom_chip_mv": 600, "vcom_drive_mv": 710, "waveform_size": 64}
        self.assertEqual(tolinolib.check_panel(good), good)
        for bad in ({}, {**good, "vcom_drive_mv": None}, {**good, "vcom_chip_mv": "600"},
                    {**good, "vcom_drive_mv": 0}, {**good, "vcom_drive_mv": 90000}):
            with self.assertRaises(ValueError):
                tolinolib.check_panel(bad)

    def test_waveform(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "emmc")
            with open(path, "wb") as f:
                f.seek(tolinolib.WAVEFORM_OFFSET - 16)
                f.write(bytes.fromhex("fff5afff78563412") + (64).to_bytes(4, "little")
                        + b"\0" * 4 + b"w" * 64)
            self.assertEqual(tolinolib.read_waveform(path, 64), b"w" * 64)
            with self.assertRaises(ValueError):
                tolinolib.read_waveform(path, 65)
            with self.assertRaises(ValueError):
                tolinolib.read_waveform(support.write(os.path.join(tmp, "zero"), b"\0" * 99), 64)


class DeviceTree(unittest.TestCase):
    def test_panel_parts_are_found_by_what_they_are(self):
        self.assertEqual(tolinolib.panel_nodes(support.fdt()),
                         ("/pmic@2", "/epdc@1", "/pmic@2/regulators/vcom"))

    def test_state(self):
        self.assertEqual(tolinolib.dtb_panel(support.fdt()), (False, None))
        self.assertEqual(tolinolib.dtb_panel(support.fdt(panel=False)), (False, None))
        self.assertEqual(tolinolib.dtb_panel(support.fdt(710000, status="okay")), (True, 710000))


# The same shape as the kernel's tree: panel parts switched off, no voltage.
SYNTHETIC = """/dts-v1/;
/ {
\tsoc {
\t\tdisplay@100 { compatible = "fsl,imx6sl-epdc", "fsl,imx-epdc"; status = "disabled"; };
\t\ti2c {
\t\t\tpower@3 {
\t\t\t\tcompatible = "ti,tps65185"; status = "disabled";
\t\t\t\tregulators {
\t\t\t\t\tany-name { regulator-name = "vcom"; };
\t\t\t\t\tother { regulator-name = "vposneg"; };
\t\t\t\t};
\t\t\t};
\t\t};
\t};
};
"""


@unittest.skipUnless(shutil.which("dtc") and shutil.which("fdtput"),
                     "skipped: dtc or fdtput is not installed")
class PictureTree(unittest.TestCase):
    def test_built_tree_gets_the_units_value_and_the_panel_on(self):
        build = support.load("initramfs/build")
        with tempfile.TemporaryDirectory() as tmp:
            src = support.write(os.path.join(tmp, "a.dts"), SYNTHETIC)
            dtb = os.path.join(tmp, "a.dtb")
            subprocess.run(["dtc", "-q", "-I", "dts", "-O", "dtb", "-o", dtb, src], check=True)
            with open(dtb, "rb") as f:
                self.assertEqual(tolinolib.dtb_panel(f.read()), (False, None))
            build.enable_panel(dtb, 710)
            with open(dtb, "rb") as f:
                tree = f.read()
            self.assertEqual(tolinolib.dtb_panel(tree), (True, 710000))
            nodes = tolinolib.fdt_nodes(tree)
            for node in ("/soc/display@100", "/soc/i2c/power@3"):
                self.assertEqual(nodes[node]["status"], b"okay\0")
            self.assertNotIn("regulator-min-microvolt", nodes["/soc/i2c/power@3/regulators/other"])
            with self.assertRaises(SystemExit):  # a tree that already sets a voltage
                build.enable_panel(dtb, 720)


class Confirmation(unittest.TestCase):
    PANEL = {"vcom_chip_mv": 600, "vcom_drive_mv": 710, "waveform_size": 64}

    def test_the_value_has_to_be_typed(self):
        build = support.load("initramfs/build")
        with support.captured() as out:
            build.confirm_voltage(self.PANEL, lambda _: " 710 ")
            for answer in ("", "y", "yes", "600", "-710"):
                with self.assertRaises(SystemExit):
                    build.confirm_voltage(self.PANEL, lambda _: answer)
        self.assertIn("-710 mV", out.getvalue())


if __name__ == "__main__":
    unittest.main()
