"""Pure classification: GraphQL node -> persisted Node -> classified Item.

No I/O. Poll and act share this path: act reclassifies from the persisted
Node without any network call.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Iterable, Mapping

from .clock import parse_iso
from .settings import Settings

RELATIONS = ("authored", "review_requested", "team_requested", "reviewed", "assigned")

NEEDS_ME_REASONS = (
    "review_requested",
    "team_review",
    "changes_requested",
    "ci_failing",
    "conflict",
    "ready_to_merge",
    "new_comment",
    "assigned",
)
WAITING_REASONS = ("awaiting_review", "checks_running", "checking_mergeable", "awaiting_author", "open")
SEVERITY = NEEDS_ME_REASONS + WAITING_REASONS

HUMAN_TYPES = ("User",)
FACT_KEYS = (
    "state",
    "checks",
    "reviewDecision",
    "mergeable",
    "draft",
    "reviewRequests",
    "lastComment",
    "lastReview",
    "assignees",
)


@dataclass(frozen=True)
class Reason:
    code: str
    login: str | None = None
    team: str | None = None

    def to_json(self) -> dict:
        out = {"code": self.code}
        if self.login is not None:
            out["login"] = self.login
        if self.team is not None:
            out["team"] = self.team
        return out


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    repo: str
    number: int
    title: str
    url: str
    author: str | None
    is_draft: bool
    state: str
    relations: frozenset
    status: str
    reasons: tuple
    fingerprint: str
    facts: dict = field(compare=False)
    updated_at: str = ""
    teams: tuple = ()
    created_at: str | None = None  # popup sort only; never a fingerprint fact (None: older state)


# --------------------------------------------------------------------------
# normalize


def _actor(raw: dict | None) -> dict | None:
    if not raw or not raw.get("login"):
        return None
    return {"login": raw["login"], "type": raw.get("__typename") or "Unknown"}


def _last(connection: dict | None) -> dict | None:
    nodes = (connection or {}).get("nodes") or []
    nodes = [n for n in nodes if n]
    return nodes[-1] if nodes else None


def _event(raw: dict | None, at_key: str) -> dict | None:
    if not raw:
        return None
    author = _actor(raw.get("author"))
    at = raw.get(at_key) or raw.get("createdAt")
    if not at:
        return None
    return {
        "login": author["login"] if author else None,
        "type": author["type"] if author else None,
        "at": at,
    }


def _review_requests(raw: dict | None) -> list[dict]:
    out = []
    for node in (raw or {}).get("nodes") or []:
        reviewer = (node or {}).get("requestedReviewer")
        if not reviewer:
            continue
        kind = reviewer.get("__typename") or "Unknown"
        login = reviewer.get("combinedSlug") if kind == "Team" else reviewer.get("login")
        if login:
            out.append({"type": kind, "login": login})
    out.sort(key=lambda r: (r["type"], r["login"].lower()))
    return out


def normalize(raw_node: dict) -> dict:
    """GraphQL PullRequest/Issue node -> the persisted classifier input (Node)."""
    typename = raw_node.get("__typename")
    is_pr = typename == "PullRequest"
    checks = None
    if is_pr:
        commit = _last(raw_node.get("commits"))
        rollup = ((commit or {}).get("commit") or {}).get("statusCheckRollup")
        checks = (rollup or {}).get("state")
    assignees = sorted(
        {a["login"] for a in ((raw_node.get("assignees") or {}).get("nodes") or []) if a and a.get("login")},
        key=str.lower,
    )
    node = {
        "id": raw_node["id"],
        "kind": "pr" if is_pr else "issue",
        "repo": (raw_node.get("repository") or {}).get("nameWithOwner", ""),
        "number": raw_node.get("number"),
        "title": raw_node.get("title") or "",
        "url": raw_node.get("url") or "",
        "author": _actor(raw_node.get("author")),
        "isDraft": bool(raw_node.get("isDraft")) if is_pr else False,
        "state": raw_node.get("state") or "OPEN",
        "createdAt": raw_node.get("createdAt"),
        "updatedAt": raw_node.get("updatedAt"),
        "reviewDecision": raw_node.get("reviewDecision") if is_pr else None,
        "checks": checks,
        "mergeable": raw_node.get("mergeable") if is_pr else None,
        "reviewRequests": _review_requests(raw_node.get("reviewRequests")) if is_pr else [],
        "assignees": assignees,
        "latestComment": _event(_last(raw_node.get("comments")), "createdAt"),
        "latestReview": _event(_last(raw_node.get("reviews")), "submittedAt") if is_pr else None,
        "relations": [],
        "assignedAt": None,
    }
    if "myReviews" in raw_node:
        node["reviewedByMe"] = bool(((raw_node.get("myReviews") or {}).get("totalCount")) or 0)
    return node


def relations_from_node(node: dict, login: str, prior: Iterable[str] = ()) -> set[str]:
    """Relations decided from the item itself (node lookup), never from absence."""
    me = login.lower()
    relations = set()
    author = (node.get("author") or {}).get("login") or ""
    if author.lower() == me:
        relations.add("authored")
    for req in node.get("reviewRequests") or []:
        if req["type"] != "Team" and req["login"].lower() == me:
            relations.add("review_requested")
    if "team_requested" in prior and "review_requested" not in relations:
        if any(req["type"] == "Team" for req in node.get("reviewRequests") or []):
            relations.add("team_requested")
    if any(a.lower() == me for a in node.get("assignees") or []):
        relations.add("assigned")
    if node.get("reviewedByMe") and "authored" not in relations:
        relations.add("reviewed")
    return relations


# --------------------------------------------------------------------------
# facts and fingerprint (GitHub facts only: never status, reasons, seenAt)


def _stamp(event: dict | None) -> str:
    if not event:
        return ""
    return f"{event.get('login') or ''}@{event.get('at') or ''}"


def facts_of(node: dict) -> dict:
    return {
        "state": node.get("state") or "",
        "checks": node.get("checks") or "",
        "reviewDecision": node.get("reviewDecision") or "",
        "mergeable": node.get("mergeable") or "",
        "draft": "true" if node.get("isDraft") else "false",
        "reviewRequests": ",".join(f"{r['type']}:{r['login']}" for r in node.get("reviewRequests") or []),
        "lastComment": _stamp(node.get("latestComment")),
        "lastReview": _stamp(node.get("latestReview")),
        "assignees": ",".join(node.get("assignees") or []),
    }


def fingerprint_of(facts: Mapping[str, str]) -> str:
    payload = {key: facts.get(key, "") for key in FACT_KEYS}
    return hashlib.sha1(json.dumps(payload, sort_keys=True).encode()).hexdigest()


# --------------------------------------------------------------------------
# scope


def _repo_excluded(repo: str, excluded: Iterable[str]) -> bool:
    repo_l = repo.lower()
    owner = repo_l.split("/", 1)[0]
    for entry in excluded:
        entry_l = entry.lower()
        if "/" in entry_l:
            if entry_l == repo_l:
                return True
        elif entry_l == owner:
            return True
    return False


def scoped_relations(relations: Iterable[str], settings: Settings) -> set[str]:
    kept = set(relations)
    if not settings.include_team_requests:
        kept.discard("team_requested")
    if not settings.include_assigned:
        kept.discard("assigned")
    return kept


def node_in_scope(node: dict, settings: Settings) -> bool:
    if node.get("isDraft") and not settings.include_drafts:
        return False
    if _repo_excluded(node.get("repo") or "", settings.excluded_repos):
        return False
    return bool(scoped_relations(node.get("relations") or [], settings))


def in_scope(item: Item, settings: Settings) -> bool:
    return node_in_scope(
        {"isDraft": item.is_draft, "repo": item.repo, "relations": sorted(item.relations)}, settings
    )


# --------------------------------------------------------------------------
# classify


def _is_human(actor: dict | None, settings: Settings) -> bool:
    if not actor or not actor.get("login"):
        return False
    if actor.get("type") in HUMAN_TYPES:
        return True
    bots = {b.lower() for b in settings.bots_as_humans}
    return actor["login"].lower() in bots


def _latest_activity(node: dict) -> dict | None:
    events = [e for e in (node.get("latestComment"), node.get("latestReview")) if e and e.get("at")]
    if not events:
        return None
    return max(events, key=lambda e: parse_iso(e["at"]))


def _newer(at: str | None, seen_at: str | None) -> bool:
    if not at:
        return False
    if not seen_at:
        return True
    return parse_iso(at) > parse_iso(seen_at)


def classify_node(node: dict, login: str, settings: Settings, seen_at: str | None) -> Item:
    me = login.lower()
    relations = set(node.get("relations") or [])
    team_only = "team_requested" in relations and "review_requested" not in relations
    is_pr = node.get("kind") == "pr"
    is_open = (node.get("state") or "OPEN") == "OPEN"
    authored_pr = is_pr and "authored" in relations
    requests = node.get("reviewRequests") or []
    teams = tuple(r["login"] for r in requests if r["type"] == "Team") if "team_requested" in relations else ()
    checks = node.get("checks")
    decision = node.get("reviewDecision")
    mergeable = node.get("mergeable")

    needs: list[Reason] = []
    waiting: list[Reason] = []
    if is_open:
        directly_requested = "review_requested" in relations or any(
            r["type"] != "Team" and r["login"].lower() == me for r in requests
        )
        if is_pr and directly_requested:
            needs.append(Reason("review_requested"))
        elif is_pr and team_only and settings.include_team_requests:
            needs.append(Reason("team_review", team=teams[0] if teams else None))
        if authored_pr:
            if decision == "CHANGES_REQUESTED":
                needs.append(Reason("changes_requested"))
            if checks in ("FAILURE", "ERROR"):
                needs.append(Reason("ci_failing"))
            if mergeable == "CONFLICTING":
                needs.append(Reason("conflict"))
            review_ok = decision == "APPROVED" or (decision is None and not requests)
            if (
                review_ok
                and checks in (None, "SUCCESS")
                and mergeable == "MERGEABLE"
                and not node.get("isDraft")
            ):
                needs.append(Reason("ready_to_merge"))
        if relations & {"authored", "reviewed", "assigned"}:
            activity = _latest_activity(node)
            if (
                activity
                and (activity.get("login") or "").lower() != me
                and _is_human(activity, settings)
                and _newer(activity.get("at"), seen_at)
            ):
                needs.append(Reason("new_comment", login=activity["login"]))
        if "assigned" in relations and (not seen_at or _newer(node.get("assignedAt"), seen_at)):
            needs.append(Reason("assigned"))

        if not needs:
            if authored_pr:
                if requests or decision == "REVIEW_REQUIRED":
                    waiting.append(Reason("awaiting_review"))
                if checks in ("PENDING", "EXPECTED"):
                    waiting.append(Reason("checks_running"))
                if mergeable == "UNKNOWN":
                    waiting.append(Reason("checking_mergeable"))
            elif is_pr and "reviewed" in relations:
                waiting.append(Reason("awaiting_author"))
            if not waiting:
                waiting.append(Reason("open"))

    facts = facts_of(node)
    author = (node.get("author") or {}).get("login")
    return Item(
        id=node["id"],
        kind=node.get("kind") or "issue",
        repo=node.get("repo") or "",
        number=int(node.get("number") or 0),
        title=node.get("title") or "",
        url=node.get("url") or "",
        author=author,
        is_draft=bool(node.get("isDraft")),
        state=node.get("state") or "OPEN",
        relations=frozenset(relations),
        status="needs_me" if needs else "waiting",
        reasons=tuple(needs or waiting),
        fingerprint=fingerprint_of(facts),
        facts=facts,
        updated_at=node.get("updatedAt") or "",
        teams=teams,
        created_at=node.get("createdAt") or None,
    )


def classify(
    nodes: Iterable[dict], login: str, settings: Settings, seen_at: Mapping[str, str | None]
) -> list[Item]:
    return [classify_node(node, login, settings, seen_at.get(node["id"])) for node in nodes]


def severity(item: Item) -> int:
    if not item.reasons:
        return len(SEVERITY)
    return SEVERITY.index(item.reasons[0].code)
