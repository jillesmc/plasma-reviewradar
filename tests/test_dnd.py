"""Do Not Disturb reading: qdbus6 (Plasma 6), qdbus / qdbus-qt5 fallback (Plasma 5), RADAR_DND override."""

import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401  (puts contents/code on sys.path)

from radar import dnd


class Inhibited(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bindir = Path(self.tmp.name)
        self.log = self.bindir / "calls.log"
        env = {k: v for k, v in os.environ.items() if k != "RADAR_DND"}
        env["PATH"] = str(self.bindir)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def fake(self, name, stdout="", code=0, sleep=0, executable=True):
        """A fake qdbus that logs `name argv...` and answers stdout/code."""
        path = self.bindir / name
        path.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import sys, time
            with open({str(self.log)!r}, "a") as fh:
                fh.write(" ".join([{name!r}] + sys.argv[1:]) + "\\n")
            time.sleep({sleep})
            sys.stdout.write({stdout!r})
            sys.exit({code})
            """))
        path.chmod(0o755 if executable else 0o644)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_qdbus6_is_used_when_installed(self):
        self.fake("qdbus6", "true\n")
        self.fake("qdbus", "false\n")
        self.assertTrue(dnd.inhibited())
        self.assertEqual(self.calls(), [" ".join(["qdbus6", *dnd.ARGS])])

    def test_qdbus_is_used_when_qdbus6_is_missing(self):
        """Plasma 5: only Qt 5's qdbus is installed; same property call."""
        self.fake("qdbus", "true\n")
        self.assertTrue(dnd.inhibited())
        self.assertEqual(self.calls(), [" ".join(["qdbus", *dnd.ARGS])])
        self.fake("qdbus", "false\n")
        self.assertFalse(dnd.inhibited())

    def test_qdbus_qt5_is_used_when_qdbus6_and_qdbus_are_missing(self):
        """Fedora/openSUSE name Qt 5's qdbus qdbus-qt5; same property call."""
        self.fake("qdbus-qt5", "true\n")
        self.assertTrue(dnd.inhibited())
        self.assertEqual(self.calls(), [" ".join(["qdbus-qt5", *dnd.ARGS])])
        self.fake("qdbus-qt5", "false\n")
        self.assertFalse(dnd.inhibited())

    def test_program_order(self):
        """qdbus6, then qdbus, then qdbus-qt5: the first installed name answers."""
        self.assertEqual(dnd.PROGRAMS, ("qdbus6", "qdbus", "qdbus-qt5"))
        self.fake("qdbus", "true\n")
        self.fake("qdbus-qt5", "false\n")
        self.assertTrue(dnd.inhibited())
        self.assertEqual([c.split()[0] for c in self.calls()], ["qdbus"])

    def test_neither_installed_is_not_inhibited(self):
        self.assertFalse(dnd.inhibited())

    def test_qdbus6_answer_is_final(self):
        """qdbus6 ran: its answer stands, even 'false' or a failure; qdbus is not tried."""
        self.fake("qdbus", "true\n")
        self.fake("qdbus6", "false\n")
        self.assertFalse(dnd.inhibited())
        self.fake("qdbus6", "", code=1)
        self.assertFalse(dnd.inhibited())
        self.assertEqual([c.split()[0] for c in self.calls()], ["qdbus6", "qdbus6"])

    def test_qdbus6_not_executable_does_not_fall_back(self):
        """Only a missing qdbus6 falls back; any other OSError counts as not inhibited."""
        if os.geteuid() == 0:
            self.skipTest("root can exec a file without the x bit")
        self.fake("qdbus6", "true\n", executable=False)
        self.fake("qdbus", "true\n")
        self.assertFalse(dnd.inhibited())
        self.assertEqual(self.calls(), [])

    def test_qdbus6_timeout_does_not_fall_back(self):
        self.fake("qdbus6", "true\n", sleep=5)
        self.fake("qdbus", "true\n")
        self.assertFalse(dnd.inhibited())
        self.assertEqual([c.split()[0] for c in self.calls()], ["qdbus6"])

    def test_radar_dnd_override_runs_nothing(self):
        self.fake("qdbus6", "false\n")
        with mock.patch.dict(os.environ, {"RADAR_DND": "1"}):
            self.assertTrue(dnd.inhibited())
        with mock.patch.dict(os.environ, {"RADAR_DND": "off"}):
            self.assertFalse(dnd.inhibited())
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
