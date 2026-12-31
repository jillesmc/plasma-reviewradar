"""IT-505 (US-501, US-502): main.qml stores the favorites and the star, and reads them back.

Runs the real package in plasmoidviewer, offscreen, with a private home, session bus and state
directory and tests/fake_gh.py, so nothing here can reach the user's session. A copy of the package
gets a driver at the end of main.qml, which asks through the signals of the real popup and logs what
is stored. On Plasma 5.27 the same test runs on the built Plasma 5 package. Skipped without
plasmoidviewer.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import FAKE_GH, ROOT

# The system's own tools first: another dbus-run-session on PATH (Conda has one) may not work.
PATH = os.pathsep.join(["/usr/bin", os.environ.get("PATH", "")])

DRIVER = """
    property var driverSteps: %s
    Timer {
        interval: 100
        running: true
        repeat: true
        onTriggered: {
            const popup = %s;
            if (!popup || !root.loaded)
                return;
            const shown = {};
            root.filterView.visible.forEach(item => shown[item.repo] = true);
            console.log("DRIVER " + JSON.stringify({
                repos: Filters.normalizeFavorites(Plasmoid.configuration.favoriteRepos),
                only: Plasmoid.configuration.favoritesOnly,
                star: popup.favoritesOnly,
                hidden: root.filterView.hidden > 0,
                shown: Object.keys(shown)
            }));
            if (root.driverSteps.length === 0) {
                console.log("DRIVER done");
                running = false;
                return;
            }
            const step = root.driverSteps[0];
            root.driverSteps = root.driverSteps.slice(1);
            if (step[0] === "star")
                popup.favoritesOnlyRequested(step[1]);
            else if (step[0] === "favorite")
                popup.toggleFavorite(step[1]);
            else
                Plasmoid.configuration.favoriteRepos = step[1]; // the settings dialog
        }
    }
}
"""


def viewer_major():
    """Major Plasma version of plasmoidviewer, or None without it."""
    viewer = shutil.which("plasmoidviewer", path=PATH)
    if not viewer or not shutil.which("dbus-run-session", path=PATH):
        return None
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    out = subprocess.run([viewer, "--version"], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         universal_newlines=True, timeout=30).stdout
    found = re.search(r"(\d+)\.\d+", out)
    return int(found.group(1)) if found else None


class FavoritesInMain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.major = viewer_major()
        if cls.major not in (5, 6):
            raise unittest.SkipTest("plasmoidviewer (Plasma 5 or 6) or dbus-run-session is not installed")
        cls.tmp = Path(tempfile.mkdtemp(prefix="favorites-main-"))
        cls.addClassCleanup(shutil.rmtree, str(cls.tmp), True)
        cls.package = cls.tmp / "base"
        if cls.major == 5:
            subprocess.run([sys.executable, str(ROOT / "tools" / "plasma5.py"), "build", "--out", str(cls.package)],
                           check=True, stdout=subprocess.DEVNULL, timeout=120)
        else:
            cls.package.mkdir()
            shutil.copy(str(ROOT / "metadata.json"), str(cls.package))
            shutil.copytree(str(ROOT / "contents"), str(cls.package / "contents"))

    def drive(self, name, steps, defaults=None):
        """States before each step and after the last one."""
        home = self.tmp / name
        for sub in ("home", "state", "runtime"):
            (home / sub).mkdir(parents=True, mode=0o700)
        package = home / "package"
        shutil.copytree(str(self.package), str(package))
        main = package / "contents" / "ui" / "main.qml"
        text = main.read_text(encoding="utf-8").rstrip()
        self.assertTrue(text.endswith("}"))
        popup = "Plasmoid.fullRepresentationItem" if self.major == 5 else "root.fullRepresentationItem"
        main.write_text(text[:-1] + DRIVER % (json.dumps(steps), popup), encoding="utf-8")
        # Stored settings of an earlier session: plasmoidviewer drops a prepared configuration.
        xml = package / "contents" / "config" / "main.xml"
        text = xml.read_text(encoding="utf-8")
        for key, value in (defaults or {}).items():
            text, count = re.subn(r'(<entry name="%s"[^>]*>.*?<default>)[^<]*' % key,
                                  lambda m: m.group(1) + value, text, count=1, flags=re.S)
            self.assertEqual(count, 1, key)
        xml.write_text(text, encoding="utf-8")

        env = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL", "QT_SELECT")}
        env.update(PATH=PATH, HOME=str(home / "home"), XDG_RUNTIME_DIR=str(home / "runtime"), XDG_CONFIG_HOME=str(home / "home/.config"),
                   XDG_DATA_HOME=str(home / "home/.local/share"), XDG_CACHE_HOME=str(home / "home/.cache"),
                   XDG_STATE_HOME=str(home / "home/.local/state"), QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                   QT_FORCE_STDERR_LOGGING="1", RADAR_GH=str(FAKE_GH), RADAR_FAKE_SCENARIO="scenario_mixed",
                   RADAR_STATE_DIR=str(home / "state"), RADAR_DND="1", PYTHONDONTWRITEBYTECODE="1")
        log = home / "log"
        with open(str(log), "wb") as out:
            proc = subprocess.Popen(["dbus-run-session", "--", "sh", "-c",
                                     'plasmoidviewer -s 1000x800 -a "$1" & viewer=$!; '
                                     'tail -n +1 -f "$2" | grep -q -m1 "DRIVER done"; kill $viewer; wait $viewer',
                                     "sh", str(package), str(log)],
                                    env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                pass
            finally:
                try:
                    os.killpg(proc.pid, 9)
                except ProcessLookupError:
                    pass
                proc.wait()
        text = log.read_text(encoding="utf-8", errors="replace")
        self.assertIn("DRIVER done", text)
        self.assertNotRegex(text, r"package/contents/ui/\w+\.qml:\d+.*(Error|loop)")
        return [json.loads(m) for m in re.findall(r"DRIVER (\{.*\})", text)]

    def test_it505_stores_both_keys_and_turns_the_star_off(self):
        states = self.drive("store", [["favorite", "acme/api"], ["star", True], ["favorite", "acme/web"],
                                      ["favorite", "ACME/web"], ["favorite", "ACME/Api"], ["favorite", "acme/api"],
                                      ["star", True], ["settings", []]])
        stored = [(s["repos"], s["only"], s["star"], s["hidden"]) for s in states]
        self.assertEqual(stored, [
            ([], False, False, False),
            (["acme/api"], False, False, False),
            (["acme/api"], True, True, True),
            (["acme/api", "acme/web"], True, True, True),
            (["acme/api"], True, True, True),
            ([], False, False, False),            # the last favorite removed from the popup
            (["acme/api"], False, False, False),  # a new one does not turn the star on again
            (["acme/api"], True, True, True),
            ([], False, False, False),            # the last favorite removed in the settings
        ])
        self.assertEqual(states[2]["shown"], ["acme/api"])
        self.assertGreater(len(states[0]["shown"]), 1)
        self.assertEqual(states[5]["shown"], states[0]["shown"])

    def test_it505_a_new_load_restores_the_star(self):
        state, = self.drive("restore", [], {"favoriteRepos": "acme/api", "favoritesOnly": "true"})
        self.assertEqual((state["only"], state["star"], state["shown"]), (True, True, ["acme/api"]))

    def test_it505_a_star_without_favorites_is_stored_as_off(self):
        state, = self.drive("empty", [], {"favoriteRepos": "acme", "favoritesOnly": "true"})
        self.assertEqual((state["repos"], state["only"], state["star"], state["hidden"]), ([], False, False, False))


if __name__ == "__main__":
    unittest.main()
