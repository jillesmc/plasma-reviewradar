"""Classifier unit tests (no I/O). Spec: Core Interfaces `classify`; US-011, US-012, US-015, US-016."""

import re
import unittest

from helpers import LOGIN, ROOT, node, scenario

from radar.classify import (
    RELATIONS, SEVERITY, classify_node, fingerprint_of, facts_of, in_scope, node_in_scope, normalize,
)
from radar.settings import Settings, parse_settings

S = Settings()


def classify_one(n, settings=S, seen_at=None):
    return classify_node(n, LOGIN, settings, seen_at)


def codes(item):
    return tuple(r.code for r in item.reasons)


class NeedsMeReasons(unittest.TestCase):
    def test_ut001_direct_review_request(self):
        """UT-001: direct requested reviewer -> needs_me, review_requested."""
        item = classify_one(node(author="alice", requests=[("User", LOGIN)], relations=("review_requested",),
                                 decision="REVIEW_REQUIRED", checks="SUCCESS"))
        self.assertEqual(item.status, "needs_me")
        self.assertEqual(codes(item), ("review_requested",))
        self.assertIn("review_requested", item.relations)

    def test_ut002_changes_requested(self):
        """UT-002: my PR with CHANGES_REQUESTED."""
        item = classify_one(node(author=LOGIN, decision="CHANGES_REQUESTED", checks="SUCCESS"))
        self.assertEqual(item.status, "needs_me")
        self.assertIn("changes_requested", codes(item))

    def test_ut003_ci_failing(self):
        """UT-003: rollup FAILURE or ERROR -> ci_failing."""
        for state in ("FAILURE", "ERROR"):
            with self.subTest(state=state):
                item = classify_one(node(author=LOGIN, checks=state, decision="REVIEW_REQUIRED"))
                self.assertIn("ci_failing", codes(item))

    def test_ut004_conflict(self):
        """UT-004: mergeable CONFLICTING -> conflict."""
        item = classify_one(node(author=LOGIN, mergeable="CONFLICTING", decision="REVIEW_REQUIRED", checks="SUCCESS"))
        self.assertIn("conflict", codes(item))

    def test_ut005_rerequested_after_review(self):
        """UT-005: reviewed + direct -> review_requested, never awaiting_author (US-016)."""
        item = classify_one(node(author="bob", requests=[("User", LOGIN)], relations=("reviewed", "review_requested"),
                                 comment=(LOGIN, "2026-12-23T16:00:00Z")))
        self.assertEqual(item.status, "needs_me")
        self.assertEqual(codes(item)[0], "review_requested")
        self.assertNotIn("awaiting_author", codes(item))

    def test_ut006_ready_to_merge(self):
        """UT-006: APPROVED + SUCCESS + MERGEABLE + not draft -> ready_to_merge."""
        item = classify_one(node(author=LOGIN, decision="APPROVED", checks="SUCCESS", mergeable="MERGEABLE"))
        self.assertEqual(codes(item), ("ready_to_merge",))

    def test_ut007_new_comment_and_assigned(self):
        """UT-007: human comment after my last seen -> new_comment by @alice; newly assigned -> assigned."""
        issue = node("I_1", kind="issue", author=LOGIN, comment=("alice", "2026-12-23T18:00:00Z"))
        item = classify_one(issue, seen_at="2026-12-23T17:00:00Z")
        self.assertIn("new_comment", codes(item))
        reason = next(r for r in item.reasons if r.code == "new_comment")
        self.assertEqual(reason.to_json(), {"code": "new_comment", "login": "alice"})
        assigned = node("I_2", kind="issue", author="bob", assignees=[LOGIN], relations=("assigned",),
                        assigned_at="2026-12-23T18:00:00Z")
        self.assertEqual(codes(classify_one(assigned, seen_at=None)), ("assigned",))
        # assigned before my last seen: no longer a reason
        self.assertEqual(codes(classify_one(assigned, seen_at="2026-12-23T18:30:00Z")), ("open",))

    def test_ut008_mergeable_unknown(self):
        """UT-008: APPROVED, SUCCESS, UNKNOWN -> waiting checking_mergeable only."""
        item = classify_one(node(author=LOGIN, decision="APPROVED", checks="SUCCESS", mergeable="UNKNOWN"))
        self.assertEqual(item.status, "waiting")
        self.assertEqual(codes(item), ("checking_mergeable",))

    def test_ut009_null_rollup_ready(self):
        """UT-009: no CI (null rollup) still allows ready_to_merge."""
        item = classify_one(node(author=LOGIN, decision="APPROVED", checks=None, mergeable="MERGEABLE"))
        self.assertEqual(codes(item), ("ready_to_merge",))

    def test_ut010_reason_order(self):
        """UT-010: several reasons ordered by severity."""
        item = classify_one(node(author=LOGIN, decision="CHANGES_REQUESTED", checks="FAILURE", mergeable="CONFLICTING"))
        self.assertEqual(codes(item), ("changes_requested", "ci_failing", "conflict"))

    def test_ut011_my_own_comment(self):
        """UT-011: latest comment is mine -> no new_comment."""
        item = classify_one(node("I_1", kind="issue", author=LOGIN, comment=(LOGIN, "2026-12-23T18:00:00Z")),
                            seen_at="2026-12-23T17:00:00Z")
        self.assertNotIn("new_comment", codes(item))


