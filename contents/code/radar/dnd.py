"""The only module that runs qdbus6. RADAR_DND=1/0 forces the reading."""

from __future__ import annotations

import os
import subprocess

COMMAND = [
    "qdbus6", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
    "org.freedesktop.DBus.Properties.Get", "org.freedesktop.Notifications", "Inhibited",
]


def inhibited() -> bool:
    """True when Do Not Disturb is on. Any failure counts as not inhibited."""
    forced = os.environ.get("RADAR_DND")
    if forced is not None and forced != "":
        return forced.strip().lower() in ("1", "true", "yes", "on")
    try:
        proc = subprocess.run(COMMAND, capture_output=True, text=True, timeout=2, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0 and proc.stdout.strip().lower() == "true"
