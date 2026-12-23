"""Poller scheduling and rate-limit unit tests (pure, no I/O).

Spec: System Architecture › Poller; Business Rules › Polling and limits; ADR-001;
Safety Invariant 8; US-031, US-032, US-035.EC-1.
"""

import unittest
from datetime import timedelta

import helpers  # noqa: F401  (puts contents/code on sys.path)

from radar import schedule
from radar.clock import iso, parse_iso
from radar.schedule import next_poll_at, plan_tick, rate_mode
from radar.settings import Settings, parse_settings
from radar.state import empty_state

NOW = parse_iso("2026-12-23T18:00:00Z")
S = Settings()


def ago(seconds):
    return iso(NOW - timedelta(seconds=seconds))


def later(seconds):
    return NOW + timedelta(seconds=seconds)


def state(last_full=100, checked=60, **rate):
    """A state whose last full run succeeded `last_full` s ago and whose
    notifications were checked `checked` s ago."""
    out = empty_state("github.com", "octocat", "t")
    out["full"]["lastRunAt"] = out["full"]["lastSuccessAt"] = ago(last_full) if last_full is not None else None
    out["notifications"].update({"etag": 'W/"abc"', "lastCheckedAt": ago(checked) if checked is not None else None})
    out["rate"].update({"remaining": 4876, "limit": 5000, "resetAt": "2026-12-23T18:40:00Z", "lastCost": 21})
    out["rate"].update(rate)
    return out


def thread(seconds_ago):
    return {"id": "1", "updated_at": ago(seconds_ago)}


