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

from . import SCHEMA, clock, dnd, gh, schedule
from .classify import normalize
from .diff import (DiffResult, Fetched, absent_ids, apply_mute, apply_seen, apply_snooze, apply_unseen, empty_events,
                   merge_poll, reconcile)
from .schedule import TickPlan, plan_tick  # noqa: F401  (scheduling lives in schedule.py)
from .settings import Settings
from .sound import resolve_sound, source_for
from .state import StateStore, empty_state, read_pointer, write_pointer

# notifications errors that never block the planned full query (REST trouble only)
SOFT_NOTIFICATION_ERRORS = ("api_error", "rate_limited")
# failures after which GitHub itself sets the wait: the tick still counts as contact (no catch-up)
SELF_IMPOSED_WAITS = ("rate_limited", "secondary_rate_limit")


def _next_seq(state: dict, host: str, instance: str, store: StateStore) -> int:
    pointer = read_pointer(host, instance, store.dir)
    return max(int(state.get("seq") or 0), int(pointer.get("seq") or 0)) + 1


def _rate_view(state: dict, now) -> dict:
    rate = state.get("rate") or {}
    return {"remaining": rate.get("remaining"), "limit": rate.get("limit"), "resetAt": rate.get("resetAt"),
            "lastCost": rate.get("lastCost"), "mode": schedule.rate_mode(state, now)}


def _unavailable(state: dict) -> bool:
    return bool((state.get("notifications") or {}).get("unavailable"))


def _notif_label(state: dict, checked: str | None = None) -> str:
    """`notifications` snapshot field: this tick's check, else the known degraded state."""
    return checked or ("unavailable" if _unavailable(state) else "skip")


def build_snapshot(*, seq: int, host: str, login: str | None, instance: str, state: dict, result: DiffResult | None,
                   now, settings: Settings, source: str, notifications: str, dnd_on: bool,
                   events: dict | None = None, warnings=(), error: dict | None = None,
                   fetched_at: str | None = None) -> dict:
    counts = (result.counts if result else
              {"needs_me": 0, "changed": 0, "anyChanged": 0, "waiting": 0, "snoozed": 0, "muted": 0, "out_of_scope": 0})
    warnings = list(warnings) + (["notifications_unavailable"] if _unavailable(state) else [])
    sound = (events or {}).get("sound")
    if sound and resolve_sound(source_for(settings, sound), sound)[2]:
        warnings.append("sound_file_missing")  # QML falls back to the class's default theme sound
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
        "nextPollAt": schedule.next_poll_at(state, now, settings),
        "rate": _rate_view(state, now),
        "dnd": dnd_on,
        "counts": counts,
        "truncated": list(state.get("truncated") or []),
        "items": result.visible if result else [],
        "silenced": result.silenced if result else {"muted": [], "snoozed": []},
        "events": events or empty_events(),
        "warnings": list(dict.fromkeys(warnings)),
        "error": error,
    }


def _error(code: str, detail: str, state: dict, retry_at: str | None) -> dict:
    return {"code": code, "cachedAt": state.get("full", {}).get("lastSuccessAt"), "retryAt": retry_at,
            "detail": detail}


def _retry_at(code: str, state: dict, now, settings: Settings) -> str | None:
    """When GitHub lets us try again: Retry-After, the rate reset, else the next tick."""
    if code == "secondary_rate_limit" and state.get("full", {}).get("backoffUntil"):
        return state["full"]["backoffUntil"]
    if code == "rate_limited" and state.get("rate", {}).get("resetAt"):
        return state["rate"]["resetAt"]
    return schedule.next_poll_at(state, now, settings)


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
    missing = absent_ids(state, set(nodes), cut, settings)
    if missing:
        found, lookup_rate = gh.nodes(host, missing, login, deadline)
        lookups = {i: (normalize(n) if n else None) for i, n in found.items()}
        rate = gh.add_cost(rate, lookup_rate)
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
            result = reconcile(state, login, settings, now, dnd_on, emit=False, commit_scope=False)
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
                          warnings=warnings,
                          error=_error(err.code, err.detail, state, _retry_at(err.code, state, now, settings)))


