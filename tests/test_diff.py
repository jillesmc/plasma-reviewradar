"""Differ unit tests (no I/O). Spec: Core Interfaces `diff`; Business Rules › Changed, lifecycle,
Notifications and sound; US-008, US-013, US-014, US-017–US-021."""

import copy
import unittest
from datetime import timedelta
from zoneinfo import ZoneInfo

from helpers import LOGIN, node

from radar.clock import iso, parse_iso
from radar import schedule
from radar.diff import (Fetched, Transition, absent_ids, apply_mute, apply_seen, apply_snooze, apply_unseen,
                        build_events,
                        describe_change, merge_poll, own_change_only, reconcile, tomorrow_morning)
from radar.settings import Settings, scope_hash
from radar.state import empty_state

S = Settings()
T0 = parse_iso("2026-12-23T18:00:00Z")


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def poll(state, nodes, now, *, settings=S, lookups=None, truncated=(), dnd=False, catch_up=False):
    """One poll's phase 3: merge GitHub data, then reconcile (baseline on first success)."""
    fetched = Fetched(nodes={n["id"]: copy.deepcopy(n) for n in nodes}, lookups=lookups or {},
                      truncated=list(truncated))
    baseline = state["full"]["lastSuccessAt"] is None
    merged = merge_poll(state, fetched, LOGIN, now)
    merged["full"]["lastSuccessAt"] = iso(now)
    return reconcile(merged, LOGIN, settings, now, dnd, baseline=baseline, catch_up=catch_up)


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

    def test_ut122_snapshot_created_at_null_for_older_state(self):
        """UT-122: a persisted node without createdAt (older state) -> the snapshot row says null, not ""."""
        r = poll(fresh(), [node(author=LOGIN, created=None), node("PR_2", author=LOGIN)], at(0))
        self.assertIsNone(row(r, "PR_1")["createdAt"])
        self.assertEqual(row(r, "PR_2")["createdAt"], "2026-12-01T09:00:00Z")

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
        self.assertEqual(absent_ids(r.state, set(), truncated, S), ["PR_R"])
        r = poll(r.state, [], at(5), truncated=truncated, lookups={"PR_R": None})
        self.assertIn("PR_A", r.state["items"])
        self.assertIsNotNone(row(r, "PR_A"))

    def test_out_of_scope_items_not_looked_up(self):
        """R1-002: an item from a newly excluded repo leaves search on purpose -> no node lookup on any
        full poll (it is silenced anyway); in-scope absences are still looked up (Safety Invariant 10)."""
        legacy = node("PR_L", repo="acme/legacy", author=LOGIN)
        api = node("PR_A", repo="acme/api", author=LOGIN)
        draft = node("PR_D", author=LOGIN, draft=True)
        r = poll(fresh(), [legacy, api, draft], at(0))
        excluded = Settings(excluded_repos=("acme/legacy",))  # drafts hidden by default
        self.assertEqual(absent_ids(r.state, set(), [], excluded), ["PR_A"])
        r = poll(r.state, [], at(5), settings=excluded, lookups={"PR_A": api})
        self.assertEqual(absent_ids(r.state, set(), [], excluded), ["PR_A"])
        widened = Settings(include_drafts=True)
        self.assertEqual(absent_ids(r.state, set(), [], widened), ["PR_A", "PR_D", "PR_L"])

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

    def test_ut051_scope_widening_enters_as_baseline(self):
        """UT-051: includeDrafts flips on -> 2 drafts enter as baseline (no popups, not changed); hash stored."""
        drafts = [node("PR_D1", author=LOGIN, draft=True, checks="FAILURE"),
                  node("PR_D2", author=LOGIN, draft=True, checks="PENDING")]
        nodes = [node("PR_1", author=LOGIN, checks="PENDING")] + drafts
        r = poll(fresh(), nodes, at(0))
        self.assertIsNone(row(r, "PR_D1"))
        self.assertEqual(r.state["scopeHash"], scope_hash(S))
        wide = Settings(include_drafts=True)
        r = poll(r.state, nodes, at(5), settings=wide)
        self.assertEqual([row(r, i)["changed"] for i in ("PR_D1", "PR_D2")], [False, False])
        self.assertEqual((r.transitions, r.events["popups"], r.events["sound"]), ([], [], None))
        self.assertEqual(r.state["scopeHash"], scope_hash(wide))
        again = poll(r.state, nodes, at(10), settings=wide)
        self.assertEqual(again.transitions, [])

    def test_removed_exclusion_baselines_after_cache_tick(self):
        """A cache tick between the scope change and the next full query keeps the old scopeHash, so items
        fetched for the first time after removing an exclusion still enter as baseline (Safety invariant 7)."""
        narrow = Settings(excluded_repos=("acme",))
        r = poll(fresh(), [node("PR_1", repo="octocat/x", author=LOGIN, checks="PENDING")], at(0), settings=narrow)
        wide = Settings()
        tick = reconcile(r.state, LOGIN, wide, at(1), False, commit_scope=False)
        self.assertEqual(tick.state["scopeHash"], scope_hash(narrow))
        nodes = [node("PR_1", repo="octocat/x", author=LOGIN, checks="PENDING"),
                 node("PR_A", repo="acme/api", author="alice", requests=[("User", LOGIN)],
                      relations=("review_requested",))]
        r = poll(tick.state, nodes, at(5), settings=wide)
        self.assertEqual(row(r, "PR_A")["changed"], False)
        self.assertEqual((r.transitions, r.events["popups"], r.events["sound"]), ([], [], None))
        self.assertEqual(r.state["scopeHash"], scope_hash(wide))

    def test_act_before_poll_after_widening_stays_silent(self):
        """An act (commit_scope=False) evaluating the widened scope first baselines the drafts too;
        the next poll emits nothing for them."""
        draft = node("PR_D", author=LOGIN, draft=True, checks="FAILURE")
        r = poll(fresh(), [draft], at(0))
        wide = Settings(include_drafts=True)
        acted = reconcile(r.state, LOGIN, wide, at(1), False, emit=False, commit_scope=False)
        self.assertEqual(row(acted, "PR_D")["changed"], False)
        self.assertEqual(acted.state["scopeHash"], scope_hash(S))
        r = poll(acted.state, [draft], at(5), settings=wide)
        self.assertEqual((r.transitions, row(r, "PR_D")["changed"]), ([], False))

    def test_ut115_widening_never_baselines_a_stale_node(self):
        """UT-115 (R1-005): an excluded item closes while silenced (never looked up); the exclusion is
        removed and a cache tick or act evaluates first -> it stays out of scope there; the next full
        query looks it up, finds it closed and baselines it: no popup, no sound (Safety invariant 7)."""
        narrow = Settings(excluded_repos=("acme/legacy",), notify_changed=True)
        wide = Settings(notify_changed=True)
        legacy = node("PR_L", repo="acme/legacy", author=LOGIN, checks="PENDING", decision="REVIEW_REQUIRED",
                      requests=[("User", "bob")])
        keep = node("PR_1", author=LOGIN, checks="PENDING", decision="REVIEW_REQUIRED")
        r = poll(fresh(), [keep, legacy], at(0), settings=wide)
        r = poll(r.state, [keep], at(5), settings=narrow)  # excluded: absent from search, never looked up
        self.assertEqual(absent_ids(r.state, {"PR_1"}, [], narrow), [])
        self.assertFalse(r.state["items"]["PR_L"]["inScope"])
        tick = reconcile(r.state, LOGIN, wide, at(6), False, commit_scope=False)
        acted = reconcile(r.state, LOGIN, wide, at(6), False, emit=False, commit_scope=False)
        for evaluated in (tick, acted):
            self.assertIsNone(row(evaluated, "PR_L"))
            self.assertEqual((evaluated.transitions, evaluated.events["sound"]), ([], None))
            self.assertFalse(evaluated.state["items"]["PR_L"]["inScope"])
            self.assertEqual(evaluated.state["scopeHash"], scope_hash(narrow))
        self.assertEqual(absent_ids(tick.state, {"PR_1"}, [], wide), ["PR_L"])
        r = poll(tick.state, [keep], at(8), settings=wide, lookups={"PR_L": dict(legacy, state="CLOSED")})
        self.assertEqual((r.transitions, r.events["popups"], r.events["sound"], r.events["summary"]),
                         ([], [], None, None))
        self.assertEqual((row(r, "PR_L")["section"], row(r, "PR_L")["change"]), ("changed", {"code": "closed"}))
        again = poll(r.state, [keep], at(11), settings=wide)
        self.assertEqual(again.transitions, [])

    def test_ut080_out_of_scope_counted_never_notified(self):
        """UT-080: out-of-scope items -> counts.out_of_scope equals their number; never in transitions."""
        base = [mine(0)]
        r = poll(fresh(), base, at(0))
        noisy = [node("PR_T1", author="bob", requests=[("Team", "acme/platform")], relations=("team_requested",)),
                 node("PR_T2", author="bob", requests=[("Team", "acme/platform")], relations=("team_requested",)),
                 node("PR_D", author=LOGIN, draft=True, checks="FAILURE"),
                 node("PR_X", repo="legacy/app", author="alice", requests=[("User", LOGIN)],
                      relations=("review_requested",))]
        settings = Settings(excluded_repos=("legacy",))
        r = poll(r.state, base + noisy, at(5), settings=settings)
        self.assertEqual(r.counts["out_of_scope"], 4)
        self.assertEqual([v["id"] for v in r.visible], ["PR_M0"])
        self.assertEqual((r.transitions, r.events["popups"], r.events["sound"]), ([], [], None))
        self.assertEqual(r.counts["needs_me"] + r.counts["changed"] + r.counts["waiting"], 1)