class HybridTiming(unittest.TestCase):
    def test_ut081_notifications_decide_early_full(self):
        """UT-081: last full 100 s ago, notifications due: 304 -> no full; 200 with newer thread -> full."""
        st = state(last_full=100, checked=60)
        plan = plan_tick(st, NOW, S)
        self.assertEqual((plan.check_notifications, plan.run_full, plan.mode), (True, False, "normal"))
        self.assertFalse(plan_tick(st, NOW, S, notif=(304, [])).run_full)
        early = plan_tick(st, NOW, S, notif=(200, [thread(30)]))
        self.assertEqual((early.run_full, early.early), (True, True))
        # a 200 whose threads predate the last full run is no activity
        self.assertFalse(plan_tick(st, NOW, S, notif=(200, [thread(150)])).run_full)

    def test_ut116_only_relevant_threads_trigger_early(self):
        """UT-116: early triggers come only from threads on tracked items or with an item-creating reason."""
        st = state(last_full=100)
        st["items"]["PR_1"] = {"node": {"repo": "Acme/API", "number": 41, "relations": ["review_requested"]}}

        def note(reason, url):
            return {"id": reason, "reason": reason, "updated_at": ago(30), "subject": {"url": url}}

        untracked = "https://api.github.com/repos/compozy/compozy/pulls/99"
        tracked = "https://api.github.com/repos/acme/api/pulls/41"
        mention = note("mention", untracked)
        self.assertEqual(schedule.relevant_threads([mention], st, S), [])
        self.assertFalse(plan_tick(st, NOW, S, notif=(200, schedule.relevant_threads([mention], st, S))).run_full)
        for reason in ("subscribed", "ci_activity", "state_change", "comment", "team_mention"):
            self.assertEqual(schedule.relevant_threads([note(reason, untracked)], st, S), [], reason)
        for reason in ("review_requested", "author", "assign"):
            kept = schedule.relevant_threads([note(reason, untracked)], st, S)
            self.assertEqual(len(kept), 1, reason)
            self.assertTrue(plan_tick(st, NOW, S, notif=(200, kept)).early)
        on_tracked = note("mention", tracked)
        self.assertEqual(schedule.relevant_threads([on_tracked, mention], st, S), [on_tracked])
        issue = note("subscribed", "https://api.github.com/repos/acme/api/issues/41")
        self.assertEqual(schedule.relevant_threads([issue], st, S), [issue])
        other = note("subscribed", "https://api.github.com/repos/acme/api/pulls/410")
        self.assertEqual(schedule.relevant_threads([other, {"reason": "mention"}, None], st, S), [])
        team = Settings(include_team_requests=True)
        # team review requests arrive as review_requested; team_mention never creates a tracked item
        self.assertEqual(schedule.relevant_threads([note("team_mention", untracked)], st, team), [])
        no_assigned = Settings(include_assigned=False)
        self.assertEqual(schedule.relevant_threads([note("assign", untracked)], st, no_assigned), [])

    def test_ut116_silenced_entries_never_trigger_early(self):
        """UT-116 (R1-006): only entries that can become visible count as tracked: threads on a
        team-requested out-of-scope PR, a muted PR or an excluded-repo PR are dropped; a thread on a
        draft hidden only by includeDrafts=false is kept; review_requested on an untracked PR is kept."""
        st = state(last_full=100)

        def pr(repo, number, relations, **extra):
            return {"node": {"repo": repo, "number": number, "relations": relations, "isDraft": False},
                    "inScope": False, **extra}

        st["items"].update({
            "PR_T": pr("acme/api", 7, ["team_requested"]),
            "PR_M": {**pr("acme/api", 8, ["review_requested"]), "muted": True, "inScope": True},
            "PR_X": pr("acme/legacy", 9, ["authored"]),
            "PR_D": {**pr("octocat/dotfiles", 11, ["authored"]), "node": {
                "repo": "octocat/dotfiles", "number": 11, "relations": ["authored"], "isDraft": True}},
            "PR_DX": {**pr("acme/legacy", 12, ["authored"]), "node": {
                "repo": "acme/legacy", "number": 12, "relations": ["authored"], "isDraft": True}},
        })
        settings = Settings(excluded_repos=("acme/legacy",))

        def note(reason, repo, number):
            return {"id": f"{repo}#{number}", "reason": reason, "updated_at": ago(30),
                    "subject": {"url": f"https://api.github.com/repos/{repo}/pulls/{number}"}}

        silenced = [note("subscribed", "acme/api", 7), note("subscribed", "acme/api", 8),
                    note("subscribed", "acme/legacy", 9), note("subscribed", "acme/legacy", 12)]
        self.assertEqual(schedule.relevant_threads(silenced, st, settings), [])
        self.assertFalse(plan_tick(st, NOW, settings, notif=(200, schedule.relevant_threads(silenced, st, settings))).run_full)
        request = note("review_requested", "acme/api", 77)
        draft = note("subscribed", "octocat/dotfiles", 11)
        self.assertEqual(schedule.relevant_threads(silenced + [request, draft], st, settings), [request, draft])
        self.assertTrue(plan_tick(st, NOW, settings, notif=(200, [draft])).early)
        # the same entries count once the settings bring them back into scope
        team = Settings(include_team_requests=True, excluded_repos=("acme/legacy",))
        self.assertEqual(schedule.relevant_threads(silenced, st, team), [silenced[0]])
        unexcluded = Settings()
        self.assertEqual(schedule.relevant_threads(silenced, st, unexcluded), [silenced[2], silenced[3]])

    def test_ut082_sixty_second_gap(self):
        """UT-082: activity 59 s after the last full -> no full; at 60 s -> full."""
        self.assertFalse(plan_tick(state(last_full=59), NOW, S, notif=(200, [thread(10)])).run_full)
        self.assertTrue(plan_tick(state(last_full=60), NOW, S, notif=(200, [thread(10)])).run_full)
        # activity seen inside the gap is remembered and triggers the full query once the gap has passed
        st = state(last_full=59)
        schedule.record_notifications(st, NOW, 200, 'W/"def"', [thread(10)], 60)
        self.assertEqual(next_poll_at(st, NOW, S), iso(later(1)))
        self.assertTrue(plan_tick(st, later(1), S).run_full)

    def test_ut083_notifications_unavailable_degrades(self):
        """UT-083: notifications unavailable -> no fast checks; the full query runs only on fullInterval."""
        st = state(last_full=100, checked=60)
        schedule.record_notifications_unavailable(st, NOW)
        plan = plan_tick(st, later(60), S)
        self.assertEqual((plan.check_notifications, plan.run_full), (False, False))
        self.assertEqual(next_poll_at(st, later(60), S), ago(100 - 180))  # last full + 180 s
        due = plan_tick(st, later(80), S)  # 180 s after the last full
        self.assertEqual((due.run_full, due.check_notifications), (True, True))  # re-probe alongside the full query

    def test_notifications_interval_cadence(self):
        """The check runs every notificationsInterval; nextPollAt is the earlier of check and full."""
        st = state(last_full=100, checked=30)
        self.assertFalse(plan_tick(st, NOW, S).check_notifications)
        self.assertEqual(next_poll_at(st, NOW, S), iso(later(30)))
        self.assertEqual(next_poll_at(state(last_full=170, checked=0), NOW, S), iso(later(10)))


