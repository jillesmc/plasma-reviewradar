"""Sound source resolution. Spec: Business Rules › Notifications and sound; ADR-004; US-018."""

import os
import tempfile
import unittest

import helpers  # noqa: F401  (puts contents/code on sys.path)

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


if __name__ == "__main__":
    unittest.main()
