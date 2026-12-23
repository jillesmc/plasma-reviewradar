"""Pure diffing: previous state + fetched GitHub data -> next state and view.

No I/O. Responsibilities:
  merge_poll  -- merge only GitHub-derived fields into a freshly read state
                 (node, rate) and run the closed/merged/orphan lifecycle;
  reconcile   -- baseline/scope widening, classify, then diff;
  diff        -- changed flag and change summary, sections, transitions with
                 notified keys, counts, silenced lists and events;
  apply_seen  -- the user's seen acknowledgement (user fields only);
  apply_unseen -- the user's "mark as unseen" (a pending change kept until seen);
  apply_snooze / apply_mute -- the snooze and mute user fields (S6 act verbs).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo

from .classify import FACT_KEYS, Item, classify, in_scope, node_in_scope, relations_from_node, severity
from .clock import iso, parse_iso
from .settings import Settings, scope_hash

ORPHAN_TTL_S = 3 * 24 * 3600
RETENTION_S = 30 * 24 * 3600
SECTION_ORDER = ("needs_me", "changed", "waiting")
TRANSITION_CLASS = {"entered_needs_me": "needs_me", "became_changed": "changed", "entered_waiting": "waiting"}
CLASS_PRIORITY = ("needs_me", "changed", "waiting")
COALESCE_OVER = 3             # more popups than this in one poll collapse into one summary
CHANGED_MARK = "changed"      # notified marker held while `changed` is true, whatever the status
UNSEEN_CHANGE = "unseen"      # pendingChange code of an item the user marked as unseen
CHECK_LABELS = {"SUCCESS": "passing", "FAILURE": "failing", "ERROR": "failing", "PENDING": "running",
                "EXPECTED": "running", "": "none"}


@dataclass(frozen=True)
class Transition:
    item_id: str
    kind: str
    reason: str
    detail: dict = field(default_factory=dict, compare=False)


@dataclass
class Fetched:
    """GitHub-derived data of one poll (phase 2 output)."""

    nodes: dict = field(default_factory=dict)      # id -> normalized node with relations
    lookups: dict = field(default_factory=dict)    # id -> normalized node | None (node lookup)
    truncated: list = field(default_factory=list)  # [{"relation", "shown", "total"}]
    rate: dict | None = None


@dataclass
class DiffResult:
    state: dict
    visible: list
    transitions: list
    events: dict
    counts: dict
    silenced: dict


def empty_events() -> dict:
    return {"baseline": False, "summary": None, "sound": None, "popups": []}


def new_entry() -> dict:
    return {
        "fingerprint": None, "facts": {}, "status": None, "reasons": [], "relations": [],
        "seenFingerprint": None, "seenFacts": None, "seenAt": None, "notified": [],
        "snooze": None, "muted": False, "terminal": None, "orphanSince": None,
        "pendingChange": None, "inScope": None, "lastPresentAt": None, "node": None,
    }


# --------------------------------------------------------------------------
# merge (phase 3, GitHub-derived fields only)


def absent_ids(state: dict, present: set, truncated: list, settings: Settings) -> list[str]:
    """Tracked ids missing from search that need a node lookup.

    Terminal and orphaned entries are not looked up again, and absence is
    ignored for relations reported as truncated. Entries out of scope under the
    current settings (an excluded repo, a dropped relation, a hidden draft) are
    skipped too: the search leaves them out on purpose and they are silenced
    anyway, so a lookup would cost one more request on every full poll until
    retention prunes them.
    """
    cut = {t["relation"] for t in truncated}
    out = []
    for item_id, entry in state.get("items", {}).items():
        node = entry.get("node")
        if item_id in present or not node or entry.get("terminal") or entry.get("orphanSince"):
            continue
        if cut & set(node.get("relations") or []):
            continue
        if not node_in_scope(node, settings):
            continue
        out.append(item_id)
    return sorted(out)


def merge_poll(state: dict, fetched: Fetched, login: str, now: datetime) -> dict:
    """Merge one poll's GitHub data into a freshly read state.

    Only node, lifecycle markers and rate are written. User fields (seen,
    snooze, mute, notified) written by `act` meanwhile are kept as they are.
    """
    state = copy.deepcopy(state)
    items = state.setdefault("items", {})
    stamp = iso(now)

    for item_id, node in fetched.nodes.items():
        entry = items.get(item_id) or new_entry()
        prev_node = entry.get("node") or {}
        node = dict(node)
        if "assigned" in node.get("relations", []):
            if "assigned" in (prev_node.get("relations") or []) and prev_node.get("assignedAt"):
                node["assignedAt"] = prev_node["assignedAt"]
            else:
                node["assignedAt"] = stamp
        if entry.get("terminal"):
            entry["terminal"] = None
            entry["pendingChange"] = {"code": "reopened"}
        until = parse_iso((entry.get("snooze") or {}).get("until"))
        if entry.get("orphanSince") and until is not None and until <= now:
            entry["snooze"] = None  # expired while hidden: a tombstone returns without a transition
        entry["node"] = node
        entry["orphanSince"] = None
        entry["lastPresentAt"] = stamp
        items[item_id] = entry

    for item_id, looked in fetched.lookups.items():
        entry = items.get(item_id)
        if entry is None or item_id in fetched.nodes:
            continue
        if looked is None:
            del items[item_id]  # deleted or no longer accessible: dropped silently
            continue
        prior = (entry.get("node") or {}).get("relations") or []
        if looked.get("state") in ("MERGED", "CLOSED"):
            if entry.get("muted"):
                del items[item_id]
                continue
            node = dict(looked)
            node["relations"] = list(prior)
            node["assignedAt"] = (entry.get("node") or {}).get("assignedAt")
            entry["node"] = node
            entry["terminal"] = looked["state"]
            continue
        if relations_from_node(looked, login, prior):
            continue  # search flapping: still involves me, keep as it is
        entry["orphanSince"] = entry.get("orphanSince") or stamp

    for item_id in list(items):
        entry = items[item_id]
        orphan = parse_iso(entry.get("orphanSince"))
        if orphan and (now - orphan).total_seconds() > ORPHAN_TTL_S:
            del items[item_id]
            continue
        present = parse_iso(entry.get("lastPresentAt"))
        if present and not entry.get("muted") and (now - present).total_seconds() > RETENTION_S:
            del items[item_id]

    if fetched.rate:
        state["rate"] = dict(fetched.rate)
    return state


# --------------------------------------------------------------------------
# change summary


def describe_change(seen: dict | None, facts: dict, login: str) -> dict:
    """Name the first differing GitHub fact that has a change code."""
    if not seen:
        return {"code": "updated"}

    def moved(key):
        return (seen.get(key) or "") != (facts.get(key) or "")

    if moved("state"):
        to = facts.get("state")
        if to == "MERGED":
            return {"code": "merged"}
        if to == "CLOSED":
            return {"code": "closed"}
        return {"code": "reopened"}
    if moved("checks"):
        before = CHECK_LABELS.get(seen.get("checks") or "", "none")
        after = CHECK_LABELS.get(facts.get("checks") or "", "none")
        if before != after:
            return {"code": "checks", "from": before, "to": after}
    if moved("reviewDecision"):
        if facts.get("reviewDecision") == "APPROVED":
            return {"code": "approved"}
        if facts.get("reviewDecision") == "CHANGES_REQUESTED":
            return {"code": "changes_requested"}
    if moved("mergeable"):
        if facts.get("mergeable") == "CONFLICTING":
            return {"code": "conflict"}
        if seen.get("mergeable") == "CONFLICTING":
            return {"code": "conflict_resolved"}
    if moved("draft"):
        return {"code": "draft"} if facts.get("draft") == "true" else {"code": "ready"}
    if moved("reviewRequests"):
        before = set(filter(None, (seen.get("reviewRequests") or "").split(",")))
        after = set(filter(None, (facts.get("reviewRequests") or "").split(",")))
        if after - before:
            return {"code": "rerequested"}
    # My own comment or review is never news: name the latest one by someone else,
    # and fall back to "updated" when only my own activity moved (new_comment rule:
    # "a human other than me").
    me = (login or "").lower()
    activity = [(k, c) for k, c in (("lastReview", "review"), ("lastComment", "comment"))
                if moved(k) and facts.get(k) and (not me or facts[k].rsplit("@", 1)[0].lower() != me)]
    if activity:
        key, code = max(activity, key=lambda kc: facts[kc[0]].rsplit("@", 1)[-1])
        who = facts[key].rsplit("@", 1)[0]
        return {"code": code, "login": who} if who else {"code": code}
    return {"code": "updated"}


def own_change_only(before: dict | None, facts: dict, login: str, team_requested: bool = False) -> bool:
    """True when every GitHub fact that differs between `before` and `facts` is explained by my own
    latest comment or review (Business Rules › Changed › my own actions):

    - `lastComment` / `lastReview` moved and now name me;
    - `reviewDecision` moved while `lastReview` moved to me (my approval or change request);
    - `reviewRequests` only lost entries while `lastReview` moved to me: my own user request, or a
      team request when the item was team-requested (my review fulfils it).

    Anything else (state, checks, mergeable, draft, assignees, an added request, a comment or review
    by anyone else) is not mine and keeps counting. No seen facts, or nothing moved -> False.
    """
    me = (login or "").lower()
    if not me or not before:
        return False
    moved = [k for k in FACT_KEYS if (before.get(k) or "") != (facts.get(k) or "")]
    if not moved:
        return False

    def by_me(key):
        value = facts.get(key) or ""
        return bool(value) and value.rsplit("@", 1)[0].lower() == me

    my_review = "lastReview" in moved and by_me("lastReview")
    for key in moved:
        if key in ("lastComment", "lastReview"):
            if not by_me(key):
                return False
        elif key == "reviewDecision":
            if not my_review:
                return False
        elif key == "reviewRequests":
            before_set = set(filter(None, (before.get(key) or "").split(",")))
            after_set = set(filter(None, (facts.get(key) or "").split(",")))
            if not my_review or after_set - before_set:
                return False
            for gone in before_set - after_set:
                kind, _, who = gone.partition(":")
                if not (who.lower() == me if kind != "Team" else team_requested):
                    return False
        else:
            return False
    return True


# --------------------------------------------------------------------------
# snooze


SNOOZE_FOR = {"1h": 3600, "4h": 4 * 3600}
SNOOZE_KINDS = (*SNOOZE_FOR, "tomorrow", "change")
TOMORROW_HOUR = 9  # "Tomorrow" means 09:00 local time on the next calendar date


def tomorrow_morning(now: datetime, tz: tzinfo | None = None) -> datetime:
    """09:00 local on the calendar date after `now` (tz None: the system zone, DST-aware)."""
    day = now.astimezone(tz).date() + timedelta(days=1)
    if tz is None:
        target = datetime(day.year, day.month, day.day, TOMORROW_HOUR).astimezone()
    else:
        target = datetime(day.year, day.month, day.day, TOMORROW_HOUR, tzinfo=tz)
    return target.astimezone(timezone.utc)


def snooze_record(kind: str, entry: dict, now: datetime, tz: tzinfo | None = None) -> dict:
    """The persisted snooze for a kind in SNOOZE_KINDS.

    `untilChange` holds the fingerprint at snooze time; `facts` keeps the facts
    behind it so the return names what changed (US-026.EC-1).
    """
    if kind == "change":
        return {"until": None, "untilChange": entry.get("fingerprint"), "facts": dict(entry.get("facts") or {})}
    if kind == "tomorrow":
        until = tomorrow_morning(now, tz)
    elif kind in SNOOZE_FOR:
        until = now + timedelta(seconds=SNOOZE_FOR[kind])
    else:
        raise ValueError(f"unknown snooze kind: {kind}")
    return {"until": iso(until), "untilChange": None}


def snooze_status(entry: dict, fingerprint: str, facts: dict, now: datetime,
                  login: str = "") -> tuple[bool, str | None, dict | None]:
    """(active, until, ended_change) of an entry's snooze.

    A timed snooze ends at `until` with change `snooze_ended`; an until-change
    snooze ends when the fingerprint differs from the one at snooze time, with
    the summary of that difference.
    """
    snooze = entry.get("snooze")
    if not snooze:
        return False, None, None
    until = parse_iso(snooze.get("until"))
    if until is not None:
        if now < until:
            return True, snooze.get("until"), None
        return False, None, {"code": "snooze_ended"}
    if snooze.get("untilChange"):
        if snooze["untilChange"] == fingerprint:
            return True, None, None
        before = snooze.get("facts") or entry.get("seenFacts")
        return False, None, describe_change(before, facts, login)
    return False, None, None


# --------------------------------------------------------------------------
# reconcile + diff


def baseline_ids(state: dict, settings: Settings, baseline: bool) -> set[str]:
    """Ids entering as baseline: all on the first success; on a scopeHash change,
    the ids that were not in scope before (no popups, no sound, not changed)."""
    items = state.get("items", {})
    active = {i for i, e in items.items() if e.get("node") and not e.get("orphanSince")}
    if baseline:
        return active
    stored = state.get("scopeHash")
    if stored is None or stored == scope_hash(settings):
        return set()
    return {
        i for i in active
        if items[i].get("inScope") is not True and node_in_scope(items[i]["node"], settings)
    }


def reconcile(state: dict, login: str, settings: Settings, now: datetime, dnd: bool,
              baseline: bool = False, emit: bool = True, commit_scope: bool = True,
              catch_up: bool = False) -> DiffResult:
    """Classify every active entry from its persisted node and diff it.

    Ids newly in scope always enter as baseline, whichever path evaluates them
    first (poll, cache tick or act), because diff persists `inScope`.
    commit_scope=False (cache ticks and act verbs) keeps the stored scopeHash, so
    the next full query still baselines the ids it fetches for the first time
    after the scope change (e.g. a removed exclusion).
    catch_up=True collapses this poll's transitions into one catch_up summary.
    A newly-in-scope id whose node the last full query did not refresh (it was out
    of scope, so absent from search and never looked up) is not baselined by a
    non-committing evaluation: it stays out of scope until the next full query
    refreshes its node (lookup) and baselines it there, so a stale OPEN node can
    never be baselined and then announced as merged/closed (R1-005, invariant 7).
    """
    state = copy.deepcopy(state)
    items = state.setdefault("items", {})
    fresh = baseline_ids(state, settings, baseline)
    deferred = set() if commit_scope else {i for i in fresh if _stale(items[i], state)}
    fresh -= deferred
    stamp = iso(now)
    for item_id in fresh:
        items[item_id]["seenAt"] = stamp
    active = [e["node"] for i, e in sorted(items.items()) if e.get("node") and not e.get("orphanSince")]
    seen_at = {i: e.get("seenAt") for i, e in items.items()}
    classified = classify(active, login, settings, seen_at)
    result = diff(state, classified, settings, now, dnd, login=login, baseline_ids=fresh,
                  baseline=baseline, emit=emit, catch_up=catch_up, deferred_ids=deferred)
    if commit_scope:
        result.state["scopeHash"] = scope_hash(settings)
    return result


def _stale(entry: dict, state: dict) -> bool:
    """The entry's node predates the last successful full query (absent from it, not looked up)."""
    present = parse_iso(entry.get("lastPresentAt"))
    last_ok = parse_iso((state.get("full") or {}).get("lastSuccessAt"))
    return present is not None and last_ok is not None and present < last_ok


