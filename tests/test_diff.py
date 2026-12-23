"""Differ unit tests (no I/O). Spec: Core Interfaces `diff`; Business Rules › Changed, lifecycle; US-008, US-013, US-014."""

import copy
import unittest
from datetime import timedelta

from helpers import LOGIN, node

from radar.clock import iso, parse_iso
from radar.diff import Fetched, absent_ids, apply_seen, merge_poll, reconcile
from radar.settings import Settings
from radar.state import empty_state

S = Settings()
T0 = parse_iso("2026-12-23T18:00:00Z")


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def poll(state, nodes, now, *, settings=S, lookups=None, truncated=(), dnd=False):
    """One poll's phase 3: merge GitHub data, then reconcile (baseline on first success)."""
    fetched = Fetched(nodes={n["id"]: copy.deepcopy(n) for n in nodes}, lookups=lookups or {},
                      truncated=list(truncated))
    baseline = state["full"]["lastSuccessAt"] is None
    merged = merge_poll(state, fetched, LOGIN, now)
    merged["full"]["lastSuccessAt"] = iso(now)
    return reconcile(merged, LOGIN, settings, now, dnd, baseline=baseline)


def act_seen(state, ids, now, settings=S):
    updated, unknown = apply_seen(state, ids, now)
    return reconcile(updated, LOGIN, settings, now, False, emit=False), unknown


def row(result, item_id):
    return next((r for r in result.visible if r["id"] == item_id), None)


def fresh():
    return empty_state("github.com", LOGIN, "t")