class RateModes(unittest.TestCase):
    def test_ut084_low_budget(self):
        """UT-084: remaining 499 -> low_budget, interval max(180, 600) until resetAt; 500 -> normal."""
        st = state(last_full=300, remaining=499)
        plan = plan_tick(st, NOW, S)
        self.assertEqual((rate_mode(st, NOW), plan.full_interval, plan.run_full), ("low_budget", 600, False))
        self.assertFalse(plan.check_notifications)  # no fast checks or early triggers while slowed down
        self.assertFalse(plan_tick(st, NOW, S, notif=(200, [thread(5)])).run_full)
        self.assertTrue(plan_tick(state(last_full=600, remaining=499), NOW, S).run_full)
        self.assertEqual(next_poll_at(state(last_full=0, remaining=499), NOW, S), iso(later(600)))
        normal = state(last_full=300, remaining=500)
        self.assertEqual((rate_mode(normal, NOW), plan_tick(normal, NOW, S).full_interval), ("normal", 180))
        past_reset = state(last_full=300, remaining=499, resetAt=ago(1))
        self.assertEqual((rate_mode(past_reset, NOW), plan_tick(past_reset, NOW, S).run_full), ("normal", True))

    def test_ut085_exhausted_blocks_graphql_even_forced(self):
        """UT-085: remaining 0 and now < resetAt -> no GraphQL, even forced; rate_limited until resetAt."""
        st = state(last_full=3000, remaining=0)
        plan = plan_tick(st, NOW, S, force=True)
        self.assertEqual((plan.mode, plan.blocked, plan.run_full, plan.check_notifications, plan.manual),
                         ("exhausted", "rate_limited", False, False, False))
        self.assertEqual(iso(plan.retry_at), "2026-12-23T18:40:00Z")
        self.assertEqual(next_poll_at(st, NOW, S), "2026-12-23T18:40:00Z")
        at_reset = plan_tick(st, parse_iso("2026-12-23T18:40:00Z"), S)
        self.assertEqual((at_reset.blocked, at_reset.run_full), (None, True))

    def test_rate_limited_error_recording(self):
        """A rate_limited error stores remaining 0 and GitHub's reset; without one, a short retry window."""
        st = state()
        schedule.record_rate_limited(st, NOW, "2026-12-23T18:30:00Z")
        self.assertEqual((st["rate"]["remaining"], st["rate"]["resetAt"]), (0, "2026-12-23T18:30:00Z"))
        unknown = state(resetAt=ago(10))
        schedule.record_rate_limited(unknown, NOW, None)
        self.assertEqual(unknown["rate"]["resetAt"], iso(later(schedule.UNKNOWN_RESET_S)))

    def test_ut086_secondary_backoff(self):
        """UT-086: Retry-After 120 -> backoffUntil now+120, override 360; again 720; capped 1800; success restores."""
        st = state(last_full=0)
        schedule.record_secondary(st, NOW, 120, S)
        self.assertEqual((st["full"]["backoffUntil"], st["full"]["intervalOverride"]), (iso(later(120)), 360))
        self.assertEqual(rate_mode(st, NOW), "secondary_backoff")
        blocked = plan_tick(st, later(60), S, force=True)
        self.assertEqual((blocked.blocked, blocked.retry_at, blocked.manual), ("secondary_rate_limit", later(120), False))
        self.assertEqual(next_poll_at(st, NOW, S), iso(later(120)))
        schedule.record_secondary(st, NOW, 120, S)
        self.assertEqual(st["full"]["intervalOverride"], 720)
        for _ in range(3):
            schedule.record_secondary(st, NOW, 120, S)
        self.assertEqual(st["full"]["intervalOverride"], 1800)
        # Retry-After passed: the query is retried, without fast checks
        retry = plan_tick(st, later(120), S)
        self.assertEqual((retry.blocked, retry.run_full, retry.check_notifications), (None, True, False))
        schedule.record_full_success(st, later(120))
        self.assertEqual((st["full"]["backoffUntil"], st["full"]["intervalOverride"]), (None, 1800))
        self.assertFalse(plan_tick(st, later(120 + 900), S).run_full)  # doubled interval in force
        self.assertTrue(plan_tick(st, later(120 + 1800), S).run_full)
        schedule.record_full_success(st, later(120 + 1800))  # one success at the doubled interval restores it
        self.assertEqual((st["full"]["intervalOverride"], rate_mode(st, later(1921))), (None, "normal"))

    def test_secondary_without_retry_after(self):
        """A secondary limit without Retry-After waits the default 60 s."""
        st = state()
        schedule.record_secondary(st, NOW, None, S)
        self.assertEqual(st["full"]["backoffUntil"], iso(later(schedule.DEFAULT_RETRY_AFTER_S)))