def _holding_keys(item: Item, changed: bool, terminal: str | None) -> list[str]:
    keys = []
    if item.status == "needs_me" and not terminal:
        keys += [f"entered_needs_me:{r.code}" for r in item.reasons]
    if changed:
        keys.append(CHANGED_MARK)
        if item.status != "needs_me" or terminal:
            keys.append("became_changed")
    if item.status == "waiting" and not terminal:
        keys.append("entered_waiting")
    return keys


def _view(item: Item, section: str, changed: bool, change: dict | None, terminal: str | None) -> dict:
    return {
        "id": item.id,
        "kind": item.kind,
        "repo": item.repo,
        "number": item.number,
        "title": item.title,
        "url": item.url,
        "author": item.author,
        "isDraft": item.is_draft,
        "state": item.state,
        "relations": sorted(item.relations),
        "teams": list(item.teams),
        "status": item.status,
        "section": section,
        "reasons": [r.to_json() for r in item.reasons],
        "changed": changed,
        "change": change,
        "terminal": terminal,
        "createdAt": item.created_at,
        "updatedAt": item.updated_at,
    }


def diff(prev: dict, items: list[Item], settings: Settings, now: datetime, dnd: bool, *,
         login: str = "", baseline_ids: set | frozenset = frozenset(), baseline: bool = False,
         emit: bool = True, catch_up: bool = False,
         deferred_ids: set | frozenset = frozenset()) -> DiffResult:
    state = copy.deepcopy(prev)
    entries = state.setdefault("items", {})
    stamp = iso(now)
    rows = []
    transitions: list[Transition] = []
    counts = {"needs_me": 0, "changed": 0, "anyChanged": 0, "waiting": 0, "snoozed": 0, "muted": 0,
              "out_of_scope": 0}
    silenced = {"muted": [], "snoozed": []}

    for item in items:
        entry = entries.setdefault(item.id, new_entry())
        terminal = entry.get("terminal")
        fresh = item.id in baseline_ids
        if fresh:
            entry["seenFingerprint"] = item.fingerprint
            entry["seenFacts"] = dict(item.facts)
            entry["seenAt"] = entry.get("seenAt") or stamp
            entry["pendingChange"] = None

        team = "team_requested" in set(entry.get("relations") or []) | set(item.relations)
        snooze = entry.get("snooze") or {}
        if (not terminal and snooze.get("untilChange") and snooze["untilChange"] != item.fingerprint
                and own_change_only(snooze.get("facts"), item.facts, login, team)):
            # my own comment/review never ends an until-change snooze: measure from it instead
            entry["snooze"] = {**snooze, "untilChange": item.fingerprint, "facts": dict(item.facts)}

        snoozed, until, ended = snooze_status(entry, item.fingerprint, item.facts, now, login)
        if terminal:  # a merged or closed item returns once, snoozed or not (US-026.EC-2)
            snoozed, ended = False, None
        # An expired snooze returns the item as changed. Only an emitting poll ends
        # it for good (and re-arms its transitions); act and error ticks just show it.
        settle = ended is not None and emit
        if settle:
            entry["snooze"] = None
            entry["pendingChange"] = dict(ended)
            entry["notified"] = []

        if terminal:
            changed, change = True, {"code": terminal.lower()}
        elif ended:
            changed, change = True, dict(ended)
        elif (entry.get("pendingChange") or {}).get("code") == UNSEEN_CHANGE:
            changed, change = _unseen_change(entry, item, login, team)
        elif entry.get("pendingChange"):
            changed, change = True, dict(entry["pendingChange"])
        elif entry.get("seenFingerprint") is None:
            changed, change = True, {"code": "new"}
        elif own_change_only(entry.get("seenFacts"), item.facts, login, team):
            # Only my own comment/review moved since the last seen: an implicit seen. Advance the
            # seen facts silently, so later changes by others are measured from here.
            entry["seenFingerprint"] = item.fingerprint
            entry["seenFacts"] = dict(item.facts)
            changed, change = False, None
        elif entry["seenFingerprint"] != item.fingerprint:
            changed, change = True, describe_change(entry.get("seenFacts"), item.facts, login)
        else:
            changed, change = False, None

        if terminal:
            section = "changed"
        elif item.status == "needs_me":
            section = "needs_me"
        elif changed:
            section = "changed"
        else:
            section = "waiting"

        scoped = in_scope(item, settings) and item.id not in deferred_ids
        muted = bool(entry.get("muted"))
        brief = {"id": item.id, "repo": item.repo, "number": item.number, "title": item.title}
        if not scoped:
            counts["out_of_scope"] += 1
        elif muted:
            counts["muted"] += 1
            silenced["muted"].append(brief)
        elif snoozed:
            counts["snoozed"] += 1
            silenced["snoozed"].append({**brief, "until": until})
        is_silenced = (not scoped) or muted or snoozed

        if not is_silenced:
            holding = _holding_keys(item, changed, terminal)
            notified = set(entry.get("notified") or [])
            if emit and not fresh and not baseline:
                new_keys = [k for k in holding if k not in notified]
                if CHANGED_MARK in notified and not terminal:
                    # `changed` was already true (e.g. while needs-me): no false->true edge,
                    # so needs-me -> waiting is entered_waiting, not became_changed.
                    new_keys = [k for k in new_keys if k != "became_changed"]
                transitions.extend(_pick_transition(item, new_keys, change)[:1])
            if ended is None or settle:  # keep an unsettled return announceable by the next poll
                entry["notified"] = sorted(holding)
            row = _view(item, section, changed, change, terminal)
            rows.append(row)
            counts[section] += 1
            if changed:
                counts["anyChanged"] += 1

        entry.update({
            "fingerprint": item.fingerprint,
            "facts": dict(item.facts),
            "status": item.status,
            "reasons": [r.to_json() for r in item.reasons],
            "relations": sorted(item.relations),
            "inScope": scoped,
        })

    rows.sort(key=lambda r: r["updatedAt"] or "", reverse=True)
    sev = {item.id: severity(item) for item in items}
    rows.sort(key=lambda r: (SECTION_ORDER.index(r["section"]), sev[r["id"]]))

    if baseline or not emit:
        events = empty_events()
        events["baseline"] = bool(baseline and emit)
    else:
        events = build_events(transitions, settings, dnd, catch_up=catch_up)
    return DiffResult(state=state, visible=rows, transitions=transitions, events=events, counts=counts,
                      silenced=silenced)


