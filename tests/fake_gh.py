#!/usr/bin/env python3
"""Fake gh executable for tests and fixture previews (RADAR_GH=tests/fake_gh.py).

Environment:
  RADAR_FAKE_SCENARIO  fixture set (scenario_mixed, scenario_rerequest, scenario_step1,
                       scenario_step2, scenario_lifecycle, scenario_long_text,
                       scenario_120_needs, scenario_260_authored, scenario_empty) or a failure mode:
                       offline, unauth, secondary, rate_exhausted, slow, crash, graphql_offline
  RADAR_FAKE_BASE      scenario served by `slow` after its delay (default scenario_mixed)
  RADAR_FAKE_DELAY     seconds `slow` sleeps before answering API calls (default 10)
  RADAR_FAKE_LOGIN     overrides the active login (account switch)
  RADAR_FAKE_LOG       append one JSON line per invocation (argv) to this file

It answers:
  gh auth status --active --hostname H --json hosts
  gh api graphql --hostname H -i -F query=@FILE -f operationName=Search|Page|Hydrate|Lookup -f k=v...
  gh api --hostname H -i notifications [-H "If-None-Match: ETAG"]

Scenario `notifications` block: {etag, threads, status?}; status 403/404 answers
"Not Found" (token without the notifications scope). Failure modes: `secondary`
answers every API call with 403 + Retry-After 90; `rate_exhausted` answers
GraphQL with RATE_LIMITED (+ X-RateLimit-Reset) while notifications still work;
`graphql_offline` answers notifications normally and GraphQL with a connection
error (the network drops between the two calls of one tick).
"""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "contents" / "code"))
from radar.gh import BASE_QUERIES  # noqa: E402  (maps a Page query back to its alias)

FIXTURES = Path(__file__).with_name("fixtures")
FAILURE_MODES = {"offline", "unauth", "secondary", "rate_exhausted", "slow", "crash", "graphql_offline"}
PAGE_SIZE = 50  # matches `first: 50` in query.graphql
HEAD_200 = "HTTP/2.0 200 OK\r\nContent-Type: application/json; charset=utf-8\r\n"


def log(argv):
    path = os.environ.get("RADAR_FAKE_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(argv) + "\n")


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def option(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def fields(argv):
    out = []
    for i, arg in enumerate(argv):
        if arg in ("-f", "-F", "--raw-field", "--field") and i + 1 < len(argv):
            key, _, value = argv[i + 1].partition("=")
            out.append((key, value))
    return out


def respond(stdout="", stderr="", code=0):
    sys.stdout.write(stdout)
    sys.stderr.write(stderr)
    sys.exit(code)


def auth_status(argv, data, mode):
    host = option(argv, "--hostname") or "github.com"
    if mode == "unauth":
        respond('{"hosts":{}}\n', f"You are not logged into any accounts on {host}\n", 0)
    login = os.environ.get("RADAR_FAKE_LOGIN") or data.get("login", "octocat")
    entry = {"state": "success", "active": True, "host": host, "login": login, "tokenSource": "keyring",
             "scopes": "notifications, read:org, repo", "gitProtocol": "ssh"}
    respond(json.dumps({"hosts": {host: [entry]}}) + "\n")


def api_failure(mode, is_graphql):
    if mode == "offline" or (mode == "graphql_offline" and is_graphql):
        respond("", "error connecting to api.github.com\ndial tcp: lookup api.github.com: no such host\n", 1)
    if mode == "secondary":
        body = json.dumps({"message": "You have exceeded a secondary rate limit. Please wait a few minutes "
                                      "before you try again.", "documentation_url": "https://docs.github.com"})
        respond("HTTP/2.0 403 Forbidden\r\nRetry-After: 90\r\nContent-Type: application/json\r\n\r\n" + body,
                "gh: You have exceeded a secondary rate limit. (HTTP 403)\n", 1)
    if mode == "rate_exhausted" and is_graphql:
        reset = int(datetime.fromisoformat("2026-12-23T18:40:00+00:00").timestamp())
        body = json.dumps({"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded for user ID 1."}]})
        respond(HEAD_200 + f"X-Ratelimit-Remaining: 0\r\nX-Ratelimit-Reset: {reset}\r\n\r\n" + body,
                "gh: API rate limit exceeded for user ID 1.\n", 1)


