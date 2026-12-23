"""Sound source resolution (pure apart from a file readability check).

A per-class source is `event:<theme sound id>` or `file:<absolute path>`
(KConfig sound*Source keys). QML plays the resolved source with
canberra-gtk-play; the backend only reports a missing file as a warning.
"""

from __future__ import annotations

import os
import re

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
