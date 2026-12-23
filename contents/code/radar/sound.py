"""Sound source resolution and the `check-sound` probe (file and PATH checks only).

A per-class source is `event:<theme sound id>` or `file:<absolute path>`
(KConfig sound*Source keys). QML plays the resolved source with
canberra-gtk-play; the backend only reports a missing file as a warning.
"""

from __future__ import annotations

import os
import re
import shutil

from .settings import Settings

DEFAULT_EVENTS = {"needs_me": "message-attention", "changed": "message-new-instant",
                  "waiting": "message-sent-instant"}
_EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def source_for(settings: Settings, cls: str) -> str:
    return {"needs_me": settings.sound_needs_me_source, "changed": settings.sound_changed_source,
            "waiting": settings.sound_waiting_source}.get(cls, "")


def resolve_sound(source: str | None, cls: str = "needs_me") -> tuple[str, str, str | None]:
    """(kind, value, warning) for a class's source.

    kind is "event" or "file". A missing or unreadable file falls back to the
    class's default theme sound with warning `sound_file_missing`; a malformed
    source falls back silently.
    """
    default = ("event", DEFAULT_EVENTS.get(cls, DEFAULT_EVENTS["needs_me"]), None)
    kind, _, value = str(source or "").partition(":")
    value = value.strip()
    if kind == "event" and _EVENT_ID.match(value):
        return "event", value, None
    if kind == "file" and value:
        path = os.path.expanduser(value)
        if os.path.isabs(path) and os.path.isfile(path) and os.access(path, os.R_OK):
            return "file", path, None
        return default[0], default[1], "sound_file_missing"
    return default


PLAYER = "canberra-gtk-play"


def check_sound(file: str | None = None, dnd_on: bool = False) -> dict:
    """`check-sound` output (_dx.md CLI): can sounds play here, and is a custom file usable?

    `available`/`player` come from PATH (the settings page disables the sound
    controls without a player); `file`/`fileOk` are added only for --file.
    --event needs no check of its own: theme ids resolve inside the player.
    """
    player = shutil.which(PLAYER)
    out = {"available": player is not None, "player": os.path.abspath(player) if player else None, "dnd": dnd_on}
    if file is not None:
        path = os.path.abspath(os.path.expanduser(file)) if file else ""
        out["file"] = path
        out["fileOk"] = bool(path) and os.path.isfile(path) and os.access(path, os.R_OK)
    return out
