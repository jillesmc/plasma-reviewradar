"""R1-001: every QML component that installs i18n functions into labels.js owns them.

labels.js is a `.pragma library` shared by every widget instance and settings page
in one engine (tests/qml/tst_labels_lifetime.qml covers its install/uninstall).
This checks the wiring in the Plasma 6 sources and the Plasma 5 variants: an
installer passes the i18n functions themselves plus itself as owner and takes
them back in Component.onDestruction; a settings page that uses Labels installs.
"""

import re
import unittest

from helpers import ROOT

INSTALL = re.compile(r"Labels\.install\(i18n, i18nc, i18np, (?P<owner>\w+)\)")
UNINSTALL = re.compile(r"Component\.onDestruction: Labels\.uninstall\((?P<owner>\w+)\)")
ROOT_ID = re.compile(r"^    id: (?P<id>\w+)$", re.MULTILINE)


def qml_files():
    for tree in ("contents/ui", "plasma5/contents/ui"):
        yield from sorted((ROOT / tree).glob("*.qml"))


class LabelsInstallTests(unittest.TestCase):
    def test_installers_own_and_take_back_their_functions(self):
        installers = 0
        for path in qml_files():
            text = path.read_text(encoding="utf-8")
            if "Labels.install(" not in text:
                continue
            installers += 1
            rel = path.relative_to(ROOT)
            with self.subTest(file=str(rel)):
                self.assertEqual(text.count("Labels.install("), 1, "one install per component")
                install = INSTALL.search(text)
                self.assertIsNotNone(install, "install the i18n functions themselves with an owner")
                root = ROOT_ID.search(text)
                self.assertIsNotNone(root)
                self.assertEqual(install.group("owner"), root.group("id"), "the owner is the root object")
                uninstall = UNINSTALL.search(text)
                self.assertIsNotNone(uninstall, "uninstall in Component.onDestruction")
                self.assertEqual(uninstall.group("owner"), root.group("id"))
        self.assertEqual(installers, 8)  # main + 3 settings pages, in both packages

    def test_settings_pages_that_use_labels_install(self):
        for path in qml_files():
            if not path.name.startswith("config"):
                continue
            text = path.read_text(encoding="utf-8")
            uses = re.search(r"\bLabels\.(?!install|uninstall)\w+\(", text)
            with self.subTest(file=str(path.relative_to(ROOT))):
                if uses:
                    self.assertIn("Labels.install(", text)


if __name__ == "__main__":
    unittest.main()