class ChangeDetection(unittest.TestCase):
    def test_ut020_checks_running_to_failing(self):
        """UT-020: seen with checks PENDING, now FAILURE -> changed with checks running -> failing."""
        r1 = poll(fresh(), [node(author=LOGIN, checks="PENDING")], at(0))
        r2 = poll(r1.state, [node(author=LOGIN, checks="FAILURE")], at(5))
        self.assertTrue(row(r2, "PR_1")["changed"])
        self.assertEqual(row(r2, "PR_1")["change"], {"code": "checks", "from": "running", "to": "failing"})

    def test_ut021_revert_and_change_again(self):
        """UT-021: SUCCESS seen, FAILURE (changed), SUCCESS (not changed); after seen, FAILURE -> changed again."""
        r = poll(fresh(), [node(author=LOGIN, checks="SUCCESS", decision="REVIEW_REQUIRED")], at(0))
        r = poll(r.state, [node(author=LOGIN, checks="FAILURE", decision="REVIEW_REQUIRED")], at(5))
        self.assertTrue(row(r, "PR_1")["changed"])
        r = poll(r.state, [node(author=LOGIN, checks="SUCCESS", decision="REVIEW_REQUIRED")], at(10))
        self.assertFalse(row(r, "PR_1")["changed"])
        r, _ = act_seen(r.state, ["PR_1"], at(11))
        r = poll(r.state, [node(author=LOGIN, checks="FAILURE", decision="REVIEW_REQUIRED")], at(15))
        self.assertTrue(row(r, "PR_1")["changed"])

    def test_ut022_merged_shown_once(self):
        """UT-022: absent + lookup MERGED -> terminal, Changed section, change merged; seen deletes it."""
        open_pr = node(author=LOGIN, checks="PENDING")
        r = poll(fresh(), [open_pr], at(0))
        merged = dict(open_pr, state="MERGED")
        r = poll(r.state, [], at(5), lookups={"PR_1": merged})
        view = row(r, "PR_1")
        self.assertEqual((view["terminal"], view["section"], view["change"]), ("MERGED", "changed", {"code": "merged"}))
        r, _ = act_seen(r.state, ["PR_1"], at(6))
        self.assertNotIn("PR_1", r.state["items"])
        self.assertIsNone(row(r, "PR_1"))

    def test_ut023_new_item_after_baseline(self):
        """UT-023: non-baseline poll with a new id -> changed, change new."""
        r = poll(fresh(), [node("PR_1", author=LOGIN, checks="PENDING")], at(0))
        r = poll(r.state, [node("PR_1", author=LOGIN, checks="PENDING"), node("PR_2", author=LOGIN, checks="PENDING")], at(5))
        self.assertEqual((row(r, "PR_2")["changed"], row(r, "PR_2")["change"]), (True, {"code": "new"}))

    def test_ut024_apply_seen(self):
        """UT-024: apply_seen sets seenFingerprint/seenAt; new_comment drops; fingerprint unchanged."""
        base = node("I_1", kind="issue", author=LOGIN, comment=("alice", "2026-12-23T17:00:00Z"))
        r = poll(fresh(), [node("I_1", kind="issue", author=LOGIN)], at(0))
        r = poll(r.state, [dict(base, latestComment={"login": "alice", "type": "User", "at": iso(at(4))})], at(5))
        self.assertIn({"code": "new_comment", "login": "alice"}, row(r, "I_1")["reasons"])
        fp_before = r.state["items"]["I_1"]["fingerprint"]
        updated, unknown = apply_seen(r.state, ["I_1"], at(6))
        self.assertEqual(unknown, [])
        entry = updated["items"]["I_1"]
        self.assertEqual((entry["seenFingerprint"], entry["seenAt"]), (fp_before, iso(at(6))))
        r2 = reconcile(updated, LOGIN, S, at(6), False, emit=False)
        self.assertNotIn("new_comment", [x["code"] for x in row(r2, "I_1")["reasons"]])
        self.assertEqual(r2.state["items"]["I_1"]["fingerprint"], fp_before)

    def test_ut025_persistent_reason_stays(self):
        """UT-025: ci_failing + changed, then seen -> still needs_me ci_failing, not changed."""
        r = poll(fresh(), [node(author=LOGIN, checks="PENDING")], at(0))
        r = poll(r.state, [node(author=LOGIN, checks="FAILURE")], at(5))
        self.assertTrue(row(r, "PR_1")["changed"])
        r, _ = act_seen(r.state, ["PR_1"], at(6))
        view = row(r, "PR_1")
        self.assertEqual((view["status"], view["reasons"], view["changed"]), ("needs_me", [{"code": "ci_failing"}], False))

    def test_ut026_seen_all_except(self):
        """UT-026: seen-all except B -> A and C not changed, B still changed."""
        ids = ["PR_A", "PR_B", "PR_C"]
        r = poll(fresh(), [node(i, author=LOGIN, checks="PENDING") for i in ids], at(0))
        r = poll(r.state, [node(i, author=LOGIN, checks="SUCCESS", requests=[("User", "bob")]) for i in ids], at(5))
        self.assertTrue(all(row(r, i)["changed"] for i in ids))
        targets = [v["id"] for v in r.visible if v["id"] != "PR_B"]
        r, _ = act_seen(r.state, targets, at(6))
        self.assertEqual({i: row(r, i)["changed"] for i in ids}, {"PR_A": False, "PR_B": True, "PR_C": False})

    def test_ut027_lookup_null_dropped(self):
        """UT-027: absent and lookup null -> entry deleted, no transition."""
        r = poll(fresh(), [node(author=LOGIN, checks="PENDING")], at(0))
        r = poll(r.state, [], at(5), lookups={"PR_1": None})
        self.assertNotIn("PR_1", r.state["items"])
        self.assertEqual(r.transitions, [])

    def test_ut028_withdrawn_request_hidden(self):
        """UT-028: absent and lookup OPEN with no relation -> hidden silently, no transition."""
        requested = node(author="bob", requests=[("User", LOGIN)], relations=("review_requested",))
        r = poll(fresh(), [requested], at(0))
        withdrawn = dict(requested, reviewRequests=[])
        r = poll(r.state, [], at(5), lookups={"PR_1": withdrawn})
        self.assertIsNone(row(r, "PR_1"))
        self.assertEqual(r.transitions, [])
        self.assertEqual(r.state["items"]["PR_1"]["orphanSince"], iso(at(5)))

    def test_ut029_reopened(self):
        """UT-029: terminal CLOSED reappears OPEN -> terminal None, change reopened, status from classification."""
        issue = node("I_1", kind="issue", author=LOGIN)
        r = poll(fresh(), [issue], at(0))
        r = poll(r.state, [], at(5), lookups={"I_1": dict(issue, state="CLOSED")})
        self.assertEqual(row(r, "I_1")["terminal"], "CLOSED")
        r = poll(r.state, [issue], at(10))
        view = row(r, "I_1")
        self.assertEqual((view["terminal"], view["change"], view["status"]), (None, {"code": "reopened"}, "waiting"))