def graphql(argv, data, mode):
    values = fields(argv)
    query_file = next((v for k, v in values if k == "query"), "")
    operation = next((v for k, v in values if k == "operationName"), "Search")
    if not query_file.startswith("@") or not Path(query_file[1:]).is_file():
        respond("", "gh: query file not found\n", 1)
    rate = data.get("rateLimit")
    if mode == "crash":
        body = {"data": {"authored": {"issueCount": 1, "nodes": "garbage"}, "rateLimit": rate}}
        respond(HEAD_200 + "\r\n" + json.dumps(body))
    nodes = data.get("nodes", {})
    if operation in ("Lookup", "Hydrate"):
        ids = [v for k, v in values if k == "ids[]"]
        lookup = data.get("lookup", {}) if operation == "Lookup" else {}
        out, errors = [], []
        for index, node_id in enumerate(ids):
            node = lookup[node_id] if node_id in lookup else nodes.get(node_id)
            if node is None:
                errors.append({"type": "NOT_FOUND", "path": ["nodes", index],
                               "message": f"Could not resolve to a node with the global id of '{node_id}'"})
                out.append(None)
                continue
            node = dict(node)
            my_reviews = node.pop("_myReviews", 0)
            if operation == "Lookup" and node.get("__typename") == "PullRequest":
                node["myReviews"] = {"totalCount": my_reviews}
            out.append(node)
        body = {"data": {"nodes": out, "rateLimit": {**rate, "cost": 1}}}
        if errors:
            body["errors"] = errors
        respond(HEAD_200 + "\r\n" + json.dumps(body), "gh: Could not resolve to a node\n" if errors else "",
                1 if errors else 0)
    counts = data.get("issueCount", {})

    def page(alias, offset):  # ids only, like the SearchPage fragment; Hydrate adds the fields
        matches = [{"__typename": nodes[i].get("__typename"), "id": i}
                   for i in data.get("search", {}).get(alias, []) if i in nodes]
        end = offset + PAGE_SIZE
        more = len(matches) > end
        return {"issueCount": counts.get(alias, len(matches)),
                "pageInfo": {"hasNextPage": more, "endCursor": str(end) if more else None},
                "nodes": matches[offset:end]}

    if operation == "Page":
        query = next((v for k, v in values if k == "q"), "")
        alias = next((a for a, base in BASE_QUERIES.items() if query.startswith(base + " ")), None)
        after = next((v for k, v in values if k == "after"), "0")
        body = {"page": page(alias, int(after or 0)), "rateLimit": {**rate, "cost": 1}}
        respond(HEAD_200 + "\r\n" + json.dumps({"data": body}))
    result = {"rateLimit": rate}
    for alias in data.get("search", {}):
        result[alias] = page(alias, 0)
    respond(HEAD_200 + "\r\n" + json.dumps({"data": result}))


def notifications(argv, data):
    note = data.get("notifications") or {}
    if note.get("status") in (403, 404):
        status = note["status"]
        reason = "Forbidden" if status == 403 else "Not Found"
        body = json.dumps({"message": reason, "documentation_url": "https://docs.github.com/rest"})
        respond(f"HTTP/2.0 {status} {reason}\r\nContent-Type: application/json\r\n\r\n" + body,
                f"gh: {reason} (HTTP {status})\n", 1)
    etag = note.get("etag")
    sent = None
    for i, arg in enumerate(argv):
        if arg == "-H" and i + 1 < len(argv) and argv[i + 1].lower().startswith("if-none-match:"):
            sent = argv[i + 1].split(":", 1)[1].strip()
    if etag and sent == etag:
        respond(f"HTTP/2.0 304 Not Modified\r\nEtag: {etag}\r\nX-Poll-Interval: 60\r\n\r\n", "gh: HTTP 304\n", 1)
    respond(HEAD_200 + f"Etag: {etag}\r\nX-Poll-Interval: 60\r\n\r\n" + json.dumps(note.get("threads") or []))


def main(argv):
    log(argv)
    scenario = os.environ.get("RADAR_FAKE_SCENARIO") or "scenario_mixed"
    mode = scenario if scenario in FAILURE_MODES else None
    data = load(os.environ.get("RADAR_FAKE_BASE") or "scenario_mixed") if mode else load(scenario)
    if argv[:2] == ["auth", "status"]:
        auth_status(argv, data, mode)
    if argv[:1] == ["api"]:
        if mode == "slow":
            time.sleep(float(os.environ.get("RADAR_FAKE_DELAY") or 10))
        api_failure(mode, "graphql" in argv)
        if "graphql" in argv:
            graphql(argv, data, mode)
        if "notifications" in argv:
            notifications(argv, data)
    respond("", f"fake gh: unsupported invocation: {' '.join(argv)}\n", 2)


if __name__ == "__main__":
    main(sys.argv[1:])