def _unseen_change(entry: dict, item: Item, login: str, team: bool) -> tuple[bool, dict | None]:
    """(changed, change) of an entry the user marked as unseen.

    It stays changed until seen (open, mark seen, mark all seen): an unchanged
    fingerprint never clears it. A later GitHub change by someone else is named
    as usual. My own comment or review after the mark is an implicit seen (the
    same rule as for any change), so it clears the mark: acting on the item is
    revisiting it.
    """
    if own_change_only(entry.get("seenFacts"), item.facts, login, team):
        entry["seenFingerprint"] = item.fingerprint
        entry["seenFacts"] = dict(item.facts)
        entry["pendingChange"] = None
        return False, None
    if entry.get("seenFingerprint") not in (None, item.fingerprint):
        return True, describe_change(entry.get("seenFacts"), item.facts, login)
    return True, {"code": UNSEEN_CHANGE}


def _pick_transition(item: Item, new_keys: list[str], change: dict | None) -> list[Transition]:
    """At most one transition per item, by class priority needs_me > changed > waiting.

    A brand-new item enters its own status class: it never "became" changed
    (there was no false before), so a new waiting PR is entered_waiting and
    follows the waiting popup/sound settings (off by default).
    """
    if change and change.get("code") == "new" and "entered_waiting" in new_keys and item.reasons:
        reason = item.reasons[0]
        return [Transition(item.id, "entered_waiting", reason.code, reason.to_json())]
    out = []
    needs = [k.split(":", 1)[1] for k in new_keys if k.startswith("entered_needs_me:")]
    if needs:
        reason = next(r for r in item.reasons if r.code == needs[0])
        out.append(Transition(item.id, "entered_needs_me", reason.code, reason.to_json()))
    if "became_changed" in new_keys and change:
        out.append(Transition(item.id, "became_changed", change["code"], dict(change)))
    if "entered_waiting" in new_keys and item.reasons:
        reason = item.reasons[0]
        out.append(Transition(item.id, "entered_waiting", reason.code, reason.to_json()))
    return out