class SettingsAndManual(unittest.TestCase):
    def test_ut087_clamping_and_poll_interval(self):
        """UT-087: fullInterval 30 / notificationsInterval 5 -> 120 / 60; notifications interval honors X-Poll-Interval."""
        clamped = parse_settings({"fullInterval": 30, "notificationsInterval": 5})
        self.assertEqual((clamped.full_interval, clamped.notifications_interval), (120, 60))
        high = parse_settings({"fullInterval": 99999, "notificationsInterval": 99999})
        self.assertEqual((high.full_interval, high.notifications_interval), (3600, 600))
        st = state(checked=60)
        st["notifications"]["pollInterval"] = 120
        self.assertEqual(schedule.notifications_interval(st, S), 120)
        self.assertFalse(plan_tick(st, NOW, S).check_notifications)
        self.assertEqual(schedule.notifications_interval(st, parse_settings({"notificationsInterval": 300})), 300)

    def test_manual_refresh_minimum(self):
        """--force skips the interval wait, but at most once per 10 s (full.lastManualAt)."""
        st = state(last_full=30, checked=30)
        self.assertFalse(plan_tick(st, NOW, S).run_full)
        forced = plan_tick(st, NOW, S, force=True)
        self.assertEqual((forced.run_full, forced.manual), (True, True))
        st["full"]["lastManualAt"] = ago(9)
        self.assertEqual((plan_tick(st, NOW, S, force=True).run_full), False)
        st["full"]["lastManualAt"] = ago(10)
        self.assertTrue(plan_tick(st, NOW, S, force=True).run_full)

    def test_failed_full_retried_after_gap(self):
        """An offline/api failure is retried on the next tick after the 60 s gap, not after fullInterval."""
        st = state(last_full=600)
        schedule.record_full_attempt(st, NOW)
        self.assertFalse(plan_tick(st, later(30), S).run_full)
        self.assertTrue(plan_tick(st, later(60), S).run_full)
        self.assertEqual(next_poll_at(st, NOW, S), iso(later(60)))

    def test_first_tick(self):
        """No state yet: notifications check and full query both run."""
        plan = plan_tick(state(last_full=None, checked=None), NOW, S)
        self.assertEqual((plan.check_notifications, plan.run_full), (True, True))


