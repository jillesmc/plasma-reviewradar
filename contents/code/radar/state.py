"""Per-instance StateStore.

One JSON file per host + login + widget instance. Every read-modify-write runs
under an exclusive fcntl.flock on `<state>.lock`; writes are atomic
(tmp + os.replace). A corrupt file is moved aside and treated as a first run.
A small per-instance pointer file remembers the last login and seq, so `act`
needs no gh call and `seq` stays monotonic across account switches.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from . import SCHEMA
from .clock import iso


def state_dir() -> Path:
    override = os.environ.get("RADAR_STATE_DIR")
    if override:
        return Path(override)
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(base) / "reviewradar"


def _safe(part: str) -> str:
    return re.sub(r"[^A-Za-z0-9._\[\]@-]", "_", str(part)) or "_"


def empty_state(host: str, login: str, instance: str) -> dict:
    return {
        "schema": SCHEMA,
        "host": host,
        "login": login,
        "instance": instance,
        "seq": 0,
        "scopeHash": None,
        "lastTickAt": None,
        "expectedTickAt": None,
        "catchUpPending": False,
        "notifications": {"etag": None, "pollInterval": 60, "lastCheckedAt": None, "unavailable": False,
                          "activityAt": None},
        "full": {"lastRunAt": None, "lastSuccessAt": None, "intervalOverride": None, "backoffUntil": None,
                 "lastManualAt": None},
        "rate": {"remaining": None, "limit": None, "resetAt": None, "lastCost": None},
        "items": {},
    }


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


class StateStore:
    def __init__(self, host: str, login: str, instance: str, directory: Path | None = None,
                 readonly: bool = False):
        self.readonly = readonly  # dry-run: never create, lock, move or write files
        self.host = host
        self.login = login
        self.instance = instance
        self.dir = Path(directory) if directory else state_dir()
        self.key = f"{_safe(host)}-{_safe(login)}-{_safe(instance)}"
        self.path = self.dir / f"{self.key}.json"
        self.lock_path = self.dir / f"{self.key}.json.lock"
        self.warnings: list[str] = []
        self.existed = False

    @contextlib.contextmanager
    def locked(self):
        if self.readonly:  # reads are safe without the lock: writes are atomic
            yield self
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.lock_path, "a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield self
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def load(self, now: datetime | None = None) -> dict:
        """Read the state. Missing or corrupt -> empty state (first run)."""
        self.existed = False
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return empty_state(self.host, self.login, self.instance)
        try:
            data = json.loads(text)
            if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("items"), dict):
                raise ValueError("unexpected state shape")
        except ValueError:
            if self.readonly:
                return empty_state(self.host, self.login, self.instance)
            stamp = (iso(now) if now else iso(datetime.now().astimezone())).replace(":", "")
            target = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
            os.replace(self.path, target)
            print(f"state corrupt, moved to {target}", file=sys.stderr)
            if "state_reset" not in self.warnings:
                self.warnings.append("state_reset")
            return empty_state(self.host, self.login, self.instance)
        self.existed = True
        base = empty_state(self.host, self.login, self.instance)
        for key, value in base.items():
            if isinstance(value, dict) and key != "items":
                data[key] = {**value, **(data.get(key) or {})}
            else:
                data.setdefault(key, value)
        return data

    def save(self, state: dict) -> None:
        if self.readonly:
            raise RuntimeError("read-only store")
        _atomic_write_json(self.path, state)

    def delete(self) -> bool:
        try:
            self.path.unlink()
            return True
        except FileNotFoundError:
            return False


# --------------------------------------------------------------------------
# per-instance pointer: last login and last seq for host + instance


def pointer_path(host: str, instance: str, directory: Path | None = None) -> Path:
    return (Path(directory) if directory else state_dir()) / f"{_safe(host)}-{_safe(instance)}.instance.json"


def read_pointer(host: str, instance: str, directory: Path | None = None) -> dict:
    try:
        data = json.loads(pointer_path(host, instance, directory).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def write_pointer(host: str, instance: str, login: str, seq: int, directory: Path | None = None) -> None:
    current = read_pointer(host, instance, directory)
    seq = max(int(current.get("seq") or 0), int(seq))
    _atomic_write_json(pointer_path(host, instance, directory), {"login": login, "seq": seq})
