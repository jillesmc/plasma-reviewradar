"""Sound source resolution. Spec: Business Rules › Notifications and sound; ADR-004; US-018."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import RADAR

from radar.settings import parse_settings
from radar.sound import resolve_sound, source_for


class ResolveSound(unittest.TestCase):
    def test_ut037_missing_file_falls_back(self):
        """UT-037: file:/nope.oga missing -> the class's default theme sound + warning sound_file_missing."""
        self.assertEqual(resolve_sound("file:/nope.oga", "needs_me"), ("event", "message-attention", "sound_file_missing"))
        self.assertEqual(resolve_sound("file:/nope.oga", "changed"), ("event", "message-new-instant", "sound_file_missing"))
        self.assertEqual(resolve_sound("file:relative.oga", "waiting"), ("event", "message-sent-instant", "sound_file_missing"))

    def test_readable_file_and_event(self):
        with tempfile.NamedTemporaryFile(suffix=".oga") as fh:
            self.assertEqual(resolve_sound(f"file:{fh.name}", "needs_me"), ("file", fh.name, None))
            os.chmod(fh.name, 0)
            if os.geteuid() != 0:
                self.assertEqual(resolve_sound(f"file:{fh.name}")[2], "sound_file_missing")
        self.assertEqual(resolve_sound("event:bell", "changed"), ("event", "bell", None))

    def test_malformed_source_uses_default_silently(self):
        for bad in ("", None, "event:", "event:-x", "event:a b", "beep", "file:"):
            with self.subTest(bad=bad):
                kind, value, warning = resolve_sound(bad, "changed")
                self.assertEqual((kind, value), ("event", "message-new-instant"))
                self.assertIn(warning, (None, "sound_file_missing"))
        self.assertIsNone(resolve_sound("beep", "changed")[2])

    def test_defaults_per_class(self):
        settings = parse_settings({})
        self.assertEqual([resolve_sound(source_for(settings, c), c)[:2] for c in ("needs_me", "changed", "waiting")],
                         [("event", "message-attention"), ("event", "message-new-instant"),
                          ("event", "message-sent-instant")])
        self.assertFalse(settings.sound_waiting)



class CheckSoundCli(unittest.TestCase):
    """`radar.py check-sound` (_dx.md CLI), as the Notifications settings page runs it."""

    def run_check(self, *args, path):
        env = dict(os.environ, PATH=path, RADAR_DND="0")
        proc = subprocess.run([sys.executable, str(RADAR), "check-sound", *args], env=env,
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_it010_player_and_file(self):
        """IT-010: fake canberra-gtk-play on PATH -> available; PATH without it -> not; --file /nope.oga -> fileOk=false."""
        with tempfile.TemporaryDirectory() as tmp:
            with_player, without = Path(tmp, "with"), Path(tmp, "without")
            with_player.mkdir()
            without.mkdir()
            fake = with_player / "canberra-gtk-play"
            fake.write_text("#!/bin/sh\nexit 0\n")
            fake.chmod(0o755)

            out = self.run_check("--event", "message-attention", path=str(with_player))
            self.assertEqual(out, {"available": True, "player": str(fake), "dnd": False})

            out = self.run_check("--event", "message-attention", path=str(without))
            self.assertEqual(out, {"available": False, "player": None, "dnd": False})

            out = self.run_check("--file", "/nope.oga", path=str(with_player))
            self.assertEqual(out["file"], "/nope.oga")
            self.assertFalse(out["fileOk"])

            sound = Path(tmp, "ping.oga")
            sound.write_bytes(b"OggS")
            out = self.run_check("--file", str(sound), path=str(without))
            self.assertEqual((out["available"], out["file"], out["fileOk"]), (False, str(sound), True))

    def test_file_path_is_expanded_and_dnd_reported(self):
        env = dict(os.environ, HOME="/home/u", RADAR_DND="1")
        proc = subprocess.run([sys.executable, str(RADAR), "check-sound", "--file", "~/sounds/ping.oga"], env=env,
                              capture_output=True, text=True, timeout=30)
        out = json.loads(proc.stdout)
        self.assertEqual((out["file"], out["fileOk"], out["dnd"]), ("/home/u/sounds/ping.oga", False, True))

    def test_event_or_file_required(self):
        proc = subprocess.run([sys.executable, str(RADAR), "check-sound"], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--event", proc.stderr)


if __name__ == "__main__":
    unittest.main()
