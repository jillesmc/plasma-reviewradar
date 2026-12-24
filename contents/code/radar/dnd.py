"""The only module that runs qdbus. RADAR_DND=1/0 forces the reading.

Plasma 6 ships qdbus6; Plasma 5 desktops ship only Qt 5's qdbus. qdbus6 is tried
first; qdbus only when qdbus6 is not installed.
"""

from __future__ import annotations

import os
import subprocess

PROGRAMS = ("qdbus6", "qdbus")
ARGS = [
    "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
    "org.freedesktop.DBus.Properties.Get", "org.freedesktop.Notifications", "Inhibited",
]


def inhibited() -> bool:
    """True when Do Not Disturb is on. Any failure counts as not inhibited."""
    forced = os.environ.get("RADAR_DND")
    if forced is not None and forced != "":
        return forced.strip().lower() in ("1", "true", "yes", "on")
    for program in PROGRAMS:
        try:
            proc = subprocess.run([program, *ARGS], capture_output=True, text=True, timeout=2,
                                  stdin=subprocess.DEVNULL)
        except FileNotFoundError:
            continue  # not installed: try the next name
        except (OSError, subprocess.SubprocessError):
            return False
        return proc.returncode == 0 and proc.stdout.strip().lower() == "true"
    return False
