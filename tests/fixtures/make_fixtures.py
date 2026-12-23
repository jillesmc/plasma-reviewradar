#!/usr/bin/env python3
"""Regenerate tests/fixtures/scenario_*.json.

Nodes use the exact GraphQL shape returned for contents/code/radar/query.graphql
(checked against the live API), anonymized: logins octocat, alice, bob,
coderabbitai; repos acme/* and octocat/*.

Scenario file format (read by tests/fake_gh.py):
  login      -- the active gh account
  rateLimit  -- the rateLimit block of every GraphQL answer
  search     -- alias -> list of node ids (issueCount = len unless overridden)
  issueCount -- optional alias -> total count (truncation)
  nodes      -- id -> raw GraphQL node
  lookup     -- optional id -> raw node | null, overriding nodes for node lookups
  notifications -- {etag, threads, status?} served by GET /notifications (status 403/404 = unavailable)
"""

import copy
import json
from pathlib import Path

HERE = Path(__file__).parent
ME = "octocat"
RATE = {"cost": 14, "remaining": 4876, "limit": 5000, "resetAt": "2026-12-23T18:40:00Z"}


def actor(login, kind="User"):
    return {"__typename": kind, "login": login}


def event(login, at, kind="User", review=False):
    out = {"author": actor(login, kind) if login else None, "createdAt": at}
    if review:
        out["submittedAt"] = at
    return out


def created_at(number):
    """Default createdAt: a distinct day in December 2026 per item number (sorting fixture)."""
    return f"2026-12-{number % 20 + 1:02d}T09:00:00Z"


def pr(node_id, repo, number, title, author, *, updated, author_type="User", draft=False, state="OPEN",
       decision=None, checks=None, mergeable="MERGEABLE", requests=(), assignees=(), comment=None, review=None,
       created=None):
    owner_url = f"https://github.com/{repo}/pull/{number}"
    return {
        "__typename": "PullRequest",
        "id": node_id,
        "number": number,
        "title": title,
        "url": owner_url,
        "isDraft": draft,
        "state": state,
        "createdAt": created or created_at(number),
        "updatedAt": updated,
        "repository": {"nameWithOwner": repo},
        "author": actor(author, author_type) if author else None,
        "reviewDecision": decision,
        "mergeable": mergeable,
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": checks} if checks else None}}]},
        "reviewRequests": {"nodes": [
            {"requestedReviewer": ({"__typename": "Team", "combinedSlug": login} if kind == "Team"
                                   else {"__typename": kind, "login": login})}
            for kind, login in requests
        ]},
        "assignees": {"nodes": [{"login": a} for a in assignees]},
        "comments": {"nodes": [event(*comment)] if comment else []},
        "reviews": {"nodes": [event(*review, review=True)] if review else []},
    }


def issue(node_id, repo, number, title, author, *, updated, state="OPEN", assignees=(), comment=None, created=None):
    return {
        "__typename": "Issue",
        "id": node_id,
        "number": number,
        "title": title,
        "url": f"https://github.com/{repo}/issues/{number}",
        "state": state,
        "createdAt": created or created_at(number),
        "updatedAt": updated,
        "repository": {"nameWithOwner": repo},
        "author": actor(author) if author else None,
        "assignees": {"nodes": [{"login": a} for a in assignees]},
        "comments": {"nodes": [event(*comment)] if comment else []},
    }