def needs(n):
    """A PR whose review is directly requested from me (needs_me / review_requested)."""
    return node(f"PR_N{n}", author="alice", requests=[("User", LOGIN)], relations=("review_requested",))


def mine(n, **kw):
    """My PR waiting on checks (waiting / checks_running)."""
    return node(f"PR_M{n}", author=LOGIN, checks="PENDING", decision="REVIEW_REQUIRED", **kw)


def classes(n_needs=0, n_changed=0, n_waiting=0):
    """Transitions of the three classes, as diff would produce them."""
    out = [Transition(f"PR_N{i}", "entered_needs_me", "review_requested", {"code": "review_requested"})
           for i in range(n_needs)]
    out += [Transition(f"PR_C{i}", "became_changed", "approved", {"code": "approved"}) for i in range(n_changed)]
    out += [Transition(f"PR_W{i}", "entered_waiting", "awaiting_review", {"code": "awaiting_review"})
            for i in range(n_waiting)]
    return out


ALL_SOUNDS = Settings(sound_needs_me=True, sound_changed=True, sound_waiting=True)


class Notifications(unittest.TestCase):
    def setup_changes(self, settings=S, n_needs=2, n_changed=3, catch_up=False, now=at(5)):
        """Baseline with my PRs, then n_needs new review requests and n_changed of my PRs changed."""
        base = [mine(i) for i in range(n_changed)]
        r = poll(fresh(), base, at(0), settings=settings)
        changed = [mine(i, requests=[("User", "bob")]) for i in range(n_changed)]
        return poll(r.state, changed + [needs(i) for i in range(n_needs)], now, settings=settings,
                    catch_up=catch_up)

    def test_ut030_baseline_silent(self):
        """UT-030: baseline with 5 items, 2 needs-me -> baseline, no popups, no sound, nothing changed."""
        r = poll(fresh(), [needs(0), needs(1), mine(0), mine(1), mine(2)], at(0))
        self.assertTrue(r.events["baseline"])
        self.assertEqual((r.events["popups"], r.events["sound"], r.events["summary"]), ([], None, None))
        self.assertEqual(r.counts["needs_me"], 2)
        self.assertFalse(any(v["changed"] for v in r.visible))

    def test_ut031_needs_me_popup(self):
        """UT-031: one item enters needs_me -> one popup with codes only, sound needs_me."""
        r = poll(fresh(), [mine(0)], at(0))
        pr = node("PR_kwDOAbc123", author="alice", requests=[("User", LOGIN)], relations=("review_requested",))
        r = poll(r.state, [mine(0), pr], at(5))
        self.assertEqual(r.events["popups"], [{"itemId": "PR_kwDOAbc123", "transition": "entered_needs_me",
                                               "reason": {"code": "review_requested"}}])
        self.assertEqual((r.events["sound"], r.events["summary"]), ("needs_me", None))

    def test_ut031_new_waiting_item_is_entered_waiting(self):
        """A brand-new waiting item is entered_waiting (never became_changed): no popup, no sound by default."""
        r = poll(fresh(), [mine(0)], at(0))
        r = poll(r.state, [mine(0), mine(1)], at(5))
        self.assertEqual([(t.item_id, t.kind) for t in r.transitions], [("PR_M1", "entered_waiting")])
        self.assertEqual((r.events["popups"], r.events["sound"]), ([], None))
        again = poll(r.state, [mine(0), mine(1)], at(10))
        self.assertEqual(again.transitions, [])

    def test_ut032_notify_changed_popup(self):
        """UT-032: notify_changed=True; one became_changed -> popup with its change object."""
        settings = Settings(notify_changed=True)
        r = self.setup_changes(settings, n_needs=0, n_changed=1)
        self.assertEqual(r.events["popups"], [{"itemId": "PR_M0", "transition": "became_changed",
                                               "change": {"code": "rerequested"}}])
        self.assertEqual(r.events["sound"], "changed")
        default = self.setup_changes(S, n_needs=0, n_changed=1)
        self.assertEqual((default.events["popups"], default.events["sound"]), ([], "changed"))

    def test_ut033_coalesce_over_three(self):
        """UT-033: 4 needs-me -> coalesced summary, no popups; exactly 3 -> 3 popups."""
        r = self.setup_changes(n_needs=4, n_changed=0)
        self.assertEqual(r.events["popups"], [])
        self.assertEqual(r.events["summary"], {"kind": "coalesced", "counts": {"needs_me": 4},
                                               "itemIds": ["PR_N0", "PR_N1", "PR_N2", "PR_N3"]})
        self.assertEqual(r.events["sound"], "needs_me")
        three = self.setup_changes(n_needs=3, n_changed=0)
        self.assertEqual((len(three.events["popups"]), three.events["summary"]), (3, None))

    def test_ut034_idempotent(self):
        """UT-034: the same data twice -> the second run has no transitions, popups or sound."""
        r = self.setup_changes(Settings(notify_changed=True))
        self.assertTrue(r.transitions)
        again = poll(r.state, [mine(i, requests=[("User", "bob")]) for i in range(3)] + [needs(0), needs(1)], at(10))
        self.assertEqual((again.transitions, again.events["popups"], again.events["sound"]), ([], [], None))

    def test_ut035_recurrence_notifies_again(self):
        """UT-035: ci_failing notified -> SUCCESS clears the key -> FAILURE popups again."""
        pr = lambda checks: node(author=LOGIN, checks=checks, decision="REVIEW_REQUIRED")  # noqa: E731
        r = poll(fresh(), [pr("PENDING")], at(0))
        r = poll(r.state, [pr("FAILURE")], at(5))
        self.assertEqual(r.events["popups"][0]["reason"], {"code": "ci_failing"})
        self.assertIn("entered_needs_me:ci_failing", r.state["items"]["PR_1"]["notified"])
        r = poll(r.state, [pr("SUCCESS")], at(10))
        self.assertNotIn("entered_needs_me:ci_failing", r.state["items"]["PR_1"]["notified"])
        self.assertEqual(r.events["popups"], [])
        r = poll(r.state, [pr("FAILURE")], at(15))
        self.assertEqual(r.events["popups"], [{"itemId": "PR_1", "transition": "entered_needs_me",
                                               "reason": {"code": "ci_failing"}}])

    def test_needs_me_to_waiting_while_changed_is_entered_waiting(self):
        """R1-001: my PR's CI fails (needs me, changed, not opened), I push a fix and CI runs again ->
        needs-me -> waiting is entered_waiting (waiting sound off by default), never became_changed."""
        pr = lambda checks: node(author=LOGIN, checks=checks, decision="REVIEW_REQUIRED",  # noqa: E731
                                 requests=[("User", "bob")])
        r = poll(fresh(), [pr("SUCCESS")], at(0))
        r = poll(r.state, [pr("FAILURE")], at(5))
        self.assertEqual([(t.kind, t.reason) for t in r.transitions], [("entered_needs_me", "ci_failing")])
        r = poll(r.state, [pr("PENDING")], at(10))
        self.assertEqual([(t.kind, t.reason) for t in r.transitions], [("entered_waiting", "awaiting_review")])
        self.assertEqual((r.events["sound"], r.events["popups"]), (None, []))
        self.assertEqual((row(r, "PR_1")["section"], row(r, "PR_1")["change"]),
                         ("changed", {"code": "checks", "from": "passing", "to": "running"}))
        again = poll(r.state, [pr("PENDING")], at(15))
        self.assertEqual(again.transitions, [])
        # seen, then a real false -> true while waiting is became_changed again
        seen, _ = act_seen(again.state, ["PR_1"], at(16))
        r = poll(seen.state, [pr("SUCCESS")], at(20))
        self.assertEqual([(t.kind, t.reason) for t in r.transitions], [("became_changed", "checks")])
        self.assertEqual(r.events["sound"], "changed")

    def test_my_own_reply_is_not_announced(self):
        """R1-001 + my own actions: alice comments on a PR I reviewed (needs me); I reply on github.com
        without opening it from the widget -> entered_waiting, not changed (implicit seen), no sound."""
        kw = dict(author="alice", relations=("reviewed",), checks="SUCCESS")
        r = poll(fresh(), [node("PR_2", **kw)], at(0))
        r = poll(r.state, [node("PR_2", comment=("alice", "2026-12-23T18:05:00Z"), **kw)], at(5))
        self.assertEqual([(t.kind, t.reason) for t in r.transitions], [("entered_needs_me", "new_comment")])
        r = poll(r.state, [node("PR_2", comment=(LOGIN, "2026-12-23T18:15:00Z"), **kw)], at(20),
                 settings=ALL_SOUNDS)
        self.assertEqual([(t.kind, t.reason) for t in r.transitions], [("entered_waiting", "awaiting_author")])
        self.assertNotIn("became_changed", [t.kind for t in r.transitions])
        self.assertEqual((row(r, "PR_2")["changed"], row(r, "PR_2")["change"], row(r, "PR_2")["section"]),
                         (False, None, "waiting"))
        self.assertNotEqual(r.events["sound"], "changed")

    def test_change_summary_skips_my_own_activity(self):
        """R1-001: describe_change names the latest comment/review by someone other than me."""
        seen = {"lastComment": "", "lastReview": ""}
        mine_only = {"lastComment": f"{LOGIN.upper()}@2026-12-23T18:10:00Z", "lastReview": ""}
        self.assertEqual(describe_change(seen, mine_only, LOGIN), {"code": "updated"})
        both = {"lastComment": f"{LOGIN}@2026-12-23T18:10:00Z", "lastReview": "alice@2026-12-23T18:05:00Z"}
        self.assertEqual(describe_change(seen, both, LOGIN), {"code": "review", "login": "alice"})
        other = {"lastComment": "bob@2026-12-23T18:10:00Z", "lastReview": ""}
        self.assertEqual(describe_change(seen, other, LOGIN), {"code": "comment", "login": "bob"})

    def requested(self, **kw):
        """A PR by alice whose review is requested from me, or (after my review) reviewed by me."""
        base = dict(author="alice", checks="SUCCESS", decision="REVIEW_REQUIRED")
        base.update(kw)
        if "requests" not in kw:
            base["requests"] = [("User", LOGIN), ("User", "bob")]
            base.setdefault("relations", ("review_requested",))
        return node("PR_R", **base)

    def test_ut111_my_review_on_requested_pr_is_not_a_change(self):
        """UT-111: a review-requested PR, opened from the widget; I submit a comment review on github.com
        (my request is removed) -> not changed, no became_changed, no sound; the seen facts advance."""
        r = poll(fresh(), [self.requested()], at(0))
        seen, _ = act_seen(r.state, ["PR_R"], at(1))
        after = self.requested(review=(LOGIN, "2026-12-23T18:04:00Z"), requests=[("User", "bob")],
                               relations=("reviewed",))
        r = poll(seen.state, [after], at(5))
        self.assertEqual([(t.kind, t.reason) for t in r.transitions], [("entered_waiting", "awaiting_author")])
        self.assertEqual((r.events["sound"], r.events["popups"]), (None, []))
        self.assertEqual((row(r, "PR_R")["changed"], row(r, "PR_R")["change"], row(r, "PR_R")["section"]),
                         (False, None, "waiting"))
        entry = r.state["items"]["PR_R"]
        self.assertEqual((entry["seenFingerprint"], entry["seenFacts"]), (entry["fingerprint"], entry["facts"]))
        self.assertEqual(r.counts["anyChanged"], 0)
        again = poll(r.state, [after], at(10), settings=ALL_SOUNDS)
        self.assertEqual((again.transitions, again.events["sound"]), ([], None))

    def test_ut112_my_approval_changing_review_decision_is_not_a_change(self):
        """UT-112: my approval moves reviewDecision REVIEW_REQUIRED -> APPROVED (and removes my request)
        -> not changed, no became_changed popup or changed sound, even with every class enabled."""
        settings = Settings(notify_changed=True, sound_needs_me=True, sound_changed=True, sound_waiting=False)
        r = poll(fresh(), [self.requested()], at(0), settings=settings)
        seen, _ = act_seen(r.state, ["PR_R"], at(1), settings=settings)
        approved = self.requested(decision="APPROVED", review=(LOGIN, "2026-12-23T18:04:00Z"),
                                  requests=[("User", "bob")], relations=("reviewed",))
        r = poll(seen.state, [approved], at(5), settings=settings)
        self.assertNotIn("became_changed", [t.kind for t in r.transitions])
        self.assertEqual((r.events["sound"], r.events["popups"]), (None, []))
        self.assertEqual((row(r, "PR_R")["changed"], row(r, "PR_R")["change"]), (False, None))

    def test_ut113_change_by_someone_else_after_my_review_counts(self):
        """UT-113: after my review was absorbed, bob comments -> changed as usual (summary names bob,
        new_comment needs me); a CI change by others on a seen item -> became_changed with the changed sound."""
        r = poll(fresh(), [self.requested()], at(0))
        mine_kw = dict(review=(LOGIN, "2026-12-23T18:04:00Z"), requests=[("User", "bob")], relations=("reviewed",))
        r = poll(r.state, [self.requested(**mine_kw)], at(5))
        self.assertFalse(row(r, "PR_R")["changed"])
        r2 = poll(r.state, [self.requested(comment=("bob", "2026-12-23T18:08:00Z"), **mine_kw)], at(10))
        self.assertEqual((row(r2, "PR_R")["changed"], row(r2, "PR_R")["change"]),
                         (True, {"code": "comment", "login": "bob"}))
        self.assertEqual([(t.kind, t.reason) for t in r2.transitions], [("entered_needs_me", "new_comment")])
        self.assertEqual(r2.events["sound"], "needs_me")
        r3 = poll(r.state, [self.requested(checks="FAILURE", **mine_kw)], at(10))
        self.assertEqual([(t.kind, t.reason) for t in r3.transitions], [("became_changed", "checks")])
        self.assertEqual(r3.events["sound"], "changed")
        # my review together with someone else's fact change is not absorbed
        both = self.requested(checks="FAILURE", review=(LOGIN, "2026-12-23T18:04:00Z"),
                              requests=[("User", "bob")], relations=("reviewed",))
        r4 = poll(poll(fresh(), [self.requested()], at(0)).state, [both], at(5))
        self.assertEqual(row(r4, "PR_R")["change"], {"code": "checks", "from": "passing", "to": "failing"})

    def test_ut114_own_change_only_rule(self):
        """UT-114: own_change_only explains a fact only by my own latest comment/review."""
        seen = {"state": "OPEN", "checks": "SUCCESS", "reviewDecision": "REVIEW_REQUIRED", "mergeable": "MERGEABLE",
                "draft": "false", "reviewRequests": f"Team:acme/core,User:bob,User:{LOGIN}", "lastComment": "",
                "lastReview": "", "assignees": ""}
        my_review = {"lastReview": f"{LOGIN.upper()}@2026-12-23T18:04:00Z"}
        self.assertTrue(own_change_only(seen, {**seen, "lastComment": f"{LOGIN}@t"}, LOGIN))
        self.assertTrue(own_change_only(seen, {**seen, **my_review, "reviewDecision": "APPROVED",
                                               "reviewRequests": "Team:acme/core,User:bob"}, LOGIN))
        self.assertTrue(own_change_only(seen, {**seen, **my_review, "reviewRequests": "User:bob"}, LOGIN,
                                        team_requested=True))
        not_mine = [
            {**seen, "reviewDecision": "APPROVED"},                                   # no review by me
            {**seen, "lastComment": f"{LOGIN}@t", "reviewDecision": "APPROVED"},      # a comment explains no decision
            {**seen, **my_review, "reviewRequests": f"Team:acme/core,User:{LOGIN}"},  # bob's request removed
            {**seen, **my_review, "reviewRequests": f"{seen['reviewRequests']},User:carol"},  # added request
            {**seen, **my_review, "reviewRequests": "User:bob"},                      # team removed, not team-requested
            {**seen, **my_review, "checks": "FAILURE"},                               # CI is never mine
            {**seen, "lastComment": "alice@t"},
            dict(seen),                                                               # nothing moved
        ]
        for facts in not_mine:
            self.assertFalse(own_change_only(seen, facts, LOGIN), facts)
        self.assertFalse(own_change_only(None, {**seen, "lastComment": f"{LOGIN}@t"}, LOGIN))
        self.assertFalse(own_change_only(seen, {**seen, "lastComment": f"{LOGIN}@t"}, ""))

    def test_ut036_one_sound_by_priority(self):
        """UT-036: one sound per poll, needs_me > changed > waiting; waiting off by default."""
        self.assertEqual(build_events(classes(2, 1, 3), ALL_SOUNDS, False)["sound"], "needs_me")
        self.assertEqual(build_events(classes(0, 1, 1), ALL_SOUNDS, False)["sound"], "changed")
        self.assertEqual(build_events(classes(0, 0, 1), ALL_SOUNDS, False)["sound"], "waiting")
        self.assertIsNone(build_events(classes(0, 0, 1), S, False)["sound"])

    def test_ut038_disabled_class_falls_through(self):
        """UT-038: needs_me sound off -> changed plays; all off -> no sound."""
        self.assertEqual(build_events(classes(1, 1, 0), Settings(sound_needs_me=False), False)["sound"], "changed")
        off = Settings(sound_needs_me=False, sound_changed=False, sound_waiting=False)
        self.assertIsNone(build_events(classes(1, 1, 1), off, False)["sound"])

    def test_ut039_dnd_keeps_popup_drops_sound(self):
        """UT-039: dnd=True with a needs-me transition -> popup emitted, sound None."""
        r = poll(fresh(), [mine(0)], at(0))
        r = poll(r.state, [mine(0), needs(0)], at(5), dnd=True)
        self.assertEqual(len(r.events["popups"]), 1)
        self.assertIsNone(r.events["sound"])

    def test_ut050_catch_up_summary(self):
        """UT-050: last tick and success 45 min ago (full 180 s) -> catch-up: one summary, no popups, one sound."""
        prev = fresh()
        prev["lastTickAt"] = prev["full"]["lastSuccessAt"] = iso(at(-45))
        self.assertTrue(schedule.catch_up_due(prev, at(0), Settings(full_interval=180)))
        r = self.setup_changes(Settings(notify_changed=True), catch_up=True)
        self.assertEqual(r.events["popups"], [])
        self.assertEqual(r.events["summary"]["kind"], "catch_up")
        self.assertEqual(r.events["summary"]["counts"], {"needs_me": 2, "changed": 3})
        self.assertEqual(sorted(r.events["summary"]["itemIds"]), ["PR_M0", "PR_M1", "PR_M2", "PR_N0", "PR_N1"])
        self.assertEqual(r.events["sound"], "needs_me")

    def test_ut103_summary_counts_popup_classes_only(self):
        """UT-103: catch-up with default notify_changed=False counts needs_me only; no popup class -> no summary."""
        r = self.setup_changes(S, catch_up=True)
        self.assertEqual(r.events["summary"]["counts"], {"needs_me": 2})
        self.assertEqual(sorted(r.events["summary"]["itemIds"]), ["PR_N0", "PR_N1"])
        silent = Settings(notify_needs_me=False, notify_changed=False, notify_waiting=False)
        r = self.setup_changes(silent, catch_up=True)
        self.assertEqual((r.events["summary"], r.events["popups"], r.events["sound"]), (None, [], "needs_me"))
        coalesced = build_events(classes(2, 3, 0), Settings(notify_changed=False), False)
        self.assertEqual((coalesced["summary"], len(coalesced["popups"])), (None, 2))  # 2 popups: under the cap

    def test_silenced_items_never_notify(self):
        """Safety invariant 9: a snoozed item entering needs-me makes no transition, popup or sound."""
        r = poll(fresh(), [mine(0)], at(0))
        state = copy.deepcopy(r.state)
        state["items"]["PR_M0"]["snooze"] = {"until": iso(at(240)), "untilChange": None}
        r = poll(state, [node("PR_M0", author=LOGIN, checks="FAILURE", decision="REVIEW_REQUIRED")], at(5))
        self.assertEqual((r.transitions, r.events["popups"], r.events["sound"]), ([], [], None))


