# SPDX-License-Identifier: GPL-2.0-or-later
import os
import unittest

import support


def load():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("reader_build", os.path.join(support.ROOT, "initramfs/reader/build"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("reader_build", loader))
    loader.exec_module(module)
    return module


class PanelScript(unittest.TestCase):
    def setUp(self):
        self.build = load()
        with open(os.path.join(support.ROOT, "initramfs/picture/init")) as f:
            self.init = f.read()

    def test_keeps_every_check_before_the_panel_driver(self):
        script = self.build.panel_script(self.init)
        driver = script.index("insmod /lib/modules/mxc_epdc_drm.ko")
        for check in ("panel_values ||", "vcom_matches ||", "/bin/epd check", "-ge 10000", '"$MATCH" = 1'):
            self.assertLess(script.index(check), driver)
        self.assertNotIn('/bin/epd "$W"', script)

    def test_refuses_when_a_check_is_gone(self):
        for check in ("  vcom_matches || return 1\n", "  panel_values || return 1\n"):
            self.assertIn(check, self.init)
            with self.assertRaises(SystemExit):
                self.build.panel_script(self.init.replace(check, ""))