T = "2026-12-23T"
MIXED_NODES = {n["id"]: n for n in [
    pr("PR_kwDOAbc123", "acme/api", 41, "Add retry to uploader", "alice", updated=T + "17:58:12Z",
       decision="REVIEW_REQUIRED", checks="SUCCESS", requests=[("User", ME)]),
    pr("PR_kwDOAbc777", "octocat/dotfiles", 9, "Bump nvim config", ME, updated=T + "17:55:40Z", checks="FAILURE"),
    pr("PR_kwDOAbc201", "acme/api", 50, "Speed up CI cache", ME, updated=T + "17:40:00Z", checks="PENDING",
       requests=[("User", "bob")]),
    pr("PR_kwDOAbc203", "acme/cli", 7, "Add --json flag", ME, updated=T + "17:30:00Z", decision="APPROVED",
       checks="SUCCESS", mergeable="UNKNOWN"),
    pr("PR_kwDOAbc204", "acme/api", 38, "Refactor auth middleware", "bob", updated=T + "16:00:00Z",
       decision="REVIEW_REQUIRED", checks="SUCCESS", comment=(ME, T + "16:00:00Z"),
       review=(ME, T + "15:50:00Z")),
    issue("I_kwDOAbc301", "acme/web", 310, "Flaky login test", ME, updated=T + "14:00:00Z",
          comment=(ME, T + "14:00:00Z")),
    issue("I_kwDOAbc302", "acme/infra", 5, "Rotate staging keys", "bob", updated=T + "15:00:00Z",
          assignees=[ME], comment=("coderabbitai", T + "15:00:00Z", "Bot")),
    pr("PR_kwDOAbc205", "acme/api", 44, "Add rate limiter", ME, updated=T + "17:10:00Z",
       decision="REVIEW_REQUIRED", checks="SUCCESS", requests=[("Team", "acme/platform")],
       review=("coderabbitai", T + "17:10:00Z", "Bot")),
    pr("PR_kwDOAbc401", "acme/api", 60, "Bump deps", "bob", updated=T + "12:00:00Z", checks="SUCCESS",
       requests=[("Team", "acme/platform")]),
    pr("PR_kwDOAbc402", "octocat/dotfiles", 11, "WIP: new prompt", ME, updated=T + "11:00:00Z", draft=True,
       checks="PENDING"),
    pr("PR_kwDOAbc403", "acme/web", 20, "Dark mode", "alice", updated=T + "10:00:00Z", checks="SUCCESS",
       requests=[("Team", "acme/frontend")]),
]}
MIXED_SEARCH = {
    "authored": ["PR_kwDOAbc777", "PR_kwDOAbc201", "PR_kwDOAbc203", "PR_kwDOAbc205", "PR_kwDOAbc402"],
    "direct": ["PR_kwDOAbc123"],
    "team": ["PR_kwDOAbc123", "PR_kwDOAbc401", "PR_kwDOAbc403"],
    "reviewed": ["PR_kwDOAbc204"],
    "issues": ["I_kwDOAbc301"],
    "assigned": ["I_kwDOAbc302"],
}
NOTIFICATIONS = {"etag": 'W/"abc"', "threads": []}


def scenario(nodes, search, **extra):
    out = {"login": ME, "rateLimit": RATE, "search": search, "nodes": nodes, "notifications": NOTIFICATIONS}
    out.update(extra)
    return out


