"""IT-305 (US-307): the Plasma 6 Notifications settings page and the system mute.

Runs tests/plasma6/ in Qt 6 qmltestrunner with a fake pw-metadata and a fake
canberra-gtk-play first on PATH, and a private runtime directory, so nothing here can
reach the user's sound server. Skipped where Qt 6 or the Plasma 6 QML modules are missing.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT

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


class NotificationsPage(unittest.TestCase):
    def test_it305_system_mute_message(self):
        reason = missing()
        if reason:
            self.skipTest(reason)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("bin", "home", "runtime"):
                (root / name).mkdir(mode=0o700)
            shutil.copy(ROOT / "tests" / "fake_pw_metadata.sh", root / "bin" / "pw-metadata")
            player = root / "bin" / "canberra-gtk-play"
            player.write_text(f'#!/bin/sh\necho "$*" >>"{root}/played"\n')
            player.chmod(0o755)
            keep = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL", "TMPDIR")}
            env = dict(keep, PATH=f"{root / 'bin'}:{os.environ['PATH']}", FAKE_PW_STATE=str(root / "mute"),
                       HOME=str(root / "home"), XDG_RUNTIME_DIR=str(root / "runtime"),
                       DBUS_SESSION_BUS_ADDRESS=f"unix:path={root}/no-bus", RADAR_DND="0",
                       PYTHONDONTWRITEBYTECODE="1", QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                       QT_QUICK_CONTROLS_STYLE="org.kde.desktop")
            proc = subprocess.run([str(RUNNER), "-input", str(ROOT / "tests" / "plasma6")], env=env,
                                  capture_output=True, text=True, timeout=120)
            log = proc.stdout + proc.stderr
            self.assertEqual(proc.returncode, 0, log)
            self.assertNotIn("contents/ui/configNotifications.qml:", log)  # no QML warning from the page
            self.assertEqual(len((root / "played").read_text().splitlines()), 5, log)  # every Test reached the fake


if __name__ == "__main__":
    unittest.main()