class CountsAndOrder(unittest.TestCase):
    def test_ut040_counts(self):
        """UT-040: 120 needs-me items -> counts.needs_me == 120 (the label caps at 99+ in QML)."""
        nodes = [node(f"PR_{n}", author="alice", requests=[("User", LOGIN)], relations=("review_requested",))
                 for n in range(120)]
        r = poll(fresh(), nodes, at(0))
        self.assertEqual(r.counts["needs_me"], 120)

    def test_ut041_snoozed_not_counted(self):
        """UT-041: snoozed needs-me item excluded from needs_me; counts.snoozed == 1."""
        r = poll(fresh(), [node(author=LOGIN, checks="FAILURE"), node("PR_2", author=LOGIN, checks="FAILURE")], at(0))
        state = copy.deepcopy(r.state)
        state["items"]["PR_2"]["snooze"] = {"until": iso(at(240)), "untilChange": None}
        r = reconcile(state, LOGIN, S, at(1), False)
        self.assertEqual((r.counts["needs_me"], r.counts["snoozed"]), (1, 1))
        self.assertEqual([s["id"] for s in r.silenced["snoozed"]], ["PR_2"])

    def test_ut042_section_order(self):
        """UT-042: items ordered needs_me -> changed -> waiting; no placeholders in the data."""
        r = poll(fresh(), [node("PR_W", author=LOGIN, checks="PENDING"), node("PR_C", author=LOGIN, checks="PENDING")], at(0))
        r = poll(r.state, [node("PR_W", author=LOGIN, checks="PENDING"),
                           node("PR_C", author=LOGIN, checks="PENDING", requests=[("User", "bob")]),
                           node("PR_N", author=LOGIN, checks="FAILURE")], at(5))
        self.assertEqual([v["section"] for v in r.visible], ["needs_me", "changed", "waiting"])
        self.assertTrue(all(v.get("id") for v in r.visible))

    def test_ut043_severity_then_recency(self):
        """UT-043: review_requested before ci_failing despite older; same reason -> newer first."""
        nodes = [
            node("PR_CI", author=LOGIN, checks="FAILURE", updated="2026-12-23T17:00:00Z"),
            node("PR_RR", author="alice", requests=[("User", LOGIN)], relations=("review_requested",),
                 updated="2026-12-23T16:00:00Z"),
            node("PR_CI2", author=LOGIN, checks="FAILURE", updated="2026-12-23T17:30:00Z"),
        ]
        r = poll(fresh(), nodes, at(0))
        self.assertEqual([v["id"] for v in r.visible], ["PR_RR", "PR_CI2", "PR_CI"])

    def test_ut108_any_changed(self):
        """UT-108: changed needs-me + changed waiting -> counts.changed 1, anyChanged 2."""
        r = poll(fresh(), [node("PR_N", author=LOGIN, checks="PENDING"), node("PR_W", author=LOGIN, checks="PENDING")], at(0))
        r = poll(r.state, [node("PR_N", author=LOGIN, checks="FAILURE"),
                           node("PR_W", author=LOGIN, checks="PENDING", requests=[("User", "bob")])], at(5))
        self.assertEqual((r.counts["changed"], r.counts["anyChanged"]), (1, 2))


