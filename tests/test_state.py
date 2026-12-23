"""StateStore unit tests. Spec: Safety Invariants 1, 11; Data Models."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from helpers import CODE

from radar.clock import parse_iso
from radar.state import StateStore


class StateStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_ut070_corrupt_moved_aside(self):
        """UT-070: '{not json' -> moved to *.corrupt-<ts>, empty state, warning state_reset."""
        store = StateStore("github.com", "octocat", "42", self.dir)
        store.path.write_text("{not json")
        state = store.load(parse_iso("2026-12-23T18:00:00Z"))
        self.assertEqual(state["items"], {})
        self.assertFalse(store.existed)
        self.assertIn("state_reset", store.warnings)
        self.assertFalse(store.path.exists())
        self.assertEqual(len(list(self.dir.glob("github.com-octocat-42.json.corrupt-*"))), 1)

    def test_ut071_account_switch_separate_files(self):
        """UT-071: a different login uses a different file; the old file is untouched."""
        octo = StateStore("github.com", "octocat", "42", self.dir)
        with octo.locked():
            state = octo.load()
            state["seq"] = 7
            octo.save(state)
        before = octo.path.read_text()
        alice = StateStore("github.com", "alice", "42", self.dir)
        with alice.locked():
            alice.save(alice.load())
        self.assertEqual(alice.path.name, "github.com-alice-42.json")
        self.assertEqual(octo.path.name, "github.com-octocat-42.json")
        self.assertEqual(octo.path.read_text(), before)

    def test_ut072_concurrent_increments(self):
        """UT-072: two processes read; sleep 0.2; write counter+1 under the lock -> counter == 2."""
        script = textwrap.dedent(f"""\
            import sys, time
            sys.path.insert(0, {str(CODE)!r})
            from radar.state import StateStore
            store = StateStore("github.com", "octocat", "42", {str(self.dir)!r})
            with store.locked():
                state = store.load()
                time.sleep(0.2)
                state["seq"] = state["seq"] + 1
                store.save(state)
        """)
        procs = [subprocess.Popen([sys.executable, "-c", script]) for _ in range(2)]
        for proc in procs:
            self.assertEqual(proc.wait(timeout=30), 0)
        store = StateStore("github.com", "octocat", "42", self.dir)
        self.assertEqual(store.load()["seq"], 2)

    def test_ut073_crash_before_replace(self):
        """UT-073: a crash between the temp write and os.replace leaves the original intact."""
        store = StateStore("github.com", "octocat", "42", self.dir)
        state = store.load()
        state["seq"] = 1
        store.save(state)
        original = store.path.read_text()
        state["seq"] = 2
        with mock.patch("radar.state.os.replace", side_effect=OSError("simulated crash")):
            with self.assertRaises(OSError):
                store.save(state)
        self.assertEqual(store.path.read_text(), original)
        self.assertEqual(json.loads(original)["seq"], 1)
        self.assertEqual([p.name for p in self.dir.iterdir() if p.suffix == ".tmp"], [])

    def test_instances_never_share_files(self):
        """Safety invariant 11: widget instances never share a state file."""
        a = StateStore("github.com", "octocat", "1", self.dir)
        b = StateStore("github.com", "octocat", "2", self.dir)
        self.assertNotEqual(a.path, b.path)
        self.assertNotEqual(a.lock_path, b.lock_path)

    def test_state_dir_env(self):
        """RADAR_STATE_DIR overrides ${XDG_STATE_HOME:-~/.local/state}/reviewradar."""
        with mock.patch.dict(os.environ, {"RADAR_STATE_DIR": str(self.dir / "x")}):
            self.assertEqual(StateStore("h", "l", "i").dir, self.dir / "x")
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.dir / "xdg")}):
            os.environ.pop("RADAR_STATE_DIR", None)
            self.assertEqual(StateStore("h", "l", "i").dir, self.dir / "xdg" / "reviewradar")


if __name__ == "__main__":
    unittest.main()