def build_events(transitions: list[Transition], settings: Settings, dnd: bool, catch_up: bool = False) -> dict:
    """Popups for the popup-enabled classes, an optional summary, and one sound.

    - more than COALESCE_OVER popups -> one `coalesced` summary, no popups;
    - catch_up -> one `catch_up` summary for all transitions, no popups;
    - a summary counts only popup-enabled classes and is None when none is;
    - the sound is the highest-priority class present with its sound enabled,
      also when that class has no popup; None under DND.
    """
    events = empty_events()
    notify = {"needs_me": settings.notify_needs_me, "changed": settings.notify_changed,
              "waiting": settings.notify_waiting}
    sound_on = {"needs_me": settings.sound_needs_me, "changed": settings.sound_changed,
                "waiting": settings.sound_waiting}
    present = set()
    popups = []
    for t in transitions:
        cls = TRANSITION_CLASS[t.kind]
        present.add(cls)
        if notify[cls]:
            popup = {"itemId": t.item_id, "transition": t.kind}
            popup["change" if t.kind == "became_changed" else "reason"] = dict(t.detail)
            popups.append(popup)
    if catch_up or len(popups) > COALESCE_OVER:
        if popups:
            counts = {}
            for popup in popups:
                cls = TRANSITION_CLASS[popup["transition"]]
                counts[cls] = counts.get(cls, 0) + 1
            events["summary"] = {"kind": "catch_up" if catch_up else "coalesced",
                                 "counts": {c: counts[c] for c in CLASS_PRIORITY if c in counts},
                                 "itemIds": [p["itemId"] for p in popups]}
    else:
        events["popups"] = popups
    if not dnd:
        events["sound"] = next((c for c in CLASS_PRIORITY if c in present and sound_on[c]), None)
    return events