def build():
    out = {}
    out["scenario_mixed"] = scenario(MIXED_NODES, MIXED_SEARCH)
    out["scenario_step2"] = copy.deepcopy(out["scenario_mixed"])

    step1_nodes = copy.deepcopy(MIXED_NODES)
    step1_nodes["PR_kwDOAbc203"]["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = {"state": "PENDING"}
    step1_search = {k: [i for i in v if i != "PR_kwDOAbc123"] for k, v in MIXED_SEARCH.items()}
    out["scenario_step1"] = scenario(step1_nodes, step1_search)

    re_nodes = copy.deepcopy(MIXED_NODES)
    re_nodes["PR_kwDOAbc204"]["reviewRequests"]["nodes"] = [{"requestedReviewer": actor(ME)}]
    re_nodes["PR_kwDOAbc204"]["updatedAt"] = T + "18:02:00Z"
    re_search = copy.deepcopy(MIXED_SEARCH)
    re_search["direct"].append("PR_kwDOAbc204")
    re_search["team"].append("PR_kwDOAbc204")
    out["scenario_rerequest"] = scenario(re_nodes, re_search)

    life_search = copy.deepcopy(MIXED_SEARCH)
    life_search["authored"].remove("PR_kwDOAbc205")
    life_search["assigned"].remove("I_kwDOAbc302")
    merged = copy.deepcopy(MIXED_NODES["PR_kwDOAbc205"])
    merged["state"] = "MERGED"
    merged["mergeable"] = "UNKNOWN"
    out["scenario_lifecycle"] = scenario(MIXED_NODES, life_search,
                                         lookup={"PR_kwDOAbc205": merged, "I_kwDOAbc302": None})

    long_nodes = copy.deepcopy(MIXED_NODES)
    long_nodes["PR_kwDOAbc123"]["title"] = (
        "<b>x</b> **y** Add exponential backoff with jitter to the resumable multipart uploader so that "
        "transient 5xx responses from the storage gateway no longer abort very large artifact uploads"
    )
    long_nodes["PR_kwDOAbc123"]["repository"]["nameWithOwner"] = (
        "acme-international-holdings/platform-observability-pipeline-ingestion-gateway"
    )
    out["scenario_long_text"] = scenario(long_nodes, MIXED_SEARCH)

    many = {}
    for n in range(1, 121):
        node_id = f"PR_kwDOMany{n:03d}"
        many[node_id] = pr(node_id, "acme/monorepo", 1000 + n, f"Agent change {n}", "alice",
                           updated=f"{T}{(n % 12) + 6:02d}:{n % 60:02d}:00Z", decision="REVIEW_REQUIRED",
                           checks="SUCCESS", requests=[("User", ME)])
    out["scenario_120_needs"] = scenario(many, {"authored": [], "direct": list(many), "team": list(many),
                                                "reviewed": [], "issues": [], "assigned": []})
    authored = {}
    for n in range(1, 261):
        node_id = f"PR_kwDOAuth{n:03d}"
        authored[node_id] = pr(node_id, "acme/agents", 2000 + n, f"Agent PR {n}", ME,
                               updated=f"{T}{(n % 12) + 6:02d}:{n % 60:02d}:00Z", checks="PENDING",
                               requests=[("User", "bob")])
    out["scenario_260_authored"] = scenario(authored, {"authored": list(authored), "direct": [], "team": [],
                                                       "reviewed": [], "issues": [], "assigned": []})
    out["scenario_empty"] = scenario({}, {k: [] for k in MIXED_SEARCH})

    # poller and rate limits (S3)
    out["scenario_low_budget"] = scenario(MIXED_NODES, MIXED_SEARCH, rateLimit={**RATE, "remaining": 420})
    out["scenario_notif_404"] = scenario(MIXED_NODES, MIXED_SEARCH, notifications={"status": 404})
    activity = {"etag": 'W/"def"', "threads": [
        {"id": "9001", "reason": "review_requested", "unread": True, "updated_at": T + "18:00:30Z",
         "subject": {"title": "Refactor auth middleware", "type": "PullRequest",
                     "url": "https://api.github.com/repos/acme/api/pulls/38"},
         "repository": {"full_name": "acme/api"}},
    ]}
    out["scenario_activity"] = scenario(re_nodes, re_search, notifications=activity)
    # a busy mention-only thread on an untracked repo never triggers an early full query (E2E-013)
    mention = {"etag": 'W/"men"', "threads": [
        {"id": "9002", "reason": "mention", "unread": True, "updated_at": T + "18:00:30Z",
         "subject": {"title": "Untracked discussion", "type": "PullRequest",
                     "url": "https://api.github.com/repos/compozy/compozy/pulls/99"},
         "repository": {"full_name": "compozy/compozy"}},
    ]}
    out["scenario_mention_untracked"] = scenario(MIXED_NODES, MIXED_SEARCH, notifications=mention)
    # any thread on an item already tracked does (here: a subscribed thread on acme/api#41)
    tracked = {"etag": 'W/"trk"', "threads": [
        {"id": "9003", "reason": "subscribed", "unread": True, "updated_at": T + "18:00:30Z",
         "subject": {"title": "Tracked PR", "type": "PullRequest",
                     "url": "https://api.github.com/repos/acme/api/pulls/41"},
         "repository": {"full_name": "acme/api"}},
    ]}
    out["scenario_activity_tracked"] = scenario(MIXED_NODES, MIXED_SEARCH, notifications=tracked)
    # a review request on an item not tracked yet can create one: early full query
    request = {"etag": 'W/"req"', "threads": [
        {"id": "9004", "reason": "review_requested", "unread": True, "updated_at": T + "18:00:30Z",
         "subject": {"title": "New request", "type": "PullRequest",
                     "url": "https://api.github.com/repos/acme/new/pulls/1"},
         "repository": {"full_name": "acme/new"}},
    ]}
    out["scenario_request_untracked"] = scenario(MIXED_NODES, MIXED_SEARCH, notifications=request)
    # threads on entries that cannot become visible never do (R1-006): the team-requested acme/api#60
    # (out of scope with includeTeamRequests=false), a muted PR and one in an excluded repo
    def subscribed(thread_id, repo, number):
        return {"id": thread_id, "reason": "subscribed", "unread": True, "updated_at": T + "18:00:30Z",
                "subject": {"title": f"{repo}#{number}", "type": "PullRequest",
                            "url": f"https://api.github.com/repos/{repo}/pulls/{number}"},
                "repository": {"full_name": repo}}

    silenced = {"etag": 'W/"sil"', "threads": [
        subscribed("9005", "acme/api", 60), subscribed("9006", "octocat/dotfiles", 9),
        subscribed("9007", "acme/cli", 7),
    ]}
    out["scenario_activity_silenced"] = scenario(MIXED_NODES, MIXED_SEARCH, notifications=silenced)
    # ... but a thread on a draft hidden by includeDrafts=false does (a ready-for-review flip needs a full query)
    draft = {"etag": 'W/"drf"', "threads": [subscribed("9008", "octocat/dotfiles", 11)]}
    out["scenario_activity_draft"] = scenario(MIXED_NODES, MIXED_SEARCH, notifications=draft)
    return out


def main():
    for name, data in build().items():
        indent = 1 if len(data["nodes"]) <= 20 else None  # keep the large generated sets compact
        (HERE / f"{name}.json").write_text(json.dumps(data, indent=indent, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