class WaitingReasons(unittest.TestCase):
    def test_ut012_awaiting_review(self):
        """UT-012: no decision, reviewers requested, SUCCESS -> awaiting_review."""
        item = classify_one(node(author=LOGIN, decision=None, requests=[("User", "bob")], checks="SUCCESS"))
        self.assertEqual(item.status, "waiting")
        self.assertEqual(codes(item), ("awaiting_review",))

    def test_ut013_checks_running(self):
        """UT-013: rollup PENDING -> checks_running."""
        item = classify_one(node(author=LOGIN, checks="PENDING"))
        self.assertEqual(item.status, "waiting")
        self.assertIn("checks_running", codes(item))

    def test_ut014_awaiting_author(self):
        """UT-014: only reviewed, latest comment mine -> awaiting_author."""
        item = classify_one(node(author="bob", relations=("reviewed",), comment=(LOGIN, "2026-12-23T16:00:00Z")),
                            seen_at="2026-12-23T15:00:00Z")
        self.assertEqual(codes(item), ("awaiting_author",))

    def test_ut015_issue_open(self):
        """UT-015: authored issue, nothing new -> open."""
        item = classify_one(node("I_1", kind="issue", author=LOGIN))
        self.assertEqual((item.status, codes(item)), ("waiting", ("open",)))


class FingerprintAndBots(unittest.TestCase):
    def test_ut016_title_not_in_fingerprint(self):
        """UT-016: same node differing only in title -> identical fingerprint."""
        a = classify_one(node(title="One"))
        b = classify_one(node(title="Two"))
        self.assertEqual(a.fingerprint, b.fingerprint)

    def test_ut122_created_at_carried_never_a_fact(self):
        """UT-122: createdAt reaches the Item (popup sort) but is no fact: a different createdAt keeps the
        fingerprint and the facts identical."""
        a = classify_one(node(created="2026-12-01T09:00:00Z"))
        b = classify_one(node(created="2026-11-02T09:00:00Z"))
        self.assertEqual((a.created_at, b.created_at), ("2026-12-01T09:00:00Z", "2026-11-02T09:00:00Z"))
        self.assertEqual((a.fingerprint, a.facts), (b.fingerprint, b.facts))
        self.assertNotIn("createdAt", a.facts)
        self.assertIsNone(classify_one(node(created=None)).created_at)  # snapshot null (older state)

    def test_ut017_bot_comment(self):
        """UT-017: Bot comment -> no new_comment, but the fingerprint changes."""
        before = classify_one(node(author=LOGIN, checks="PENDING", comment=("alice", "2026-12-23T10:00:00Z")),
                              seen_at="2026-12-23T11:00:00Z")
        after = classify_one(node(author=LOGIN, checks="PENDING",
                                  comment=("coderabbitai", "2026-12-23T12:00:00Z", "Bot")),
                             seen_at="2026-12-23T11:00:00Z")
        self.assertNotIn("new_comment", codes(after))
        self.assertNotEqual(before.fingerprint, after.fingerprint)

    def test_ut018_bots_as_humans(self):
        """UT-018: botsAsHumans makes the bot comment count as new_comment."""
        settings = parse_settings({"botsAsHumans": ["coderabbitai"]})
        self.assertEqual(settings.bots_as_humans, ("coderabbitai",))
        item = classify_one(node(author=LOGIN, checks="PENDING", comment=("coderabbitai", "2026-12-23T12:00:00Z", "Bot")),
                            settings=settings, seen_at="2026-12-23T11:00:00Z")
        self.assertIn("new_comment", codes(item))

    def test_ut019_missing_author(self):
        """UT-019: comment with author null is non-human."""
        n = node(author=LOGIN, checks="PENDING", comment=(None, "2026-12-23T12:00:00Z"))
        self.assertIsNone(n["latestComment"]["login"])
        self.assertNotIn("new_comment", codes(classify_one(n, seen_at="2026-12-23T11:00:00Z")))

    def test_ut044_draft_and_team(self):
        """UT-044: draft flag kept; team-only request with includeTeamRequests -> team_review."""
        settings = parse_settings({"includeDrafts": True, "includeTeamRequests": True})
        self.assertTrue(classify_one(node(author=LOGIN, draft=True), settings=settings).is_draft)
        team = classify_one(node(author="bob", requests=[("Team", "acme/platform")], relations=("team_requested",)),
                            settings=settings)
        self.assertEqual(team.status, "needs_me")
        self.assertEqual([r.to_json() for r in team.reasons], [{"code": "team_review", "team": "acme/platform"}])
        self.assertEqual(team.teams, ("acme/platform",))



