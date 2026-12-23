"""Two-phase poll, act verbs and snapshot assembly.

Poll:
  1. under the lock: read state, assign seq, plan the tick, record the attempt;
  2. without the lock: every gh call, sharing one 25 s deadline;
  3. under the lock again: re-read state, merge only GitHub-derived fields,
     classify + diff against the state just read, write atomically;
  4. print the snapshot.
No network call ever runs while the lock is held.
"""

from __future__ import annotations

import copy
import json
import sys
import time
from dataclasses import dataclass

from . import SCHEMA, clock, dnd, gh
from .classify import normalize
from .diff import DiffResult, Fetched, absent_ids, apply_seen, empty_events, merge_poll, reconcile
from .settings import Settings
from .state import StateStore, empty_state, read_pointer, write_pointer


@dataclass(frozen=True)
class TickPlan:
    run_full: bool
    notifications: str = "skip"  # S3 adds the /notifications check


def plan_tick(state: dict, now, settings: Settings, force: bool = False) -> TickPlan:
    """Minimal full-interval gate (S1). S3 extends it with notifications, the
    early trigger, the 60 s gap, rate-limit modes and the manual minimum."""
    since = clock.seconds_since(state.get("full", {}).get("lastRunAt"), now)
    run_full = force or since is None or since >= settings.full_interval
    return TickPlan(run_full=run_full)


def next_poll_at(state: dict, now, settings: Settings) -> str:
    last = clock.parse_iso(state.get("full", {}).get("lastRunAt"))
    due = clock.plus(last, settings.full_interval) if last else now
    if due <= now:
        due = clock.plus(now, settings.notifications_interval)
    return clock.iso(due)


def _next_seq(state: dict, host: str, instance: str, store: StateStore) -> int:
    pointer = read_pointer(host, instance, store.dir)
    return max(int(state.get("seq") or 0), int(pointer.get("seq") or 0)) + 1


def _rate_view(state: dict) -> dict:
    rate = state.get("rate") or {}
    return {"remaining": rate.get("remaining"), "limit": rate.get("limit"), "resetAt": rate.get("resetAt"),
            "lastCost": rate.get("lastCost"), "mode": "normal"}


def build_snapshot(*, seq: int, host: str, login: str | None, instance: str, state: dict, result: DiffResult | None,
                   now, settings: Settings, source: str, notifications: str, dnd_on: bool,
                   events: dict | None = None, warnings=(), error: dict | None = None,
                   fetched_at: str | None = None) -> dict:
    counts = (result.counts if result else
              {"needs_me": 0, "changed": 0, "anyChanged": 0, "waiting": 0, "snoozed": 0, "muted": 0, "out_of_scope": 0})
    return {
        "schema": SCHEMA,
        "seq": seq,
        "ok": error is None,
        "host": host,
        "account": login,
        "instance": instance,
        "fetchedAt": fetched_at or state.get("full", {}).get("lastSuccessAt"),
        "source": source,
        "notifications": notifications,
        "nextPollAt": (error or {}).get("retryAt") or next_poll_at(state, now, settings),
        "rate": _rate_view(state),
        "dnd": dnd_on,
        "counts": counts,
        "truncated": list(state.get("truncated") or []),
        "items": result.visible if result else [],
        "silenced": result.silenced if result else {"muted": [], "snoozed": []},
        "events": events or empty_events(),
        "warnings": list(dict.fromkeys(warnings)),
        "error": error,
    }


def _error(err: gh.GhError, state: dict, now, settings: Settings) -> dict:
    return {
        "code": err.code,
        "cachedAt": state.get("full", {}).get("lastSuccessAt"),
        "retryAt": clock.iso(clock.plus(now, err.retry_after or settings.notifications_interval)),
        "detail": err.detail,
    }


def _log(**fields) -> None:
    print("poll " + " ".join(f"{k}={'' if v is None else v}" for k, v in fields.items()), file=sys.stderr)


# --------------------------------------------------------------------------
# fetch (phase 2, no lock held)


