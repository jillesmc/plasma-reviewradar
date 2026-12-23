"""Settings passed by QML as one --settings JSON object (keys of _dx.md KConfig).

Missing keys take their defaults; out-of-range values are clamped, so a
hand-edited config can never break the rate rules. The backend stores no
settings, only their scopeHash.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

NOTIFICATIONS_INTERVAL_RANGE = (60, 600)
FULL_INTERVAL_RANGE = (120, 3600)
# excludedRepos entry: owner or owner/repo (same rule as the Scope page, US-022.EC-1).
# Anything else is dropped, so a hand-edited entry can never inject search qualifiers.
EXCLUSION_RE = re.compile(r"^[A-Za-z0-9-]+(/[A-Za-z0-9._-]+)?$")


@dataclass(frozen=True)
class Settings:
    gh_host: str = "github.com"
    notifications_interval: int = 60
    full_interval: int = 180
    include_team_requests: bool = False
    include_drafts: bool = False
    include_assigned: bool = True
    excluded_repos: tuple[str, ...] = ()
    bots_as_humans: tuple[str, ...] = ()
    notify_needs_me: bool = True
    notify_changed: bool = False
    notify_waiting: bool = False
    sound_needs_me: bool = True
    sound_changed: bool = True
    sound_waiting: bool = False
    sound_needs_me_source: str = "event:message-attention"
    sound_changed_source: str = "event:message-new-instant"
    sound_waiting_source: str = "event:message-sent-instant"


# camelCase KConfig key -> (attribute, kind)
_KEYS = {
    "ghHost": ("gh_host", "str"),
    "notificationsInterval": ("notifications_interval", "int"),
    "fullInterval": ("full_interval", "int"),
    "includeTeamRequests": ("include_team_requests", "bool"),
    "includeDrafts": ("include_drafts", "bool"),
    "includeAssigned": ("include_assigned", "bool"),
    "excludedRepos": ("excluded_repos", "list"),
    "botsAsHumans": ("bots_as_humans", "list"),
    "notifyNeedsMe": ("notify_needs_me", "bool"),
    "notifyChanged": ("notify_changed", "bool"),
    "notifyWaiting": ("notify_waiting", "bool"),
    "soundNeedsMe": ("sound_needs_me", "bool"),
    "soundChanged": ("sound_changed", "bool"),
    "soundWaiting": ("sound_waiting", "bool"),
    "soundNeedsMeSource": ("sound_needs_me_source", "str"),
    "soundChangedSource": ("sound_changed_source", "str"),
    "soundWaitingSource": ("sound_waiting_source", "str"),
}


def _clamp(value: int, bounds: tuple[int, int]) -> int:
    low, high = bounds
    return max(low, min(high, value))


def _as_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off", ""):
            return False
    return default


def _as_int(value, default: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_list(value) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple)):
        return ()
    cleaned = []
    for entry in value:
        text = str(entry).strip()
        if text and text not in cleaned:
            cleaned.append(text)
    return tuple(cleaned)


def parse_settings(raw: dict | None) -> Settings:
    """Build Settings from the --settings object, with defaults and clamping."""
    raw = raw or {}
    defaults = Settings()
    values = {}
    for key, (attr, kind) in _KEYS.items():
        default = getattr(defaults, attr)
        if key not in raw:
            continue
        value = raw[key]
        if kind == "bool":
            values[attr] = _as_bool(value, default)
        elif kind == "int":
            values[attr] = _as_int(value, default)
        elif kind == "list":
            values[attr] = _as_list(value)
            if attr == "excluded_repos":
                values[attr] = tuple(e for e in values[attr] if EXCLUSION_RE.match(e))
        else:
            values[attr] = str(value).strip() or default
    values["notifications_interval"] = _clamp(
        values.get("notifications_interval", defaults.notifications_interval), NOTIFICATIONS_INTERVAL_RANGE
    )
    values["full_interval"] = _clamp(values.get("full_interval", defaults.full_interval), FULL_INTERVAL_RANGE)
    return Settings(**values)


def scope_hash(settings: Settings) -> str:
    """Hash of the scope settings: a change rebaselines newly in-scope ids."""
    payload = {
        "includeTeamRequests": settings.include_team_requests,
        "includeDrafts": settings.include_drafts,
        "includeAssigned": settings.include_assigned,
        "excludedRepos": sorted(r.lower() for r in settings.excluded_repos),
        "botsAsHumans": sorted(b.lower() for b in settings.bots_as_humans),
    }
    return hashlib.sha1(json.dumps(payload, sort_keys=True).encode()).hexdigest()