class CatchUp(unittest.TestCase):
    """Catch-up gap (Spec: Notifications and sound › Catch-up; UT-050, UT-102)."""

    def ticked(self, expected_in, **kw):
        """A state whose last good tick planned the next one `expected_in` s from NOW (negative: in the past)."""
        out = state(**kw)
        out["lastTickAt"] = ago(60)
        out["expectedTickAt"] = iso(later(expected_in))
        return out

    def test_threshold(self):
        self.assertEqual(schedule.catch_up_threshold(state(), NOW, S), 600)            # max(3 x 180, 600)
        self.assertEqual(schedule.catch_up_threshold(state(), NOW, Settings(full_interval=300)), 900)
        self.assertEqual(schedule.catch_up_threshold(state(remaining=420), NOW, S), 1800)  # low budget: 600 s

    def test_ut050_gap_after_suspend(self):
        """UT-050 (gap half): last tick and success 45 min ago, full 180 s -> catch-up."""
        prev = state(last_full=45 * 60)
        prev["lastTickAt"] = ago(45 * 60)
        self.assertTrue(schedule.catch_up_due(prev, NOW, S))
        prev["expectedTickAt"] = ago(44 * 60)
        self.assertTrue(schedule.catch_up_due(prev, NOW, S))
        self.assertFalse(schedule.catch_up_due(self.ticked(-9 * 60), NOW, S))   # 9 min < 10 min
        self.assertTrue(schedule.catch_up_due(self.ticked(-11 * 60), NOW, S))

    def test_ut102_self_imposed_waits_never_catch_up(self):
        """UT-102: low budget, ticks every 60 s, last full 9 min ago -> no catch-up; the same holds
        after an exhausted window or a secondary-limit wait that QML slept through."""
        low = self.ticked(-60, last_full=9 * 60, remaining=420)
        self.assertFalse(schedule.catch_up_due(low, NOW, S))
        # exhausted at 17:20 with resetAt 18:00: the blocked tick planned the next one at resetAt
        exhausted = state(last_full=40 * 60, remaining=0, resetAt=iso(NOW))
        exhausted["lastTickAt"] = ago(40 * 60)
        exhausted["expectedTickAt"] = iso(NOW)
        self.assertFalse(schedule.catch_up_due(exhausted, later(30), S))
        # secondary limit at 17:30 with Retry-After 30 min
        backoff = state(last_full=30 * 60)
        backoff["full"]["backoffUntil"] = iso(later(-30))
        backoff["full"]["intervalOverride"] = 360
        backoff["lastTickAt"] = ago(30 * 60)
        backoff["expectedTickAt"] = iso(later(-30))
        self.assertFalse(schedule.catch_up_due(backoff, NOW, S))

    def test_offline_gap_measures_from_last_good_tick(self):
        """Offline ticks keep running (lastTickAt fresh) but never advance expectedTickAt."""
        offline = self.ticked(-15 * 60, last_full=16 * 60)
        self.assertEqual(offline["lastTickAt"], ago(60))
        self.assertTrue(schedule.catch_up_due(offline, NOW, S))

    def test_no_catch_up_on_first_run_or_without_reference(self):
        self.assertFalse(schedule.catch_up_due(state(last_full=None), NOW, S))
        self.assertFalse(schedule.catch_up_due(state(), NOW, S))  # no tick recorded yet

    def test_record_tick_end_uses_next_poll_at(self):
        prev = state()
        schedule.record_tick_end(prev, NOW, S)
        self.assertEqual(prev["expectedTickAt"], next_poll_at(prev, NOW, S))
        blocked = state(remaining=0, resetAt="2026-12-23T18:40:00Z")
        schedule.record_tick_end(blocked, NOW, S)
        self.assertEqual(blocked["expectedTickAt"], "2026-12-23T18:40:00Z")


if __name__ == "__main__":
    unittest.main()