def fetch(host: str, login: str, settings: Settings, state: dict, deadline: gh.Deadline) -> Fetched:
    raw, rate = gh.search_all(host, gh.build_queries(settings.excluded_repos), deadline)
    nodes: dict = {}
    truncated: dict = {}
    for alias, page in raw.items():
        relation = gh.ALIAS_RELATION[alias]
        page_nodes = [n for n in page.get("nodes") or [] if n and n.get("id")]
        total = int(page.get("issueCount") or 0)
        if total > len(page_nodes):
            entry = truncated.setdefault(relation, {"relation": relation, "shown": 0, "total": 0})
            entry["shown"] += len(page_nodes)
            entry["total"] += total
        for raw_node in page_nodes:
            node = nodes.get(raw_node["id"]) or normalize(raw_node)
            if relation not in node["relations"]:
                node["relations"].append(relation)
            nodes[raw_node["id"]] = node
    for node in nodes.values():
        if "review_requested" in node["relations"] and "team_requested" in node["relations"]:
            node["relations"].remove("team_requested")
        node["relations"].sort()

    cut = list(truncated.values())
    lookups: dict = {}
    missing = absent_ids(state, set(nodes), cut)
    if missing:
        found, lookup_rate = gh.nodes(host, missing, login, deadline)
        lookups = {i: (normalize(n) if n else None) for i, n in found.items()}
        if lookup_rate:
            cost = (rate or {}).get("lastCost") or 0
            rate = {**lookup_rate, "lastCost": cost + (lookup_rate.get("lastCost") or 0)}
    return Fetched(nodes=nodes, lookups=lookups, truncated=cut, rate=rate)


# --------------------------------------------------------------------------
# poll


def _error_without_login(host: str, instance: str, settings: Settings, err: gh.GhError, now, dnd_on: bool,
                         dry_run: bool) -> dict:
    """gh missing / signed out before any state is known: serve the last account's cache."""
    pointer = read_pointer(host, instance)
    login = pointer.get("login")
    if login:
        store = StateStore(host, login, instance, readonly=dry_run)
        with store.locked():
            state = store.load(now)
            seq = _next_seq(state, host, instance, store)
            result = reconcile(state, login, settings, now, dnd_on, emit=False)
            if not dry_run and store.existed:
                state["seq"] = seq
                state["lastTickAt"] = clock.iso(now)
                store.save(state)
            if not dry_run:
                write_pointer(host, instance, login, seq, store.dir)
        warnings = store.warnings
    else:
        state = empty_state(host, None, instance)
        seq = int(pointer.get("seq") or 0) + 1
        result = None
        warnings = []
        if not dry_run:
            write_pointer(host, instance, None, seq)
    return build_snapshot(seq=seq, host=host, login=login, instance=instance, state=state, result=result, now=now,
                          settings=settings, source="cache", notifications="skip", dnd_on=dnd_on,
                          warnings=warnings, error=_error(err, state, now, settings))


