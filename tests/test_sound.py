"""Sound source resolution. Spec: Business Rules › Notifications and sound; ADR-004; US-018."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import RADAR

from radar import sound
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
            self.assertEqual(out, {"available": True, "player": str(fake), "dnd": False, "muted": None})

            out = self.run_check("--event", "message-attention", path=str(without))
            self.assertEqual(out, {"available": False, "player": None, "dnd": False, "muted": None})

            out = self.run_check("--file", "/nope.oga", path=str(with_player))
            self.assertEqual(out["file"], "/nope.oga")
            self.assertFalse(out["fileOk"])

            ping = Path(tmp, "ping.oga")
            ping.write_bytes(b"OggS")
            out = self.run_check("--file", str(ping), path=str(without))
            self.assertEqual((out["available"], out["file"], out["fileOk"]), (False, str(ping), True))

    def test_file_path_is_expanded_and_dnd_reported(self):
        with tempfile.TemporaryDirectory() as empty:  # PATH: never the host's pw-metadata
            env = dict(os.environ, HOME="/home/u", RADAR_DND="1", PATH=empty)
            proc = subprocess.run([sys.executable, str(RADAR), "check-sound", "--file", "~/sounds/ping.oga"], env=env,
                                  capture_output=True, text=True, timeout=30)
        out = json.loads(proc.stdout)
        self.assertEqual((out["file"], out["fileOk"], out["dnd"]), ("/home/u/sounds/ping.oga", False, True))

    def test_event_or_file_required(self):
        proc = subprocess.run([sys.executable, str(RADAR), "check-sound"], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--event", proc.stderr)


class NotificationsMuted(unittest.TestCase):
    """UT-311 (US-307): `muted` from a fake `pw-metadata`, the only program on PATH."""

    KEY = "restore.stream.Output/Audio.media.role:Notification"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name)
        patch = mock.patch.dict(os.environ, {"PATH": tmp.name})
        patch.start()
        self.addCleanup(patch.stop)

    def fake(self, body):
        # Anything but the read-only listing fails (EC-2: the widget never writes).
        path = self.bin / "pw-metadata"
        path.write_text(f'#!/bin/sh\n[ "$*" = "-n route-settings" ] || exit 64\n{body}\n')
        path.chmod(0o755)

    def answer(self, value, key=KEY, code=0):
        """notifications_muted() when the listing holds `value` for `key`, as pw-metadata prints it."""
        self.fake(f"""cat() {{ while IFS= read -r line; do printf '%s\\n' "$line"; done; }}