class SeenAndLifecycle(unittest.TestCase):
    def test_ut098_seen_new_comment_then_same_data(self):
        """UT-098: needs-me only for new_comment -> seen -> next diff on same data: not changed, no transitions."""
        quiet = node("I_1", kind="issue", author=LOGIN)
        commented = dict(quiet, latestComment={"login": "alice", "type": "User", "at": iso(at(3))})
        r = poll(fresh(), [quiet], at(0))
        r = poll(r.state, [commented], at(5))
        self.assertEqual(row(r, "I_1")["reasons"], [{"code": "new_comment", "login": "alice"}])
        r, _ = act_seen(r.state, ["I_1"], at(6))
        r = poll(r.state, [commented], at(10))
        self.assertFalse(row(r, "I_1")["changed"])
        self.assertEqual((r.transitions, r.events["sound"], r.events["popups"]), ([], None, []))

    def test_ut099_seen_assigned_then_same_data(self):
        """UT-099: needs-me only for assigned -> seen -> same data: not changed, no transitions."""
        authored = node("I_1", kind="issue", author="bob", relations=("authored",))
        r = poll(fresh(), [node("I_0", kind="issue", author=LOGIN)], at(0))
        assigned = dict(authored, assignees=[LOGIN], relations=["assigned"])
        r = poll(r.state, [node("I_0", kind="issue", author=LOGIN), assigned], at(5))
        self.assertIn({"code": "assigned"}, row(r, "I_1")["reasons"])
        r, _ = act_seen(r.state, ["I_1"], at(6))
        r = poll(r.state, [node("I_0", kind="issue", author=LOGIN), assigned], at(10))
        self.assertFalse(row(r, "I_1")["changed"])
        self.assertEqual(row(r, "I_1")["reasons"], [{"code": "open"}])
        self.assertEqual((r.transitions, r.events["sound"]), ([], None))

    def test_ut100_flapping_and_tombstone(self):
        """UT-100: lookup still requested -> kept with snooze; no relation -> orphan; back within 3 days; deleted after."""
        requested = node(author="bob", requests=[("User", LOGIN)], relations=("review_requested",))
        r = poll(fresh(), [requested], at(0))
        state = copy.deepcopy(r.state)
        state["items"]["PR_1"]["snooze"] = {"until": iso(at(600)), "untilChange": None}
        before = copy.deepcopy(state["items"]["PR_1"])
        r = poll(state, [], at(5), lookups={"PR_1": requested})
        self.assertEqual(r.state["items"]["PR_1"]["snooze"], before["snooze"])
        self.assertIsNone(r.state["items"]["PR_1"]["orphanSince"])
        self.assertEqual(r.transitions, [])
        # no relation any more -> tombstone
        r = poll(r.state, [], at(10), lookups={"PR_1": dict(requested, reviewRequests=[])})
        self.assertEqual(r.state["items"]["PR_1"]["orphanSince"], iso(at(10)))
        self.assertEqual(r.state["items"]["PR_1"]["snooze"], before["snooze"])
        # returns within 3 days -> restored, no transition
        r = poll(r.state, [requested], at(60 * 24))
        self.assertIsNone(r.state["items"]["PR_1"]["orphanSince"])
        self.assertEqual(r.transitions, [])
        # orphaned again, then 3 days pass -> deleted
        r = poll(r.state, [], at(60 * 25), lookups={"PR_1": dict(requested, reviewRequests=[])})
        self.assertIn("PR_1", r.state["items"])
        r = poll(r.state, [], at(60 * 25 + 3 * 24 * 60 + 1))
        self.assertNotIn("PR_1", r.state["items"])

    def test_ut101_truncated_relation_not_looked_up(self):
        """UT-101: relation authored truncated -> its absent items are not looked up or removed."""
        r = poll(fresh(), [node("PR_A", author=LOGIN), node("PR_R", author="bob", relations=("reviewed",))], at(0))
        truncated = [{"relation": "authored", "shown": 200, "total": 260}]
        self.assertEqual(absent_ids(r.state, set(), truncated), ["PR_R"])
        r = poll(r.state, [], at(5), truncated=truncated, lookups={"PR_R": None})
        self.assertIn("PR_A", r.state["items"])
        self.assertIsNotNone(row(r, "PR_A"))

    def test_ut104_merge_keeps_user_fields(self):
        """UT-104: merge_poll keeps seen/snooze written by act between phases; takes node and rate from fetch."""
        r = poll(fresh(), [node(author=LOGIN, checks="PENDING")], at(0))
        phase1 = copy.deepcopy(r.state)
        fresh_state = copy.deepcopy(phase1)
        fresh_state["items"]["PR_1"]["seenFingerprint"] = "act-fp"
        fresh_state["items"]["PR_1"]["seenAt"] = iso(at(1))
        fresh_state["items"]["PR_1"]["snooze"] = {"until": iso(at(60)), "untilChange": None}
        fetched = Fetched(nodes={"PR_1": node(author=LOGIN, checks="FAILURE")},
                          rate={"remaining": 4000, "limit": 5000, "resetAt": iso(at(30)), "lastCost": 14})
        merged = merge_poll(fresh_state, fetched, LOGIN, at(2))
        entry = merged["items"]["PR_1"]
        self.assertEqual((entry["seenFingerprint"], entry["seenAt"]), ("act-fp", iso(at(1))))
        self.assertEqual(entry["snooze"]["until"], iso(at(60)))
        self.assertEqual(entry["node"]["checks"], "FAILURE")
        self.assertEqual(merged["rate"]["remaining"], 4000)


class BaselineAndScope(unittest.TestCase):
    def test_baseline_silent_and_seen(self):
        """Baseline (first success): every item seen, not changed, no popups or sound (supports IT-001)."""
        nodes = [node("PR_1", author=LOGIN, checks="FAILURE"),
                 node("I_1", kind="issue", author=LOGIN, comment=("alice", "2026-12-23T17:00:00Z"))]
        r = poll(fresh(), nodes, at(0))
        self.assertTrue(r.events["baseline"])
        self.assertEqual((r.events["popups"], r.events["sound"], r.transitions), ([], None, []))
        self.assertFalse(any(v["changed"] for v in r.visible))
        self.assertNotIn("new_comment", [x["code"] for x in row(r, "I_1")["reasons"]])
        again = poll(r.state, nodes, at(5))
        self.assertEqual((again.transitions, again.events["baseline"]), ([], False))

    def test_scope_widening_enters_as_baseline(self):
        """scopeHash change: ids newly in scope enter as baseline (no transitions, not changed)."""
        draft = node("PR_D", author=LOGIN, draft=True, checks="FAILURE")
        r = poll(fresh(), [node("PR_1", author=LOGIN, checks="PENDING"), draft], at(0))
        self.assertIsNone(row(r, "PR_D"))
        wide = Settings(include_drafts=True)
        r = poll(r.state, [node("PR_1", author=LOGIN, checks="PENDING"), draft], at(5), settings=wide)
        self.assertEqual(row(r, "PR_D")["changed"], False)
        self.assertEqual(r.transitions, [])


if __name__ == "__main__":
    unittest.main()