class Scope(unittest.TestCase):
    def test_ut045_in_scope(self):
        """UT-045: draft, team-only and assigned-only items fall out of scope with their switch off."""
        cases = [
            ("draft", node(author=LOGIN, draft=True), {"includeDrafts": False}, {"includeDrafts": True}),
            ("team-only", node(author="bob", requests=[("Team", "acme/platform")], relations=("team_requested",)),
             {"includeTeamRequests": False}, {"includeTeamRequests": True}),
            ("assigned-only", node("I_1", kind="issue", author="bob", assignees=[LOGIN], relations=("assigned",)),
             {"includeAssigned": False}, {"includeAssigned": True}),
        ]
        for name, n, off, on in cases:
            with self.subTest(case=name):
                self.assertFalse(in_scope(classify_one(n, settings=parse_settings(off)), parse_settings(off)))
                self.assertTrue(in_scope(classify_one(n, settings=parse_settings(on)), parse_settings(on)))
        # an item with another relation stays in scope: only the switched-off relation is dropped
        both = node("I_2", kind="issue", author=LOGIN, assignees=[LOGIN], relations=("assigned", "authored"))
        self.assertTrue(node_in_scope(both, parse_settings({"includeAssigned": False})))

    def test_excluded_repos_owner_and_repo(self):
        """excludedRepos: `acme` drops every acme/* repo, `acme/legacy` only that repo (case-insensitive)."""
        owner = parse_settings({"excludedRepos": ["ACME"]})
        repo = parse_settings({"excludedRepos": ["acme/legacy"]})
        self.assertFalse(node_in_scope(node(repo="acme/api"), owner))
        self.assertTrue(node_in_scope(node(repo="acmeco/api"), owner))
        self.assertFalse(node_in_scope(node(repo="acme/Legacy"), repo))
        self.assertTrue(node_in_scope(node(repo="acme/api"), repo))

    def test_invalid_exclusions_dropped(self):
        """Entries that are not owner or owner/repo never reach the search qualifiers (US-022.EC-1)."""
        settings = parse_settings({"excludedRepos": ["acme", "a b", "x/y/z", "acme/legacy", "-org:foo is:closed"]})
        self.assertEqual(settings.excluded_repos, ("acme", "acme/legacy"))

class Normalize(unittest.TestCase):
    def test_normalize_fixture_nodes(self):
        """normalize: recorded GraphQL nodes -> persisted Node fields used by classify and the snapshot."""
        raw = scenario("scenario_mixed")["nodes"]
        pr = normalize(raw["PR_kwDOAbc205"])
        self.assertEqual(pr["kind"], "pr")
        self.assertEqual(pr["repo"], "acme/api")
        self.assertEqual(pr["checks"], "SUCCESS")
        self.assertEqual(pr["reviewRequests"], [{"type": "Team", "login": "acme/platform"}])
        self.assertEqual(pr["latestReview"], {"login": "coderabbitai", "type": "Bot", "at": "2026-12-23T17:10:00Z"})
        self.assertEqual(pr["createdAt"], "2026-12-05T09:00:00Z")
        issue = normalize(raw["I_kwDOAbc302"])
        self.assertEqual((issue["kind"], issue["assignees"], issue["checks"]), ("issue", [LOGIN], None))
        self.assertEqual(facts_of(issue)["lastComment"], "coderabbitai@2026-12-23T15:00:00Z")
        self.assertEqual(len(fingerprint_of(facts_of(pr))), 40)


class PopupGroupOrder(unittest.TestCase):
    """UT-302: contents/ui/filters.js keeps its own copy of these lists for the popup groups."""

    def js_list(self, name):
        text = (ROOT / "contents" / "ui" / "filters.js").read_text(encoding="utf-8")
        match = re.search(r"^var %s = \[(.*?)\];" % name, text, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(match, name)
        return re.findall(r'"([^"]*)"', match.group(1))

    def test_reason_order_is_the_backend_severity(self):
        self.assertEqual(self.js_list("REASON_ORDER"), list(SEVERITY))

    def test_every_backend_relation_has_a_place(self):
        self.assertEqual(sorted(self.js_list("RELATION_ORDER")), sorted(RELATIONS))


if __name__ == "__main__":
    unittest.main()
