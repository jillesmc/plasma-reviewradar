"""Time helpers. RADAR_NOW freezes the clock for tests."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def now() -> datetime:
    frozen = os.environ.get("RADAR_NOW")
    if frozen:
        return parse_iso(frozen)
    return datetime.now(timezone.utc).replace(microsecond=0)


def seconds_since(moment: str | None, current: datetime) -> float | None:
    parsed = parse_iso(moment)
    if parsed is None:
        return None
    return (current - parsed).total_seconds()


def plus(current: datetime, seconds: float) -> datetime:
    return current + timedelta(seconds=seconds)
