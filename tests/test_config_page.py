"""Plasma 6 settings pages: Notifications and the system mute (IT-305, US-307), Favorites (IT-506,
IT-507, US-505).

Runs tests/plasma6/ in Qt 6 qmltestrunner with a fake pw-metadata and a fake
canberra-gtk-play first on PATH, and private runtime and state directories, so nothing here
can reach the user's sound server or state. Skipped where Qt 6 or the Plasma 6 QML modules
are missing.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import FAKE_GH, RADAR, ROOT

RUNNER = Path("/usr/lib/qt6/bin/qmltestrunner")
QML_DIRS = [Path("/usr/lib/qt6/qml"), Path("/usr/lib64/qt6/qml"), *Path("/usr/lib").glob("*-linux-gnu/qt6/qml")]
MODULES = ("org/kde/kcmutils", "org/kde/kirigami", "org/kde/plasma/plasma5support")


def missing():
    if not RUNNER.is_file():
        return f"{RUNNER} is not installed"
    for module in MODULES:
        if not any((d / module / "qmldir").is_file() for d in QML_DIRS):
            return f"{module.replace('/', '.')} is not installed"
    return None


class SettingsPages(unittest.TestCase):
    def setUp(self):
        reason = missing()
        if reason:
            self.skipTest(reason)
        self.root = Path(tempfile.mkdtemp(prefix="config-page-"))
        self.addCleanup(shutil.rmtree, str(self.root), True)
        for name in ("bin", "home", "runtime", "state"):
            (self.root / name).mkdir(mode=0o700)
        shutil.copy(ROOT / "tests" / "fake_pw_metadata.sh", self.root / "bin" / "pw-metadata")
        player = self.root / "bin" / "canberra-gtk-play"
        player.write_text(f'#!/bin/sh\necho "$*" >>"{self.root}/played"\n')
        player.chmod(0o755)
        keep = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL", "TMPDIR")}
        self.env = dict(keep, PATH=f"{self.root / 'bin'}:{os.environ['PATH']}", FAKE_PW_STATE=str(self.root / "mute"),
                        HOME=str(self.root / "home"), XDG_RUNTIME_DIR=str(self.root / "runtime"),
                        DBUS_SESSION_BUS_ADDRESS=f"unix:path={self.root}/no-bus", RADAR_DND="0",
                        RADAR_STATE_DIR=str(self.root / "state"), RADAR_GH=str(FAKE_GH), RADAR_FAKE_SCENARIO="scenario_mixed",
                        PYTHONDONTWRITEBYTECODE="1", QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                        QT_QUICK_CONTROLS_STYLE="org.kde.desktop")

    def run_page_test(self, page, test, **env):
        proc = subprocess.run([str(RUNNER), "-input", str(ROOT / "tests" / "plasma6" / test)], env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=120)
        log = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, log)
        self.assertNotIn(f"contents/ui/{page}:", log)  # no QML warning from the page
        return log

    def test_it305_system_mute_message(self):
        log = self.run_page_test("configNotifications.qml", "tst_config_notifications.qml")
        self.assertEqual(len((self.root / "played").read_text().splitlines()), 5, log)  # every Test reached the fake

    def test_it506_it507_favorites(self):
        subprocess.run([sys.executable, str(RADAR), "poll", "--host", "github.com", "--instance", "1", "--force"],
                       env=self.env, check=True, capture_output=True, timeout=60)
        log = self.run_page_test("configFavorites.qml", "tst_config_favorites.qml",
                                 QML_IMPORT_PATH=str(ROOT / "docker" / "plasma5" / "config-smoke" / "imports"))
        self.assertNotIn("contents/ui/FavoritesEditor.qml:", log)


if __name__ == "__main__":
    unittest.main()
