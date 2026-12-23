"""Tick scheduling and rate-limit modes (pure functions, no I/O).

Hybrid polling (ADR-001):
- the /notifications check runs every max(notificationsInterval, X-Poll-Interval)
  while the mode is `normal` and the endpoint is available;
- the full GraphQL query runs every effective full interval, or early when the
  notifications check shows a relevant thread (`relevant_threads`: a tracked item
  that can become visible, or a reason that can create one) updated after the last full run, but never
  within 60 s of the previous full run;
- a forced refresh skips the interval wait, at most once per 10 s, never inside
  an exhausted-limit window or a secondary-limit wait.

Rate-limit modes (precedence exhausted > secondary_backoff > low_budget > normal):
- exhausted: rate.remaining == 0 and now < resetAt -> no GraphQL until resetAt;
- secondary_backoff: no call before full.backoffUntil; the query is retried once
  it passes, then the full interval stays at full.intervalOverride (doubled per
  hit, capped at 30 min) until one more success restores it;
- low_budget: rate.remaining < 500 and now < resetAt -> full interval >= 600 s.
Outside `normal` there are no notifications checks and no early triggers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .classify import node_in_scope
from .clock import iso, parse_iso, plus
from .settings import Settings

GAP_S = 60                    # minimum gap between full queries (early triggers)
MANUAL_MIN_S = 10             # minimum gap between accepted manual refreshes
LOW_BUDGET_REMAINING = 500
LOW_BUDGET_INTERVAL_S = 600
BACKOFF_CAP_S = 1800
DEFAULT_RETRY_AFTER_S = 60    # secondary limit reported without Retry-After
UNKNOWN_RESET_S = 300         # rate limit reported without a reset time
SLACK_S = 1                   # whole-second clock: absorb tick jitter on interval checks
CATCH_UP_MIN_S = 600          # catch-up gap floor: max(3 x effective full interval, 10 min)


@dataclass(frozen=True)
class TickPlan:
    mode: str                          # normal | low_budget | exhausted | secondary_backoff
    full_interval: int                 # effective full interval (s)
    check_notifications: bool
    run_full: bool
    manual: bool = False               # forced refresh accepted: record full.lastManualAt
    blocked: str | None = None         # rate_limited | secondary_rate_limit: no GitHub call now
    retry_at: datetime | None = None   # end of the blocking window
    early: bool = False                # run_full because of notifications activity


def _full(state: dict) -> dict:
    return state.get("full") or {}


def _rate(state: dict) -> dict:
    return state.get("rate") or {}


def _notes(state: dict) -> dict:
    return state.get("notifications") or {}


def _since(moment: datetime | None, now: datetime) -> float | None:
    return None if moment is None else (now - moment).total_seconds()


def exhausted(state: dict, now: datetime) -> bool:
    rate = _rate(state)
    reset = parse_iso(rate.get("resetAt"))
    return rate.get("remaining") == 0 and reset is not None and now < reset


def low_budget(state: dict, now: datetime) -> bool:
    rate = _rate(state)
    remaining = rate.get("remaining")
    reset = parse_iso(rate.get("resetAt"))
    return remaining is not None and remaining < LOW_BUDGET_REMAINING and (reset is None or now < reset)


def backoff_until(state: dict) -> datetime | None:
    return parse_iso(_full(state).get("backoffUntil"))


def rate_mode(state: dict, now: datetime) -> str:
    if exhausted(state, now):
        return "exhausted"
    if backoff_until(state) is not None or _full(state).get("intervalOverride"):
        return "secondary_backoff"
    if low_budget(state, now):
        return "low_budget"
    return "normal"


def full_interval(state: dict, now: datetime, settings: Settings) -> int:
    interval = settings.full_interval
    override = _full(state).get("intervalOverride")
    if override:
        interval = max(interval, int(override))
    if low_budget(state, now):
        interval = max(interval, LOW_BUDGET_INTERVAL_S)
    return interval


def notifications_interval(state: dict, settings: Settings) -> int:
    """max(setting, GitHub's X-Poll-Interval)."""
    try:
        poll_interval = int(_notes(state).get("pollInterval") or 0)
    except (TypeError, ValueError):
        poll_interval = 0
    return max(settings.notifications_interval, poll_interval)


def newest_activity(threads) -> datetime | None:
    newest = None
    for thread in threads or []:
        try:
            moment = parse_iso((thread or {}).get("updated_at"))
        except (AttributeError, ValueError):
            continue
        if moment and (newest is None or moment > newest):
            newest = moment
    return newest


SUBJECT_URL = re.compile(r"/repos/([^/]+/[^/]+)/(?:pulls|issues)/(\d+)(?:$|[/?#])")
CREATING_REASONS = ("review_requested", "author")  # can bring a new item into the tracked set


def _subject(thread: dict) -> tuple[str, int] | None:
    """(repo lower-cased, number) from a thread's subject.url, or None."""
    url = ((thread or {}).get("subject") or {}).get("url") or ""
    match = SUBJECT_URL.search(url)
    return (match.group(1).lower(), int(match.group(2))) if match else None


def _can_become_visible(entry: dict, settings: Settings) -> bool:
    """In scope under the current settings and not muted, or out of scope only because it is a
    draft (a ready-for-review flip needs a full query to be noticed)."""
    node = entry.get("node") or {}
    if entry.get("muted"):
        return False
    return node_in_scope(node, settings) or (
        bool(node.get("isDraft")) and node_in_scope({**node, "isDraft": False}, settings)
    )


def relevant_threads(threads, state: dict, settings: Settings) -> list:
    """The notification threads that can affect what we track (only these trigger an early full query).

    A thread is relevant when its subject (repo + number from subject.url) is a state entry that
    can become visible (`_can_become_visible`: muted, excluded-repo and silenced team-requested
    entries cannot), or when its reason can create a new tracked item: review_requested and author
    always (GitHub sends team review requests as review_requested too), assign only with
    includeAssigned. Anything else (mention, team_mention, subscribed, ci_activity, state_change,
    comment ...) on any other item is ignored, so busy threads that cannot change what the user
    sees never spend the GraphQL budget.
    """
    tracked = set()
    for entry in (state.get("items") or {}).values():
        node = (entry or {}).get("node") or {}
        if node.get("repo") and node.get("number") is not None and _can_become_visible(entry, settings):
            tracked.add(((node["repo"] or "").lower(), int(node["number"])))
    creating = set(CREATING_REASONS)
    if settings.include_assigned:
        creating.add("assign")
    out = []
    for thread in threads or []:
        if not isinstance(thread, dict):
            continue
        if _subject(thread) in tracked or thread.get("reason") in creating:
            out.append(thread)
    return out


def _failed_last(full: dict) -> bool:
    """The last full attempt did not succeed (a retry is due after the gap)."""
    last_run = parse_iso(full.get("lastRunAt"))
    if last_run is None:
        return False
    last_ok = parse_iso(full.get("lastSuccessAt"))
    return last_ok is None or last_ok < last_run


def _activity_pending(state: dict, activity: datetime | None) -> bool:
    last_run = parse_iso(_full(state).get("lastRunAt"))
    return activity is not None and (last_run is None or activity > last_run)


def early_trigger(state: dict, now: datetime, threads=None) -> bool:
    """Notifications activity after the last full run, and the 60 s gap is respected."""
    if rate_mode(state, now) != "normal":
        return False
    activity = parse_iso(_notes(state).get("activityAt"))
    newest = newest_activity(threads)
    if newest and (activity is None or newest > activity):
        activity = newest
    since_run = _since(parse_iso(_full(state).get("lastRunAt")), now)
    return _activity_pending(state, activity) and (since_run is None or since_run >= GAP_S)


def plan_tick(state: dict, now: datetime, settings: Settings, force: bool = False,
              notif: tuple | None = None) -> TickPlan:
    """Decide what this tick does.

    notif=(status, threads) is the result of this tick's notifications check:
    with it, the plan also covers the early trigger.
    """
    mode = rate_mode(state, now)
    interval = full_interval(state, now, settings)
    full = _full(state)
    if mode == "exhausted":
        return TickPlan(mode, interval, False, False, blocked="rate_limited",
                        retry_at=parse_iso(_rate(state).get("resetAt")))
    backoff = backoff_until(state)
    if backoff is not None and now < backoff:
        return TickPlan(mode, interval, False, False, blocked="secondary_rate_limit", retry_at=backoff)

    since_run = _since(parse_iso(full.get("lastRunAt")), now)
    gap_ok = since_run is None or since_run >= GAP_S
    interval_due = since_run is None or since_run >= interval - SLACK_S
    retry_due = gap_ok and (backoff is not None or (_failed_last(full) and not full.get("intervalOverride")))
    since_manual = _since(parse_iso(full.get("lastManualAt")), now)
    manual = force and (since_manual is None or since_manual >= MANUAL_MIN_S)

    notes = _notes(state)
    if notif is not None:
        check = False
    elif mode != "normal":
        check = False
    elif notes.get("unavailable"):
        check = interval_due or manual  # degraded: re-probe only alongside a full query
    else:
        since_check = _since(parse_iso(notes.get("lastCheckedAt")), now)
        check = since_check is None or since_check >= notifications_interval(state, settings) - SLACK_S

    threads = notif[1] if notif is not None and notif[0] == 200 else None
    early = early_trigger(state, now, threads)
    run_full = interval_due or retry_due or manual or early
    return TickPlan(mode, interval, check, run_full, manual=manual, early=early and not (interval_due or manual))


def full_due_at(state: dict, now: datetime, settings: Settings) -> datetime:
    full = _full(state)
    last_run = parse_iso(full.get("lastRunAt"))
    if last_run is None:
        return now
    due = plus(last_run, full_interval(state, now, settings))
    rate = _rate(state)
    reset = parse_iso(rate.get("resetAt"))
    if low_budget(state, now) and reset is not None:
        due = min(due, max(reset, plus(last_run, settings.full_interval)))  # budget restored at resetAt
    backoff = backoff_until(state)
    if backoff is not None:
        due = min(due, max(backoff, plus(last_run, GAP_S)))
    elif _failed_last(full) and not full.get("intervalOverride"):
        due = min(due, plus(last_run, GAP_S))
    if rate_mode(state, now) == "normal" and _activity_pending(state, parse_iso(_notes(state).get("activityAt"))):
        due = min(due, plus(last_run, GAP_S))
    return due


def next_poll_at(state: dict, now: datetime, settings: Settings) -> str:
    """When the next tick has work to do (QML skips ticks before it unless forced)."""
    mode = rate_mode(state, now)
    due = full_due_at(state, now, settings)
    notes = _notes(state)
    if mode == "normal" and not notes.get("unavailable"):
        checked = parse_iso(notes.get("lastCheckedAt"))
        due = min(due, plus(checked, notifications_interval(state, settings)) if checked else now)
    floor = None
    if mode == "exhausted":
        floor = parse_iso(_rate(state).get("resetAt"))
    backoff = backoff_until(state)
    if backoff is not None:
        floor = max(floor, backoff) if floor else backoff
    if floor is not None:
        due = max(due, floor)
    if due <= now:
        due = plus(now, settings.notifications_interval)
    return iso(due)


# --------------------------------------------------------------------------
# catch-up (suspend, widget not running, or offline)
#
# Every tick that ends in contact with GitHub, or in a self-imposed wait
# (low budget, secondary backoff, exhausted limit), records `expectedTickAt`:
# the snapshot's nextPollAt, i.e. when the widget plans to tick again. QML
# skips ticks until then, so a self-imposed wait never looks like a gap.
# Ticks that fail without contact (offline, signed out, other errors) do not
# advance it, so an offline stretch measures from the last good tick.


def catch_up_threshold(state: dict, now: datetime, settings: Settings) -> int:
    return max(3 * full_interval(state, now, settings), CATCH_UP_MIN_S)


def catch_up_due(state: dict, now: datetime, settings: Settings) -> bool:
    """The gap since the widget last planned to tick exceeds the threshold.

    Falls back to lastTickAt for states written before expectedTickAt existed.
    Never on the first run (that poll is a baseline instead).
    """
    if not _full(state).get("lastSuccessAt"):
        return False
    ref = parse_iso(state.get("expectedTickAt")) or parse_iso(state.get("lastTickAt"))
    if ref is None:
        return False
    return (now - ref).total_seconds() > catch_up_threshold(state, now, settings)


def record_tick_end(state: dict, now: datetime, settings: Settings) -> None:
    """The tick reached GitHub or is waiting on purpose: expect the next one at nextPollAt."""
    state["expectedTickAt"] = next_poll_at(state, now, settings)


# --------------------------------------------------------------------------
# state recorders (GitHub-derived scheduling fields; mutate the given state)


def record_notifications(state: dict, now: datetime, status: int, etag: str | None, threads,
                         poll_interval: int) -> None:
    notes = state.setdefault("notifications", {})
    notes["lastCheckedAt"] = iso(now)
    notes["pollInterval"] = int(poll_interval or 60)
    notes["unavailable"] = False
    if etag:
        notes["etag"] = etag
    newest = newest_activity(threads) if status == 200 else None
    current = parse_iso(notes.get("activityAt"))
    if newest and (current is None or newest > current):
        notes["activityAt"] = iso(newest)


def record_notifications_unavailable(state: dict, now: datetime) -> None:
    notes = state.setdefault("notifications", {})
    notes["lastCheckedAt"] = iso(now)
    notes["unavailable"] = True


def record_full_success(state: dict, now: datetime) -> None:
    full = state.setdefault("full", {})
    full["lastRunAt"] = iso(now)
    full["lastSuccessAt"] = iso(now)
    if full.get("backoffUntil"):
        full["backoffUntil"] = None          # the retry after Retry-After succeeded
    else:
        full["intervalOverride"] = None      # one success at the doubled interval restores it


def record_full_attempt(state: dict, now: datetime) -> None:
    state.setdefault("full", {})["lastRunAt"] = iso(now)


def record_secondary(state: dict, now: datetime, retry_after: int | None, settings: Settings) -> None:
    full = state.setdefault("full", {})
    full["backoffUntil"] = iso(plus(now, retry_after or DEFAULT_RETRY_AFTER_S))
    current = int(full.get("intervalOverride") or settings.full_interval)
    full["intervalOverride"] = min(BACKOFF_CAP_S, current * 2)


def record_rate_limited(state: dict, now: datetime, reset_at: str | None) -> None:
    rate = state.setdefault("rate", {})
    rate["remaining"] = 0
    reset = parse_iso(reset_at)
    if reset is None or reset <= now:
        known = parse_iso(rate.get("resetAt"))
        reset = known if known and known > now else plus(now, UNKNOWN_RESET_S)
    rate["resetAt"] = iso(reset)
