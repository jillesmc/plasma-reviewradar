"""Sound source resolution, the `check-sound` probe (file and PATH checks only)
and the `list-sounds` theme scan.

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


# --------------------------------------------------------------------------
# list-sounds: the system sound themes, for the settings page picker

SOUND_EXTENSIONS = (".oga", ".ogg", ".wav", ".flac")
FALLBACK_THEMES = ("ocean", "freedesktop")  # Plasma's default theme, then the freedesktop base


def _ini_value(path: str, section: str, key: str) -> str | None:
    """`key` of `[section]` in a KDE/XDG ini file, or None. Tolerant of anything a strict parser rejects."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            current = None
            for line in fh:
                line = line.strip()
                if line.startswith("[") and line.endswith("]"):
                    current = line[1:-1]
                elif current == section and "=" in line:
                    name, _, value = line.partition("=")
                    if name.strip() == key:
                        return value.strip()
    except OSError:
        return None
    return None


def _config_dirs(env) -> list[str]:
    home = env.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return [home, *(d for d in (env.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d)]


def data_dirs(env=None) -> list[str]:
    """XDG_DATA_HOME first, then XDG_DATA_DIRS (spec defaults when unset)."""
    env = os.environ if env is None else env
    home = env.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    out = []
    for d in [home, *(env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]:
        if d and d not in out:
            out.append(d)
    return out


def kde_sound_theme(env=None) -> str | None:
    """`[Sounds] Theme` of the first kdeglobals that sets it (XDG config dirs order)."""
    env = os.environ if env is None else env
    for d in _config_dirs(env):
        value = _ini_value(os.path.join(d, "kdeglobals"), "Sounds", "Theme")
        if value:
            return value
    return None


def _inherited(theme: str, dirs: list[str]) -> list[str]:
    """`theme` followed by everything its index.theme inherits (first data dir that has one)."""
    order: list[str] = []
    pending = [theme]
    while pending:
        theme = pending.pop(0)
        if not _EVENT_ID.match(theme) or theme in order:
            continue
        order.append(theme)
        for d in dirs:
            inherits = _ini_value(os.path.join(d, "sounds", theme, "index.theme"), "Sound Theme", "Inherits")
            if inherits:
                pending.extend(t.strip() for t in inherits.split(",") if t.strip())
                break
    return order


def theme_chain(env=None) -> list[str]:
    """Themes to scan, in priority order: the KDE theme (Plasma's default `ocean` when unset)
    and what its index.theme inherits, then ocean and freedesktop. Plain directory names."""
    env = os.environ if env is None else env
    order = _inherited(kde_sound_theme(env) or FALLBACK_THEMES[0], data_dirs(env))
    for theme in FALLBACK_THEMES:
        if theme not in order:
            order.append(theme)
    return order


def list_sounds(env=None) -> dict:
    """`list-sounds` output (_dx.md CLI): every sound file under `sounds/<theme>/stereo` of the
    XDG data dirs, deduplicated by id (file name without extension; the first theme in
    theme_chain() wins, then the first data dir), sorted by id. Codes only: QML words them.

    Each entry's `source` is what the settings page stores: `event:<id>` when the player
    resolves the id by itself (the id lives in the KDE theme, what it inherits, or the
    freedesktop base: canberra-gtk-play follows the GTK sound theme, which Plasma keeps in
    sync with the KDE one), else `file:<path>`, so a sound found only in another theme
    still plays. `folder` is the first existing stereo directory of the chain, where the
    custom file dialog starts (else the first existing `sounds` directory, else null).
    """
    env = os.environ if env is None else env
    dirs = data_dirs(env)
    themes = theme_chain(env)
    resolvable = set(_inherited(kde_sound_theme(env) or FALLBACK_THEMES[0], dirs)) | {"freedesktop"}
    sounds: dict[str, dict] = {}
    folder = None
    for theme in themes:
        for d in dirs:
            stereo = os.path.join(d, "sounds", theme, "stereo")
            try:
                names = sorted(os.listdir(stereo))
            except OSError:
                continue
            folder = folder or stereo
            for name in names:
                stem, ext = os.path.splitext(name)
                path = os.path.join(stereo, name)
                if ext.lower() in SOUND_EXTENSIONS and _EVENT_ID.match(stem) and stem not in sounds \
                        and os.path.isfile(path):
                    source = f"event:{stem}" if theme in resolvable else f"file:{path}"
                    sounds[stem] = {"id": stem, "theme": theme, "file": path, "source": source}
    if folder is None:
        folder = next((os.path.join(d, "sounds") for d in dirs if os.path.isdir(os.path.join(d, "sounds"))), None)
    return {"theme": themes[0], "themes": themes, "folder": folder,
            "sounds": [sounds[k] for k in sorted(sounds)]}