# --------------------------------------------------------------------------
# user acknowledgement


def apply_seen(state: dict, ids, now: datetime) -> tuple[dict, list[str]]:
    """Set seenFingerprint/seenAt for ids. Terminal entries are deleted on seen."""
    state = copy.deepcopy(state)
    items = state.setdefault("items", {})
    unknown = []
    stamp = iso(now)
    for item_id in ids:
        entry = items.get(item_id)
        if not entry or not entry.get("node") or entry.get("orphanSince"):
            unknown.append(item_id)
            continue
        if entry.get("terminal"):
            del items[item_id]
            continue
        if entry.get("snooze") and not snooze_status(entry, entry.get("fingerprint"), entry.get("facts") or {},
                                                     now)[0]:
            entry["snooze"] = None  # seeing a returned item ends its snooze
        entry["seenFingerprint"] = entry.get("fingerprint")
        entry["seenFacts"] = dict(entry.get("facts") or {})
        entry["seenAt"] = stamp
        entry["pendingChange"] = None
    return state, unknown


def apply_unseen(state: dict, ids) -> tuple[dict, list[str]]:
    """Mark ids as unseen: the item shows as changed again until it is seen.

    Stored as pendingChange {"code": "unseen"}, which only seen (or a baseline)
    clears. The changed marker is recorded as already notified, so neither this
    act nor a later poll announces the item: no popup, no sound. An item that
    already carries a pending change, or is merged/closed, is changed until seen
    anyway and keeps its own change. seenAt is kept, so the reasons that depend
    on it (new_comment, assigned) are not revived. Returns (state, unknown ids).
    """
    state = copy.deepcopy(state)
    items = state.setdefault("items", {})
    unknown = []
    for item_id in ids:
        entry = _target(items, item_id)
        if entry is None:
            unknown.append(item_id)
            continue
        if entry.get("terminal") or entry.get("pendingChange"):
            continue
        entry["pendingChange"] = {"code": UNSEEN_CHANGE}
        entry["notified"] = sorted(set(entry.get("notified") or []) | {CHANGED_MARK})
    return state, unknown


def _target(items: dict, item_id: str) -> dict | None:
    entry = items.get(item_id)
    if not entry or not entry.get("node") or entry.get("orphanSince"):
        return None
    return entry


def apply_snooze(state: dict, item_id: str, kind: str, now: datetime,
                 tz: tzinfo | None = None) -> tuple[dict, list[str]]:
    """Snooze one item (kind in SNOOZE_KINDS). Returns (state, unknown ids)."""
    state = copy.deepcopy(state)
    entry = _target(state.setdefault("items", {}), item_id)
    if entry is None:
        return state, [item_id]
    entry["snooze"] = snooze_record(kind, entry, now, tz)
    return state, []


def apply_mute(state: dict, item_id: str, muted: bool) -> tuple[dict, list[str]]:
    """Mute or unmute one item. A muted item that gets merged or closed is dropped
    by merge_poll. Returns (state, unknown ids)."""
    state = copy.deepcopy(state)
    items = state.setdefault("items", {})
    entry = items.get(item_id) if not muted else _target(items, item_id)
    if entry is None:
        return state, [item_id]
    entry["muted"] = muted
    return state, []
