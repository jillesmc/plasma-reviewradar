"""The only module that runs gh. RADAR_GH selects another executable.

Every call of one poll shares a Deadline (25 s); each call also has its own
20 s timeout. Errors are mapped to the stable codes of _dx.md § Errors.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

CALL_TIMEOUT_S = 20.0
POLL_DEADLINE_S = 25.0
QUERY_FILE = Path(__file__).with_name("query.graphql")
# Ids per Hydrate or Lookup request. PR fields cost ~0.2 s each on GitHub's side, and a request
# over ~10 s fails with RESOURCE_LIMITS_EXCEEDED, so batches stay small and run in parallel.
HYDRATE_BATCH = 10
HYDRATE_WORKERS = 8
PAGE_CAP = 200  # nodes per alias (pages of `first: 50`); beyond it the relation is truncated

ALIAS_RELATION = {
    "authored": "authored",
    "direct": "review_requested",
    "team": "team_requested",
    "reviewed": "reviewed",
    "issues": "authored",
    "assigned": "assigned",
}
BASE_QUERIES = {
    "authored": "is:pr is:open author:@me",
    "direct": "is:pr is:open user-review-requested:@me -author:@me",
    "team": "is:pr is:open review-requested:@me -author:@me",
    "reviewed": "is:pr is:open reviewed-by:@me -author:@me",
    "issues": "is:issue is:open author:@me",
    "assigned": "is:open assignee:@me",
}
OFFLINE_MARKERS = (
    "dial tcp", "no such host", "connection refused", "network is unreachable", "i/o timeout",
    "could not resolve", "error connecting to", "connection reset", "tls handshake timeout",
    "timeout awaiting", "context deadline exceeded", "temporary failure in name resolution",
)
UNAUTH_MARKERS = ("not logged", "gh auth login", "bad credentials", "requires authentication")


class GhError(Exception):
    def __init__(self, code: str, detail: str = "", retry_after: int | None = None, reset_at: str | None = None):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
        self.retry_after = retry_after
        self.reset_at = reset_at  # ISO time from X-RateLimit-Reset, when GitHub sent it


class Deadline:
    """One shared budget for every gh call of a poll."""

    def __init__(self, seconds: float = POLL_DEADLINE_S):
        self.end = time.monotonic() + seconds

    def remaining(self) -> float:
        return self.end - time.monotonic()


def gh_binary() -> str:
    return os.environ.get("RADAR_GH") or "gh"


def build_queries(excluded_repos=()) -> dict[str, str]:
    """Search strings per alias: archived:false plus one exclusion per entry."""
    suffix = ["archived:false"]
    for entry in excluded_repos:
        entry = entry.strip()
        if entry:
            suffix.append(f"-repo:{entry}" if "/" in entry else f"-org:{entry}")
    tail = " ".join(suffix)
    return {alias: f"{base} {tail}" for alias, base in BASE_QUERIES.items()}


def _run(args: list[str], deadline: Deadline | None) -> subprocess.CompletedProcess:
    timeout = CALL_TIMEOUT_S
    if deadline is not None:
        timeout = min(timeout, deadline.remaining())
        if timeout <= 0:
            raise GhError("offline", "deadline exceeded")
    try:
        return subprocess.run([gh_binary(), *args], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except (FileNotFoundError, PermissionError, NotADirectoryError) as exc:
        raise GhError("gh_missing", str(exc)) from None
    except subprocess.TimeoutExpired:
        raise GhError("offline", f"timeout after {timeout:.0f} s") from None


def parse_http(stdout: str) -> tuple[int | None, dict, str]:
    """Split `gh api -i` output into (status, lower-cased headers, body)."""
    if not stdout.startswith("HTTP/"):
        return None, {}, stdout
    text = stdout.replace("\r\n", "\n")
    head, _, body = text.partition("\n\n")
    lines = head.split("\n")
    try:
        status = int(lines[0].split()[1])
    except (IndexError, ValueError):
        status = None
    headers = {}
    for line in lines[1:]:
        key, sep, value = line.partition(":")
        if sep:
            headers[key.strip().lower()] = value.strip()
    return status, headers, body


def _message(body: str) -> str:
    try:
        data = json.loads(body)
    except ValueError:
        return body.strip()
    if isinstance(data, dict):
        if data.get("message"):
            return str(data["message"])
        errors = data.get("errors")
        if isinstance(errors, list) and errors:
            return str((errors[0] or {}).get("message") or "")
    return ""


def _reset_at(headers: dict) -> str | None:
    value = (headers.get("x-ratelimit-reset") or "").strip()
    if not value.isdigit():
        return None
    return datetime.fromtimestamp(int(value), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def map_error(status: int | None, headers: dict, message: str, stderr: str) -> GhError:
    """Map an HTTP status, headers and messages to a GhError.

    The secondary limit is checked first, before any other 403 mapping.
    """
    text = f"{message}\n{stderr}".lower()
    detail = (message or stderr or "").strip().splitlines()[0] if (message or stderr or "").strip() else ""
    retry = headers.get("retry-after")
    retry_after = int(retry) if retry and retry.strip().isdigit() else None
    if (status in (403, 429) and retry_after is not None) or "secondary rate limit" in text:
        return GhError("secondary_rate_limit", detail, retry_after)
    if status == 401 or any(marker in text for marker in UNAUTH_MARKERS):
        return GhError("gh_unauthenticated", detail)
    if "rate limit exceeded" in text or (status in (403, 429) and headers.get("x-ratelimit-remaining") == "0"):
        return GhError("rate_limited", detail, reset_at=_reset_at(headers))
    if status is None and any(marker in text for marker in OFFLINE_MARKERS):
        return GhError("offline", detail)
    return GhError("api_error", detail)


def active_login(host: str, deadline: Deadline | None = None) -> str:
    """The active gh account for host (`gh auth status --json`, no API cost)."""
    proc = _run(["auth", "status", "--active", "--hostname", host, "--json", "hosts"], deadline)
    try:
        data = json.loads(proc.stdout or "{}")
    except ValueError:
        data = None
    if proc.returncode != 0 and not data:
        raise map_error(None, {}, "", proc.stderr or proc.stdout)
    entries = ((data or {}).get("hosts") or {}).get(host) or []
    for entry in entries:
        if entry.get("active", True) and entry.get("login"):
            return entry["login"]
    raise GhError("gh_unauthenticated", (proc.stderr or "").strip() or f"not logged in to {host}")


def _graphql(host: str, operation: str, fields: list[tuple[str, str]], deadline: Deadline | None,
             tolerate: tuple[str, ...] = ()) -> dict:
    args = ["api", "graphql", "--hostname", host, "-i", "-F", f"query=@{QUERY_FILE}",
            "-f", f"operationName={operation}"]
    for key, value in fields:
        args += ["-f", f"{key}={value}"]
    proc = _run(args, deadline)
    status, headers, body = parse_http(proc.stdout or "")
    if status is None:
        raise map_error(None, {}, _message(proc.stdout or ""), proc.stderr or "")
    if not 200 <= status < 300:
        raise map_error(status, headers, _message(body), proc.stderr or "")
    try:
        payload = json.loads(body)
    except ValueError:
        raise GhError("api_error", "invalid JSON from GitHub") from None
    errors = [e for e in payload.get("errors") or [] if (e or {}).get("type") not in tolerate]
    if errors:
        first = errors[0] or {}
        message = str(first.get("message") or "GraphQL error")
        if first.get("type") == "RATE_LIMITED":
            raise GhError("rate_limited", message, reset_at=_reset_at(headers))
        raise map_error(status, headers, message, "")
    return payload.get("data") or {}


def _rate(data: dict) -> dict | None:
    rate = data.get("rateLimit")
    if not rate:
        return None
    return {"remaining": rate.get("remaining"), "limit": rate.get("limit"), "resetAt": rate.get("resetAt"),
            "lastCost": rate.get("cost")}


def add_cost(rate: dict | None, more: dict | None) -> dict | None:
    """The latest budget reading, with the costs of every request summed."""
    if not more:
        return rate
    cost = ((rate or {}).get("lastCost") or 0) + (more.get("lastCost") or 0)
    return {**more, "lastCost": cost}


def _by_id(host: str, operation: str, ids: list[str], extra: list[tuple[str, str]],
           deadline: Deadline | None) -> tuple[dict, dict | None]:
    """`nodes(ids:)` in batches of HYDRATE_BATCH, HYDRATE_WORKERS at a time.

    Returns (id -> raw node or None, rate with summed lastCost). Missing or inaccessible ids map to None.
    """
    batches = [ids[i:i + HYDRATE_BATCH] for i in range(0, len(ids), HYDRATE_BATCH)]

    def one(batch):
        fields = [("ids[]", i) for i in batch] + extra
        return _graphql(host, operation, fields, deadline, tolerate=("NOT_FOUND", "FORBIDDEN"))

    found: dict = {}
    rate = None
    if not batches:
        return found, rate
    with ThreadPoolExecutor(max_workers=min(HYDRATE_WORKERS, len(batches))) as pool:
        for batch, data in zip(batches, pool.map(one, batches)):  # map re-raises the first GhError
            for item_id, node in zip(batch, data.get("nodes") or [None] * len(batch)):
                found[item_id] = node if node and node.get("id") else None
            rate = add_cost(rate, _rate(data))
    return found, rate


def search_all(host: str, queries: dict[str, str], deadline: Deadline | None = None,
               cap: int = PAGE_CAP) -> tuple[dict, dict | None]:
    """One request with the aliased searches (ids only), `after:` pages per alias up to cap
    nodes, then Hydrate for the fields of every distinct id.

    Returns (alias -> {"issueCount", "nodes", "pageInfo"}, rate with summed lastCost).
    """
    fields = [(alias, queries[alias]) for alias in BASE_QUERIES]
    data = _graphql(host, "Search", fields, deadline)
    rate = _rate(data)
    raw = {}
    for alias in BASE_QUERIES:
        page = data.get(alias) or {"issueCount": 0, "nodes": []}
        found = list(page.get("nodes") or [])
        info = page.get("pageInfo") or {}
        while info.get("hasNextPage") and info.get("endCursor") and len(found) < cap:
            more = _graphql(host, "Page", [("q", queries[alias]), ("after", str(info["endCursor"]))], deadline)
            rate = add_cost(rate, _rate(more))
            next_page = more.get("page") or {}
            found += next_page.get("nodes") or []
            info = next_page.get("pageInfo") or {}
        raw[alias] = {"issueCount": page.get("issueCount") or 0, "nodes": found[:cap], "pageInfo": info}
    ids = list(dict.fromkeys(n["id"] for page in raw.values() for n in page["nodes"] if n and n.get("id")))
    full, hydrate_rate = _by_id(host, "Hydrate", ids, [], deadline)
    rate = add_cost(rate, hydrate_rate)
    for page in raw.values():  # an id gone between Search and Hydrate (deleted, access lost) is dropped
        page["nodes"] = [full[n["id"]] for n in page["nodes"] if n and n.get("id") and full.get(n["id"])]
    return raw, rate


def nodes(host: str, ids: list[str], login: str, deadline: Deadline | None = None) -> tuple[dict, dict | None]:
    """Node lookup by id (state, author, reviewRequests, assignees, my reviews).

    Returns (id -> raw node or None, rate). Missing or inaccessible ids map to None.
    """
    return _by_id(host, "Lookup", ids, [("login", login)], deadline)


def notifications_since(host: str, etag: str | None, deadline: Deadline | None = None) -> tuple[int, str | None, list, int]:
    """GET /notifications with If-None-Match. Returns (status, etag, threads, poll_interval).

    gh exits 1 on 304, so the HTTP status line decides, never the exit code.
    """
    args = ["api", "--hostname", host, "-i", "notifications"]
    if etag:
        args += ["-H", f"If-None-Match: {etag}"]
    proc = _run(args, deadline)
    status, headers, body = parse_http(proc.stdout or "")
    if status is None:
        raise map_error(None, {}, "", proc.stderr or proc.stdout or "")
    try:
        poll_interval = int(headers.get("x-poll-interval") or 60)
    except ValueError:
        poll_interval = 60
    if status == 304:
        return 304, etag, [], poll_interval
    if 200 <= status < 300:
        try:
            threads = json.loads(body or "[]")
        except ValueError:
            threads = []
        return status, headers.get("etag") or etag, threads if isinstance(threads, list) else [], poll_interval
    error = map_error(status, headers, _message(body), proc.stderr or "")
    if error.code == "api_error" and status in (403, 404):
        raise GhError("notifications_unavailable", error.detail)
    raise error