cat <<'EOF'
Found "route-settings" metadata 41
update: id:0 key:'restore.stream.Output/Audio.media.role:Music' value:'{{ "mute": true }}' type:'Spa:String:JSON'
update: id:0 key:'{key}' value:'{value}' type:'Spa:String:JSON'
EOF
exit {code}""")
        return sound.notifications_muted()

    def test_ut311_saved_state(self):
        for value, expected in (
                ('{ "mute": true, "volumes": [ 1.000000, 1.000000 ], "channels": [ "FL", "FR" ] }', True),
                ('{ "mute": false, "volumes": [ 1.000000, 1.000000 ], "channels": [ "FL", "FR" ] }', False),
                ('{ "mute": false, "volumes": [ 0.000000, 0.000000 ], "channels": [ "FL", "FR" ] }', True),
                ('{ "mute": false, "volumes": [ 0.000000, 0.500000 ], "channels": [ "FL", "FR" ] }', False),
                ('{ "mute": false }', False)):
            with self.subTest(value=value):
                self.assertIs(self.answer(value), expected)

    def test_ut311_unknown_is_none(self):
        for value in ('{ "mute": tr', "", "[ true ]", "{ }", '{ "mute": "true" }', '{ "mute": false, "volumes": "0" }'):
            with self.subTest(value=value):
                self.assertIsNone(self.answer(value))
        self.assertIsNone(self.answer('{ "mute": true }', key="restore.stream.Input/Audio.media.role:Notification"))
        self.assertIsNone(self.answer('{ "mute": true }', code=1))

    def test_ut311_missing_tool_and_timeout(self):
        self.assertIsNone(sound.notifications_muted())  # empty PATH
        self.fake("exec /bin/sleep 30")
        with mock.patch.object(sound, "MUTE_TIMEOUT", 0.2):
            self.assertIsNone(sound.notifications_muted())

    def test_ut311_check_sound_reports_it(self):
        self.assertIs(self.answer('{ "mute": true }'), True)
        self.assertIs(sound.check_sound()["muted"], True)


if __name__ == "__main__":
    unittest.main()


class ListSounds(unittest.TestCase):
    """`list-sounds` (_dx.md CLI): sound-theme files across the XDG data dirs, for the settings picker."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.home, self.sys, self.cfg = root / "home-data", root / "usr-share", root / "config"
        self.cfg.mkdir()
        self.sounds(self.sys, "ocean", "message-attention.oga", "bell.oga", "bell.oga.license", "dialog-warning.oga")
        self.sounds(self.sys, "freedesktop", "bell.oga", "message.oga", "complete.oga")
        self.sounds(self.home, "ocean", "bell.ogg")  # a user override wins over the system file
        (self.sys / "sounds" / "README").write_text("x")

    def sounds(self, base, theme, *names):
        stereo = base / "sounds" / theme / "stereo"
        stereo.mkdir(parents=True, exist_ok=True)
        for name in names:
            (stereo / name).write_bytes(b"OggS")
        return stereo

    def env(self, **extra):
        env = {"XDG_DATA_HOME": str(self.home), "XDG_DATA_DIRS": str(self.sys), "XDG_CONFIG_HOME": str(self.cfg),
               "XDG_CONFIG_DIRS": str(self.cfg / "none")}
        env.update(extra)
        return env

    def test_ut124_default_chain_dedupes_and_sorts(self):
        """UT-124: no KDE theme set -> ocean then freedesktop; deduped by id (theme order, then data dir order),
        sorted by id; .license and other files skipped; every id stored as event:<id>; folder = ocean stereo."""
        from radar.sound import list_sounds
        out = list_sounds(self.env())
        self.assertEqual((out["theme"], out["themes"]), ("ocean", ["ocean", "freedesktop"]))
        self.assertEqual([s["id"] for s in out["sounds"]],
                         ["bell", "complete", "dialog-warning", "message", "message-attention"])
        by_id = {s["id"]: s for s in out["sounds"]}
        self.assertEqual(by_id["bell"]["file"], str(self.home / "sounds" / "ocean" / "stereo" / "bell.ogg"))
        self.assertEqual((by_id["complete"]["theme"], by_id["complete"]["source"]), ("freedesktop", "event:complete"))
        self.assertEqual(by_id["message-attention"]["source"], "event:message-attention")
        self.assertEqual(out["folder"], str(self.home / "sounds" / "ocean" / "stereo"))

    def test_ut125_kde_theme_first_with_inherits(self):
        """UT-125: kdeglobals [Sounds] Theme=mine (inherits ocean) -> mine, ocean, freedesktop; mine's files win;
        ocean ids stay event ids (inherited); a theme outside the chain cannot be resolved by the player, so with
        Theme=other (no inherits) ocean-only sounds are stored as file:<path>."""
        from radar.sound import list_sounds
        mine = self.sounds(self.sys, "mine", "bell.wav", "ding.flac")
        (mine.parent / "index.theme").write_text("[Sound Theme]\nName=Mine\nInherits=ocean\n")
        (self.cfg / "kdeglobals").write_text("[General]\nColorScheme=X\n\n[Sounds]\nTheme=mine\n")
        out = list_sounds(self.env())
        self.assertEqual(out["themes"], ["mine", "ocean", "freedesktop"])
        by_id = {s["id"]: s for s in out["sounds"]}
        self.assertEqual((by_id["bell"]["theme"], by_id["ding"]["source"]), ("mine", "event:ding"))
        self.assertEqual(by_id["message-attention"]["source"], "event:message-attention")
        self.assertEqual(out["folder"], str(mine))
        self.sounds(self.sys, "other", "pop.oga")
        (self.cfg / "kdeglobals").write_text("[Sounds]\nTheme=other\n")
        out = list_sounds(self.env())
        by_id = {s["id"]: s for s in out["sounds"]}
        self.assertEqual(out["themes"], ["other", "ocean", "freedesktop"])
        self.assertEqual(by_id["pop"]["source"], "event:pop")
        self.assertEqual(by_id["dialog-warning"]["source"],
                         "file:" + str(self.sys / "sounds" / "ocean" / "stereo" / "dialog-warning.oga"))
        self.assertEqual(by_id["complete"]["source"], "event:complete")  # freedesktop is always resolvable

    def test_ut126_unsafe_theme_and_nothing_installed(self):
        """UT-126: a theme name with a path is ignored; no sound dirs at all -> empty list, folder null."""
        from radar.sound import list_sounds
        (self.cfg / "kdeglobals").write_text("[Sounds]\nTheme=../../etc\n")
        self.assertEqual(list_sounds(self.env())["themes"], ["ocean", "freedesktop"])
        empty = Path(self.tmp.name) / "empty"
        out = list_sounds(self.env(XDG_DATA_HOME=str(empty), XDG_DATA_DIRS=str(empty / "x")))
        self.assertEqual((out["sounds"], out["folder"]), ([], None))

    def test_it028_cli(self):
        """IT-028: `radar.py list-sounds` prints the JSON document (exit 0) using the process XDG dirs."""
        env = dict(os.environ, **self.env())
        proc = subprocess.run([sys.executable, str(RADAR), "list-sounds"], env=env, capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(set(out), {"theme", "themes", "folder", "sounds"})
        self.assertEqual(len(out["sounds"]), 5)
        self.assertEqual(set(out["sounds"][0]), {"id", "theme", "file", "source"})