def act(state, change, now, settings=S):
    """An act verb: change user fields, then reclassify without emitting (no network)."""
    updated, unknown = change(state)
    return reconcile(updated, LOGIN, settings, now, False, emit=False, commit_scope=False), unknown


class SnoozeAndMute(unittest.TestCase):
    """Spec: Business Rules › Snooze, Mute; Safety invariant 9; US-026, US-027."""

    def test_ut052_snooze_for_4h(self):
        """UT-052: snooze 4h at 18:00 -> hidden; 21:59 still hidden; 22:00 visible, changed, snooze_ended."""
        r = poll(fresh(), [mine(0)], at(0))
        r, unknown = act(r.state, lambda st: apply_snooze(st, "PR_M0", "4h", at(0)), at(0))
        self.assertEqual(unknown, [])
        self.assertIsNone(row(r, "PR_M0"))
        self.assertEqual(r.silenced["snoozed"], [{"id": "PR_M0", "repo": "acme/api", "number": 1, "title": "Title",
                                                  "until": "2026-12-23T22:00:00Z"}])
        r = poll(r.state, [mine(0)], at(239))
        self.assertIsNone(row(r, "PR_M0"))
        self.assertEqual(r.counts["snoozed"], 1)
        r = poll(r.state, [mine(0)], at(240))
        self.assertEqual((row(r, "PR_M0")["changed"], row(r, "PR_M0")["change"]), (True, {"code": "snooze_ended"}))
        self.assertEqual((row(r, "PR_M0")["section"], r.counts["snoozed"]), ("changed", 0))
        self.assertIsNone(r.state["items"]["PR_M0"]["snooze"])
        # stays changed until seen, then quiet
        r = poll(r.state, [mine(0)], at(245))
        self.assertEqual(row(r, "PR_M0")["change"], {"code": "snooze_ended"})
        r, _ = act_seen(r.state, ["PR_M0"], at(246))
        self.assertFalse(row(r, "PR_M0")["changed"])

    def test_ut053_until_tomorrow_is_0900_local(self):
        """UT-053: tomorrow = 09:00 local on the next calendar date (23:30 -> next day; 00:30 -> the day after)."""
        sp = ZoneInfo("America/Sao_Paulo")  # UTC-03:00
        self.assertEqual(iso(tomorrow_morning(parse_iso("2026-12-24T02:30:00Z"), sp)), "2026-12-24T12:00:00Z")
        self.assertEqual(iso(tomorrow_morning(parse_iso("2026-12-24T03:30:00Z"), sp)), "2026-12-25T12:00:00Z")
        berlin = ZoneInfo("Europe/Berlin")  # DST: 09:00 is 08:00Z in winter, 07:00Z in summer
        self.assertEqual(iso(tomorrow_morning(parse_iso("2026-03-28T12:00:00Z"), berlin)), "2026-03-29T07:00:00Z")
        r = poll(fresh(), [mine(0)], at(0))
        r, _ = act(r.state, lambda st: apply_snooze(st, "PR_M0", "tomorrow", at(0), sp), at(0))
        self.assertEqual(r.state["items"]["PR_M0"]["snooze"], {"until": "2026-12-24T12:00:00Z", "untilChange": None})

    def test_ut054_until_change(self):
        """UT-054: until-change stores the fingerprint; same -> hidden; different -> visible, changed, diff summary."""
        r = poll(fresh(), [mine(0)], at(0))
        fingerprint = r.state["items"]["PR_M0"]["fingerprint"]
        r, _ = act(r.state, lambda st: apply_snooze(st, "PR_M0", "change", at(0)), at(0))
        self.assertEqual(r.state["items"]["PR_M0"]["snooze"]["untilChange"], fingerprint)
        self.assertEqual(r.silenced["snoozed"][0]["until"], None)
        r = poll(r.state, [mine(0)], at(600))
        self.assertIsNone(row(r, "PR_M0"))
        r = poll(r.state, [node("PR_M0", author=LOGIN, checks="FAILURE", decision="REVIEW_REQUIRED")], at(601))
        self.assertEqual((row(r, "PR_M0")["changed"], row(r, "PR_M0")["change"]),
                         (True, {"code": "checks", "from": "running", "to": "failing"}))
        self.assertIsNone(r.state["items"]["PR_M0"]["snooze"])

    def test_ut054_my_own_comment_does_not_end_until_change(self):
        """UT-054 + my own actions: my own comment never ends an until-change snooze; a later comment by
        someone else does, with the summary measured from my comment."""
        kw = dict(author=LOGIN, checks="PENDING", decision="REVIEW_REQUIRED")
        r = poll(fresh(), [node("PR_M0", **kw)], at(0))
        r, _ = act(r.state, lambda st: apply_snooze(st, "PR_M0", "change", at(0)), at(0))
        r = poll(r.state, [node("PR_M0", comment=(LOGIN, "2026-12-23T18:05:00Z"), **kw)], at(5),
                 settings=ALL_SOUNDS)
        self.assertIsNone(row(r, "PR_M0"))
        self.assertEqual((r.transitions, r.events["sound"]), ([], None))
        self.assertEqual(r.state["items"]["PR_M0"]["snooze"]["untilChange"], r.state["items"]["PR_M0"]["fingerprint"])
        r = poll(r.state, [node("PR_M0", comment=("bot", "2026-12-23T18:09:00Z", "Bot"), **kw)], at(10))
        self.assertEqual((row(r, "PR_M0")["changed"], row(r, "PR_M0")["change"]),
                         (True, {"code": "comment", "login": "bot"}))
        self.assertEqual([(t.kind, t.reason) for t in r.transitions], [("became_changed", "comment")])

    def test_ut055_snoozed_item_merged_returns_once(self):
        """UT-055: a snoozed item merged -> visible once with terminal MERGED; seen drops it."""
        r = poll(fresh(), [mine(0)], at(0))
        r, _ = act(r.state, lambda st: apply_snooze(st, "PR_M0", "4h", at(0)), at(0))
        merged = dict(mine(0), state="MERGED")
        r = poll(r.state, [], at(10), lookups={"PR_M0": merged})
        self.assertEqual((row(r, "PR_M0")["terminal"], row(r, "PR_M0")["change"]), ("MERGED", {"code": "merged"}))
        self.assertEqual(r.counts["snoozed"], 0)
        r, _ = act_seen(r.state, ["PR_M0"], at(11))
        self.assertNotIn("PR_M0", r.state["items"])

    def test_ut056_expiry_during_sleep_joins_catch_up(self):
        """UT-056: snooze until 22:00, next poll at 07:00 (catch-up) -> counted in the catch-up summary."""
        r = poll(fresh(), [needs(0), mine(0)], at(0))
        r, _ = act(r.state, lambda st: apply_snooze(st, "PR_N0", "4h", at(0)), at(0))
        r = poll(r.state, [needs(0), mine(0)], at(13 * 60), catch_up=True)
        self.assertEqual(r.events["popups"], [])
        self.assertEqual(r.events["summary"], {"kind": "catch_up", "counts": {"needs_me": 1}, "itemIds": ["PR_N0"]})
        self.assertEqual(r.events["sound"], "needs_me")
        self.assertEqual(row(r, "PR_N0")["change"], {"code": "snooze_ended"})

    def test_expiry_seen_by_act_first_still_announces(self):
        """An act after expiry shows the item but leaves the return for the next poll to announce."""
        r = poll(fresh(), [needs(0)], at(0))
        r, _ = act(r.state, lambda st: apply_snooze(st, "PR_N0", "1h", at(0)), at(0))
        r, _ = act(r.state, lambda st: apply_mute(st, "NOPE", True), at(61))
        self.assertEqual(row(r, "PR_N0")["change"], {"code": "snooze_ended"})
        r = poll(r.state, [needs(0)], at(62))
        self.assertEqual([t.kind for t in r.transitions], ["entered_needs_me"])
        r = poll(r.state, [needs(0)], at(63))
        self.assertEqual(r.transitions, [])

    def test_seen_ends_an_expired_snooze(self):
        """Marking a returned (expired, unsettled) item seen clears it for good."""
        r = poll(fresh(), [mine(0)], at(0))
        r, _ = act(r.state, lambda st: apply_snooze(st, "PR_M0", "1h", at(0)), at(0))
        r, _ = act_seen(r.state, ["PR_M0"], at(61))
        self.assertFalse(row(r, "PR_M0")["changed"])
        self.assertIsNone(r.state["items"]["PR_M0"]["snooze"])

    def test_ut057_mute_and_unmute(self):
        """UT-057: mute -> not in items, counts.muted, silenced.muted; unmute -> visible, not changed."""
        r = poll(fresh(), [needs(0), mine(0)], at(0))
        r, _ = act(r.state, lambda st: apply_mute(st, "PR_N0", True), at(1))
        self.assertIsNone(row(r, "PR_N0"))
        self.assertEqual((r.counts["muted"], r.counts["needs_me"]), (1, 0))
        self.assertEqual(r.silenced["muted"], [{"id": "PR_N0", "repo": "acme/api", "number": 1, "title": "Title"}])
        r = poll(r.state, [needs(0), mine(0)], at(5))
        self.assertEqual((r.transitions, r.counts["muted"]), ([], 1))
        r, _ = act(r.state, lambda st: apply_mute(st, "PR_N0", False), at(6))
        self.assertEqual((row(r, "PR_N0")["changed"], r.counts["muted"], r.silenced["muted"]), (False, 0, []))
        r = poll(r.state, [needs(0), mine(0)], at(10))
        self.assertEqual(r.transitions, [])  # unmuting is not news
        _, unknown = apply_mute(r.state, "NOPE", True)
        self.assertEqual(unknown, ["NOPE"])

    def test_ut058_muted_item_merged_dropped(self):
        """UT-058: a muted item merged -> entry deleted, not visible, no transition."""
        r = poll(fresh(), [mine(0)], at(0))
        r, _ = act(r.state, lambda st: apply_mute(st, "PR_M0", True), at(1))
        r = poll(r.state, [], at(10), lookups={"PR_M0": dict(mine(0), state="MERGED")})
        self.assertNotIn("PR_M0", r.state["items"])
        self.assertIsNone(row(r, "PR_M0"))
        self.assertEqual((r.transitions, r.counts["muted"], r.events["sound"]), ([], 0, None))