def _check_notifications(host: str, state: dict, deadline: gh.Deadline):
    """Run the /notifications check. Returns (result, label); result is the
    notifications_since tuple, "unavailable", or None for a soft failure."""
    try:
        result = gh.notifications_since(host, (state.get("notifications") or {}).get("etag"), deadline)
    except gh.GhError as err:
        if err.code == "notifications_unavailable":
            return "unavailable", "unavailable"
        if err.code in SOFT_NOTIFICATION_ERRORS:
            print(f"notifications check failed: {err}", file=sys.stderr)
            return None, None
        raise
    return result, str(result[0])


def _record_notifications(state: dict, now, result) -> None:
    if result == "unavailable":
        schedule.record_notifications_unavailable(state, now)
    elif result is not None:
        status, etag, threads, poll_interval = result
        schedule.record_notifications(state, now, status, etag, threads, poll_interval)


def _record_failure(state: dict, now, err: gh.GhError, attempted_full: bool, settings: Settings) -> None:
    if attempted_full:
        schedule.record_full_attempt(state, now)
    if err.code == "secondary_rate_limit":
        schedule.record_secondary(state, now, err.retry_after, settings)
    elif err.code == "rate_limited":
        schedule.record_rate_limited(state, now, err.reset_at)


def poll(host: str, instance: str, settings: Settings, *, force: bool = False, dry_run: bool = False) -> dict:
    started = time.monotonic()
    now = clock.now()
    dnd_on = dnd.inhibited()
    deadline = gh.Deadline()

    def elapsed() -> int:
        return int((time.monotonic() - started) * 1000)

    try:
        login = gh.active_login(host, deadline)
    except gh.GhError as err:
        snap = _error_without_login(host, instance, settings, err, now, dnd_on, dry_run)
        _log(source="cache", notif="skip", cost=None, remaining=None, items=len(snap["items"]), transitions=0,
             ms=elapsed(), error=err.code)
        return snap

    store = StateStore(host, login, instance, readonly=dry_run)
    common = {"host": host, "login": login, "instance": instance, "now": now, "settings": settings, "dnd_on": dnd_on}

    # phase 1 -- lock held, no network: seq, plan, record the tick attempt
    with store.locked():
        state = store.load(now)
        seq = _next_seq(state, host, instance, store)
        state["seq"] = seq
        if schedule.catch_up_due(state, now, settings):
            state["catchUpPending"] = True  # consumed by the next successful full query
        state["lastTickAt"] = clock.iso(now)
        plan = plan_tick(state, now, settings, force)
        if plan.manual:
            state["full"]["lastManualAt"] = clock.iso(now)
        idle = plan.blocked is None and not (plan.check_notifications or plan.run_full)
        if plan.blocked or idle:
            # blocked: no GitHub call inside an exhausted window or a secondary-limit wait (invariant 8)
            # A pending catch-up defers every announcement to the next successful full query, so
            # its transitions (e.g. a snooze that ended meanwhile) join that one catch_up summary.
            announce = idle and not state.get("catchUpPending")
            result = reconcile(state, login, settings, now, dnd_on, emit=announce and not dry_run,
                               commit_scope=False)
            saved = result.state if announce else state
            schedule.record_tick_end(saved, now, settings)  # idle or a self-imposed wait: never a gap
            if not dry_run:
                store.save(saved)
                write_pointer(host, instance, login, seq, store.dir)
            error = None if idle else _error(plan.blocked, "", saved, clock.iso(plan.retry_at))
            snap = build_snapshot(seq=seq, state=saved, result=result, source="cache",
                                  notifications=_notif_label(saved), events=result.events if announce else None,
                                  warnings=store.warnings, error=error, **common)
            _log(source="cache", notif=snap["notifications"], cost=0, remaining=saved["rate"].get("remaining"),
                 items=len(snap["items"]), transitions=len(result.transitions) if announce else 0, ms=elapsed(),
                 **({"error": plan.blocked} if plan.blocked else {}))
            return snap
        if not dry_run:
            store.save(state)
            write_pointer(host, instance, login, seq, store.dir)
    phase1 = state
    warnings = list(store.warnings)

    # phase 2 -- no lock: notifications check, then the full query when due (one shared deadline)
    notif, label, fetched, failure, attempted_full = None, None, None, None, False
    try:
        if plan.check_notifications:
            notif, label = _check_notifications(host, phase1, deadline)
            if isinstance(notif, tuple) and notif[0] == 200:  # only threads that can affect what we track
                notif = (notif[0], notif[1], schedule.relevant_threads(notif[2], phase1, settings), notif[3])
        early = isinstance(notif, tuple) and notif[0] == 200 and schedule.early_trigger(phase1, now, notif[2])
        if plan.run_full or early:
            attempted_full = True
            fetched = fetch(host, login, settings, phase1, deadline)
    except gh.GhError as err:
        failure = err

    # phase 3 -- lock held: re-read, merge only GitHub-derived fields, classify, diff, write
    with store.locked():
        fresh = copy.deepcopy(phase1) if dry_run else store.load(now)
        warnings += store.warnings
        _record_notifications(fresh, now, notif)
        error = None
        if failure is not None:
            _record_failure(fresh, now, failure, attempted_full, settings)
            result = reconcile(fresh, login, settings, now, dnd_on, emit=False, commit_scope=False)
            saved = fresh  # error ticks never mark transitions notified
            if failure.code in SELF_IMPOSED_WAITS:
                schedule.record_tick_end(saved, now, settings)
            error = _error(failure.code, failure.detail, saved, _retry_at(failure.code, saved, now, settings))
        elif fetched is None:  # notifications only: 304, or 200 without activity after the last full run
            announce = not fresh.get("catchUpPending")  # else deferred to the catch-up poll, as above
            result = reconcile(fresh, login, settings, now, dnd_on, emit=announce and not dry_run,
                               commit_scope=False)
            saved = result.state if announce else fresh
            schedule.record_tick_end(saved, now, settings)
        else:
            baseline = fresh.get("full", {}).get("lastSuccessAt") is None
            merged = merge_poll(fresh, fetched, login, now)
            schedule.record_full_success(merged, now)
            merged["truncated"] = fetched.truncated
            catch_up = bool(merged.get("catchUpPending")) and not baseline
            result = reconcile(merged, login, settings, now, dnd_on, baseline=baseline, emit=not dry_run,
                               catch_up=catch_up)
            saved = result.state
            saved["catchUpPending"] = False
            schedule.record_tick_end(saved, now, settings)
        seq = _next_seq(saved, host, instance, store)
        saved["seq"] = seq
        if not dry_run:
            store.save(saved)
            write_pointer(host, instance, login, seq, store.dir)

    source = "graphql" if fetched is not None and failure is None else "cache"
    snap = build_snapshot(seq=seq, state=saved, result=result, source=source,
                          notifications=_notif_label(saved, label), events=None if error else result.events,
                          warnings=warnings, error=error, fetched_at=clock.iso(now) if source == "graphql" else None,
                          **common)
    rate = saved.get("rate") or {}
    _log(source=source, notif=snap["notifications"], cost=rate.get("lastCost") if source == "graphql" else 0,
         remaining=rate.get("remaining"), items=len(snap["items"]),
         transitions=0 if error else len(result.transitions), ms=elapsed(),
         **({"error": failure.code} if failure else {}))
    return snap