def poll(host: str, instance: str, settings: Settings, *, force: bool = False, dry_run: bool = False) -> dict:
    started = time.monotonic()
    now = clock.now()
    dnd_on = dnd.inhibited()
    deadline = gh.Deadline()
    try:
        login = gh.active_login(host, deadline)
    except gh.GhError as err:
        snap = _error_without_login(host, instance, settings, err, now, dnd_on, dry_run)
        _log(source="cache", notif="skip", cost=None, remaining=None, items=len(snap["items"]), transitions=0,
             ms=int((time.monotonic() - started) * 1000), error=err.code)
        return snap

    store = StateStore(host, login, instance, readonly=dry_run)

    # phase 1 -- lock held, no network
    with store.locked():
        state = store.load(now)
        seq = _next_seq(state, host, instance, store)
        state["seq"] = seq
        state["lastTickAt"] = clock.iso(now)
        plan = plan_tick(state, now, settings, force)
        if not plan.run_full:
            result = reconcile(state, login, settings, now, dnd_on, emit=not dry_run)
            if not dry_run:
                store.save(result.state)
                write_pointer(host, instance, login, seq, store.dir)
            snap = build_snapshot(seq=seq, host=host, login=login, instance=instance, state=result.state,
                                  result=result, now=now, settings=settings, source="cache",
                                  notifications=plan.notifications, dnd_on=dnd_on, events=result.events,
                                  warnings=store.warnings)
            _log(source="cache", notif=plan.notifications, cost=0, remaining=state["rate"].get("remaining"),
                 items=len(snap["items"]), transitions=len(result.transitions),
                 ms=int((time.monotonic() - started) * 1000))
            return snap
        if not dry_run:
            store.save(state)
            write_pointer(host, instance, login, seq, store.dir)
    phase1 = state
    warnings = list(store.warnings)

    # phase 2 -- no lock
    try:
        fetched = fetch(host, login, settings, phase1, deadline)
    except gh.GhError as err:
        with store.locked():
            fresh = copy.deepcopy(phase1) if dry_run else store.load(now)
            result = reconcile(fresh, login, settings, now, dnd_on, emit=False)
        snap = build_snapshot(seq=seq, host=host, login=login, instance=instance, state=fresh, result=result,
                              now=now, settings=settings, source="cache", notifications=plan.notifications,
                              dnd_on=dnd_on, warnings=warnings + store.warnings,
                              error=_error(err, fresh, now, settings))
        _log(source="cache", notif=plan.notifications, cost=None, remaining=None, items=len(snap["items"]),
             transitions=0, ms=int((time.monotonic() - started) * 1000), error=err.code)
        return snap

    # phase 3 -- lock held, merge GitHub-derived fields into the state just read
    with store.locked():
        fresh = copy.deepcopy(phase1) if dry_run else store.load(now)
        warnings += store.warnings
        baseline = fresh.get("full", {}).get("lastSuccessAt") is None
        merged = merge_poll(fresh, fetched, login, now)
        merged["full"]["lastRunAt"] = clock.iso(now)
        merged["full"]["lastSuccessAt"] = clock.iso(now)
        merged["truncated"] = fetched.truncated
        seq = _next_seq(merged, host, instance, store)
        merged["seq"] = seq
        result = reconcile(merged, login, settings, now, dnd_on, baseline=baseline, emit=not dry_run)
        if not dry_run:
            store.save(result.state)
            write_pointer(host, instance, login, seq, store.dir)

    snap = build_snapshot(seq=seq, host=host, login=login, instance=instance, state=result.state, result=result,
                          now=now, settings=settings, source="graphql", notifications=plan.notifications,
                          dnd_on=dnd_on, events=result.events, warnings=warnings, fetched_at=clock.iso(now))
    rate = result.state.get("rate") or {}
    _log(source="graphql", notif=plan.notifications, cost=rate.get("lastCost"), remaining=rate.get("remaining"),
         items=len(snap["items"]), transitions=len(result.transitions), ms=int((time.monotonic() - started) * 1000))
    return snap


# --------------------------------------------------------------------------
# act / state / reset (never call the network when the account is known)


def _known_login(host: str, instance: str) -> str:
    login = read_pointer(host, instance).get("login")
    return login or gh.active_login(host, gh.Deadline())


def act(host: str, instance: str, settings: Settings, verb: str, ids=(), except_ids=()) -> dict:
    now = clock.now()
    dnd_on = dnd.inhibited()
    try:
        login = _known_login(host, instance)
    except gh.GhError as err:
        return _error_without_login(host, instance, settings, err, now, dnd_on, dry_run=True)
    store = StateStore(host, login, instance)
    warnings: list[str] = []
    with store.locked():
        state = store.load(now)
        seq = _next_seq(state, host, instance, store)
        current = reconcile(state, login, settings, now, dnd_on, emit=False, widen=False)
        if verb == "seen":
            targets = list(ids)
        else:  # seen-all
            skip = set(except_ids)
            targets = [row["id"] for row in current.visible if row["id"] not in skip]
        updated, unknown = apply_seen(current.state, targets, now)
        if unknown:
            warnings.append("unknown_item")
        result = reconcile(updated, login, settings, now, dnd_on, emit=False, widen=False)
        result.state["seq"] = seq
        if store.existed:
            store.save(result.state)
        write_pointer(host, instance, login, seq, store.dir)
    return build_snapshot(seq=seq, host=host, login=login, instance=instance, state=result.state, result=result,
                          now=now, settings=settings, source="cache", notifications="skip", dnd_on=dnd_on,
                          warnings=store.warnings + warnings)


def reset(host: str, instance: str) -> dict:
    try:
        login = _known_login(host, instance)
    except gh.GhError as err:
        return {"schema": SCHEMA, "ok": False, "error": {"code": err.code, "detail": err.detail}}
    store = StateStore(host, login, instance)
    with store.locked():
        store.delete()
    return {"schema": SCHEMA, "ok": True, "reset": store.key}


def read_state(host: str, instance: str) -> dict:
    try:
        login = _known_login(host, instance)
    except gh.GhError as err:
        return {"schema": SCHEMA, "items": {}, "error": {"code": err.code, "detail": err.detail}}
    store = StateStore(host, login, instance)
    try:
        return json.loads(store.path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {"schema": SCHEMA, "items": {}}