if __name__ == "__main__":
    unittest.main()


def act_unseen(state, ids, now, settings=S):
    updated, unknown = apply_unseen(state, ids)
    return reconcile(updated, LOGIN, settings, now, False, emit=False, commit_scope=False), unknown


LOUD = Settings(notify_changed=True, notify_waiting=True, sound_needs_me=True, sound_changed=True,
                sound_waiting=True)


class MarkUnseen(unittest.TestCase):
    """Spec: Business Rules › Changed › Mark as unseen (operator adjustment ADJUST1)."""

    def test_ut117_unseen_stays_changed_silently_until_seen(self):
        """UT-117: unseen on a seen waiting PR -> changed, change unseen, Changed section, counted; polls on the
        same data (every popup and sound on) keep it changed with no transition; seen clears it."""
        pr = node(author=LOGIN, checks="PENDING")
        r = poll(fresh(), [pr], at(0), settings=LOUD)
        self.assertFalse(row(r, "PR_1")["changed"])
        r, unknown = act_unseen(r.state, ["PR_1"], at(1), settings=LOUD)
        self.assertEqual(unknown, [])
        view = row(r, "PR_1")
        self.assertEqual((view["changed"], view["change"], view["section"]), (True, {"code": "unseen"}, "changed"))
        self.assertEqual((r.counts["changed"], r.counts["anyChanged"]), (1, 1))
        self.assertEqual(r.transitions, [])
        for minute in (5, 10):
            r = poll(r.state, [pr], at(minute), settings=LOUD)
            self.assertEqual((r.transitions, r.events["popups"], r.events["sound"]), ([], [], None))
            self.assertEqual(row(r, "PR_1")["change"], {"code": "unseen"})
        r, _ = act_seen(r.state, ["PR_1"], at(11), settings=LOUD)
        self.assertEqual((row(r, "PR_1")["changed"], row(r, "PR_1")["section"]), (False, "waiting"))
        self.assertIsNone(r.state["items"]["PR_1"]["pendingChange"])

    def test_ut118_unseen_needs_me_keeps_section_and_reasons(self):
        """UT-118: unseen on a needs-me item -> stays in Needs me with the changed dot; seenAt kept, so a seen
        new_comment is not revived; no popup or sound on the next poll."""
        kw = dict(author="alice", relations=("review_requested",), requests=[("User", LOGIN)])
        r = poll(fresh(), [node("PR_2", **kw)], at(0), settings=LOUD)
        seen_at = r.state["items"]["PR_2"]["seenAt"]
        r, _ = act_unseen(r.state, ["PR_2"], at(1), settings=LOUD)
        view = row(r, "PR_2")
        self.assertEqual((view["changed"], view["section"], view["reasons"]),
                         (True, "needs_me", [{"code": "review_requested"}]))
        self.assertEqual(r.state["items"]["PR_2"]["seenAt"], seen_at)
        r = poll(r.state, [node("PR_2", **kw)], at(5), settings=LOUD)
        self.assertEqual((r.transitions, r.events["sound"]), ([], None))
        self.assertTrue(row(r, "PR_2")["changed"])

    def test_ut119_own_action_clears_unseen_others_are_named(self):
        """UT-119: after unseen, my own comment is an implicit seen (clears the mark, silently); a change by
        someone else is named as usual and the item stays changed (no second became_changed edge)."""
        pr = node(author=LOGIN, checks="SUCCESS")
        r = poll(fresh(), [pr], at(0), settings=LOUD)
        unseen, _ = act_unseen(r.state, ["PR_1"], at(1), settings=LOUD)
        mine_r = poll(unseen.state, [node(author=LOGIN, checks="SUCCESS", comment=(LOGIN, iso(at(3))))], at(5),
                      settings=LOUD)
        self.assertEqual((row(mine_r, "PR_1")["changed"], mine_r.transitions, mine_r.events["sound"]),
                         (False, [], None))
        entry = mine_r.state["items"]["PR_1"]
        self.assertEqual((entry["pendingChange"], entry["seenFingerprint"]), (None, entry["fingerprint"]))
        other = poll(unseen.state, [node(author=LOGIN, checks="FAILURE")], at(5), settings=LOUD)
        self.assertEqual((row(other, "PR_1")["changed"], row(other, "PR_1")["change"]),
                         (True, {"code": "checks", "from": "passing", "to": "failing"}))
        self.assertNotIn("became_changed", [t.kind for t in other.transitions])
        r, _ = act_seen(other.state, ["PR_1"], at(6), settings=LOUD)
        self.assertFalse(row(r, "PR_1")["changed"])

    def test_ut120_unseen_edge_cases(self):
        """UT-120: unknown or tombstoned ids -> unknown; a merged item and a pending change keep their own
        change; a muted item marked unseen and unmuted returns without a transition."""
        open_pr = node(author=LOGIN, checks="PENDING")
        r = poll(fresh(), [open_pr, node("PR_3", author=LOGIN, checks="PENDING")], at(0), settings=LOUD)
        _, unknown = apply_unseen(r.state, ["NOPE"])
        self.assertEqual(unknown, ["NOPE"])
        r = poll(r.state, [node("PR_3", author=LOGIN, checks="PENDING")], at(5), settings=LOUD,
                 lookups={"PR_1": dict(open_pr, state="MERGED")})
        r, unknown = act_unseen(r.state, ["PR_1"], at(6), settings=LOUD)
        self.assertEqual((unknown, row(r, "PR_1")["change"]), ([], {"code": "merged"}))
        pending = copy.deepcopy(r.state)
        pending["items"]["PR_3"]["pendingChange"] = {"code": "reopened"}
        updated, _ = apply_unseen(pending, ["PR_3"])
        self.assertEqual(updated["items"]["PR_3"]["pendingChange"], {"code": "reopened"})
        muted, _ = act(r.state, lambda s: apply_mute(s, "PR_3", True), at(7), settings=LOUD)
        muted, _ = act_unseen(muted.state, ["PR_3"], at(7), settings=LOUD)
        shown, _ = act(muted.state, lambda s: apply_mute(s, "PR_3", False), at(8), settings=LOUD)
        r = poll(shown.state, [node("PR_3", author=LOGIN, checks="PENDING")], at(10), settings=LOUD,
                 lookups={"PR_1": dict(open_pr, state="MERGED")})
        self.assertEqual((row(r, "PR_3")["change"], r.transitions, r.events["sound"]),
                         ({"code": "unseen"}, [], None))