# --------------------------------------------------------------------------
# act / state / reset (never call the network when the account is known)


def _known_login(host: str, instance: str) -> str:
    login = read_pointer(host, instance).get("login")
    return login or gh.active_login(host, gh.Deadline())


def act(host: str, instance: str, settings: Settings, verb: str, ids=(), except_ids=(),
        snooze: str | None = None) -> dict:
    """seen | seen-all | unseen | snooze (one id, `snooze` kind) | mute | unmute (one id)."""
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
        current = reconcile(state, login, settings, now, dnd_on, emit=False, commit_scope=False)
        if verb == "snooze":
            updated, unknown = apply_snooze(current.state, ids[0], snooze, now)
        elif verb in ("mute", "unmute"):
            updated, unknown = apply_mute(current.state, ids[0], verb == "mute")
        elif verb == "unseen":
            updated, unknown = apply_unseen(current.state, ids)
        else:
            if verb == "seen":
                targets = list(ids)
            else:  # seen-all
                skip = set(except_ids)
                targets = [row["id"] for row in current.visible if row["id"] not in skip]
            updated, unknown = apply_seen(current.state, targets, now)
        if unknown:
            warnings.append("unknown_item")
        result = reconcile(updated, login, settings, now, dnd_on, emit=False, commit_scope=False)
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
