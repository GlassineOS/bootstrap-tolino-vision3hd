# SPDX-License-Identifier: GPL-2.0-or-later
"""Properties of the code itself."""
import ast
import glob
import os
import re
import subprocess
import tempfile
import unittest

import support

TOOL_FILES = sorted(p for p in glob.glob(os.path.join(support.TOOLS, "*")) if os.path.isfile(p))
INITS = [os.path.join(support.ROOT, "initramfs", n, "init") for n in ("backup", "first", "picture", "restart", "reader", "desktop")]


def text(path):
    with open(path) as f:
        return f.read()


class NothingWritesTheReader(unittest.TestCase):
    def test_no_tool_contains_a_write_command(self):
        forbidden = re.compile(r"(?i)\b(?:flash|erase)(?:ing|ed|es|s)?\b|flash:|erase:")
        for path in TOOL_FILES + INITS:
            self.assertIsNone(forbidden.search(text(path)), path)

    def test_fastboot_is_only_asked_to_read_or_start(self):
        verbs = {}
        for path in TOOL_FILES:
            for node in ast.walk(ast.parse(text(path))):
                if isinstance(node, ast.List) and node.elts \
                        and isinstance(node.elts[0], ast.Constant) and node.elts[0].value == "fastboot":
                    words = [e.value for e in node.elts[1:] if isinstance(e, ast.Constant)]
                    verbs.setdefault(os.path.basename(path), []).extend(words)
                if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in ("system", "popen", "Popen"):
                    self.fail(f"{path}: runs a command another way")
        self.assertEqual(verbs, {"tolino-info": ["getvar"], "tolinoboot.py": ["boot"]})

    def test_info_cannot_start_anything(self):
        self.assertNotIn("tolinoboot", text(os.path.join(support.TOOLS, "tolino-info")))
        self.assertNotIn("subprocess", text(os.path.join(support.TOOLS, "tolinolib.py")))

    def test_inits_write_only_to_memory(self):
        for path in INITS:
            body = text(path)
            for target in re.findall(r"\bof=(\S+)", body):
                self.assertIn(target, ("$S", "$1"), path)
            self.assertNotRegex(body, r"mount\b[^\n]*mmcblk", path)


class Syntax(unittest.TestCase):
    def test_shell(self):
        for path in INITS + [os.path.join(support.ROOT, "test/qemu-first")]:
            subprocess.run(["sh", "-n", path], check=True)

    def test_python(self):
        for path in TOOL_FILES + [os.path.join(support.ROOT, "initramfs/build")]:
            ast.parse(text(path), path)

    def test_spdx(self):
        sources = TOOL_FILES + INITS + glob.glob(os.path.join(support.ROOT, "test/*"))
        sources += glob.glob(os.path.join(support.ROOT, "initramfs/**/*"), recursive=True)
        for path in filter(os.path.isfile, sources):
            self.assertIn("SPDX-License-Identifier: GPL-2.0-or-later", text(path)[:200], path)


class PictureRefuses(unittest.TestCase):
    """The panel value check of the picture's init script, with a stand-in busybox."""

    def check(self, panel, chip_line):
        body = text(INITS[2])
        part = body[body.index("# panel-values-begin"):body.index("# panel-values-end")]
        with tempfile.TemporaryDirectory() as tmp:
            support.write(os.path.join(tmp, "b"),
                          '#!/bin/sh\ncase $1 in dmesg) echo "' + chip_line + '";; *) exec "$@";; esac\n', 0o755)
            if panel is not None:
                support.write(os.path.join(tmp, "panel"), panel)
            script = (f"B={tmp}/b\nrefuse() {{ echo \"REFUSED $*\"; }}\n"
                      + part.replace("PANEL=/etc/panel", f"PANEL={tmp}/panel")
                      + "panel_values && vcom_matches && echo ACCEPTED\n")
            return subprocess.run(["sh", "-c", script], capture_output=True, text=True).stdout

    def test_accepts_only_the_units_own_value(self):
        panel = "vcom_chip_mv 600\nvcom_drive_mv 710\nwaveform_size 64\n"
        line = "tps65185 1-0068: chip VCOM before setup: %d mV (VCOM2=00)"
        self.assertIn("ACCEPTED", self.check(panel, line % 600))
        self.assertIn("REFUSED", self.check(panel, line % 610))
        self.assertIn("REFUSED", self.check(panel, line % 1600))
        self.assertIn("REFUSED", self.check(panel, ""))
        for bad in (None, "", "vcom_chip_mv 600\n", panel.replace("710", "x")):
            self.assertNotIn("ACCEPTED", self.check(bad, line % 600), bad)

    def test_no_voltage_is_built_in(self):
        for name in ("picture/init", "picture/epd.c"):
            body = text(os.path.join(support.ROOT, "initramfs", name))
            self.assertNotRegex(body, r"\b2[0-9]{3}\b(?! *Hz)", name)


if __name__ == "__main__":
    unittest.main()
