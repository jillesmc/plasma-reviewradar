"""Integration tests: `radar.py` as a subprocess against tests/fake_gh.py.

Spec: _dx.md CLI and snapshot; System Architecture › Poller (two-phase); US-007–US-009, US-014, US-030, US-034.
"""

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from helpers import RADAR, Env

LATER = "2026-12-23T18:10:00Z"   # past fullInterval (180 s): the full query is due again
LATER2 = "2026-12-23T18:20:00Z"
LATER3 = "2026-12-23T18:30:00Z"
ITEM_KEYS = {"id", "kind", "repo", "number", "title", "url", "author", "isDraft", "state", "relations", "teams",
             "status", "section", "reasons", "changed", "change", "terminal", "createdAt", "updatedAt"}
TOP_KEYS = {"schema", "seq", "ok", "host", "account", "instance", "fetchedAt", "source", "notifications",
            "nextPollAt", "rate", "dnd", "counts", "truncated", "items", "silenced", "events", "warnings", "error"}


def by_id(snap):
    return {item["id"]: item for item in snap["items"]}


class CliTestCase(unittest.TestCase):
    def make_env(self, scenario="scenario_mixed", **extra):
        env = Env(scenario, **extra)
        self.addCleanup(env.cleanup)
        return env


class PollTests(CliTestCase):
    def test_it001_first_poll_baseline(self):
        """IT-001: first poll -> exit 0, baseline, needs_me 2, items[0] review_requested; snapshot schema."""
        env = self.make_env()
        snap = env.run("poll", "--instance", "42", "--settings", "{}")
        self.assertEqual(set(snap), TOP_KEYS)
        self.assertEqual(snap["events"], {"baseline": True, "summary": None, "sound": None, "popups": []})
        self.assertEqual(snap["counts"], {"needs_me": 2, "changed": 0, "anyChanged": 0, "waiting": 6, "snoozed": 0,
                                          "muted": 0, "out_of_scope": 3})
        self.assertEqual(snap["items"][0]["reasons"], [{"code": "review_requested"}])
        self.assertEqual((snap["ok"], snap["source"], snap["account"], snap["instance"]), (True, "graphql", "octocat", "42"))
        for item in snap["items"]:
            self.assertEqual(set(item), ITEM_KEYS)
        self.assertEqual(by_id(snap)["PR_kwDOAbc123"]["createdAt"], "2026-12-02T09:00:00Z")
        # createdAt is a scalar on the fetched objects: the query document asks for it, the fake's
        # rateLimit.cost (the recorded 14 points) is unchanged; plus 1 point per Hydrate batch of 10 ids.
        self.assertEqual(snap["rate"]["lastCost"], 14 + 2)

    def test_it004_merged_and_deleted(self):
        """IT-004: absent PR with lookup MERGED -> terminal in items; act seen removes it; lookup null -> gone silently."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_lifecycle", RADAR_NOW=LATER)
        items = by_id(snap)
        self.assertEqual((items["PR_kwDOAbc205"]["terminal"], items["PR_kwDOAbc205"]["section"]), ("MERGED", "changed"))
        self.assertEqual(items["PR_kwDOAbc205"]["change"], {"code": "merged"})
        self.assertNotIn("I_kwDOAbc302", items)
        self.assertNotIn("I_kwDOAbc302", env.state_file("github.com-octocat-42.json")["items"])
        self.assertEqual(snap["events"]["popups"], [])
        after = env.run("act", "--instance", "42", "seen", "PR_kwDOAbc205", RADAR_NOW=LATER)
        self.assertNotIn("PR_kwDOAbc205", by_id(after))

    def test_it012_account_switch(self):
        """IT-012: active login switches -> baseline for alice; both state files exist."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_LOGIN="alice", RADAR_NOW=LATER)
        self.assertTrue(snap["events"]["baseline"])
        self.assertEqual(snap["account"], "alice")
        self.assertTrue((env.state_dir / "github.com-octocat-42.json").exists())
        self.assertTrue((env.state_dir / "github.com-alice-42.json").exists())

    def test_it014_host(self):
        """IT-014: --host ghe.acme.io -> every gh call carries --hostname ghe.acme.io; file named by host."""
        env = self.make_env()
        env.run("poll", "--host", "ghe.acme.io", "--instance", "42")
        calls = env.calls()
        self.assertGreaterEqual(len(calls), 2)
        for argv in calls:
            self.assertIn("--hostname", argv)
            self.assertEqual(argv[argv.index("--hostname") + 1], "ghe.acme.io")
        self.assertTrue((env.state_dir / "ghe.acme.io-octocat-42.json").exists())

    def test_it016_truncated(self):
        """IT-016: 260 authored PRs -> paged to 200 (4 GraphQL pages for that alias, then 20 Hydrate batches)
        and a `truncated` entry."""
        env = self.make_env("scenario_260_authored")
        snap = env.run("poll", "--instance", "42")
        self.assertEqual(snap["truncated"], [{"relation": "authored", "shown": 200, "total": 260}])
        self.assertEqual(snap["counts"]["waiting"], 200)
        graphql = [argv for argv in env.calls() if "graphql" in argv]
        self.assertEqual(len([argv for argv in graphql if "operationName=Hydrate" not in argv]), 4)
        self.assertEqual(len([argv for argv in graphql if "operationName=Page" in argv]), 3)
        self.assertEqual(len([argv for argv in graphql if "operationName=Hydrate" in argv]), 20)

    def test_full_interval_gate(self):
        """A tick before fullInterval elapsed serves the cache with no graphql call (304 check only)."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        env.log.unlink()
        snap = env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:01:00Z")
        self.assertEqual((snap["source"], snap["notifications"]), ("cache", "304"))
        self.assertFalse(any("graphql" in argv for argv in env.calls()))
        self.assertEqual(snap["events"]["popups"], [])
        self.assertEqual(snap["nextPollAt"], "2026-12-23T18:02:00Z")  # next notifications check
        forced = env.run("poll", "--instance", "42", "--force", RADAR_NOW="2026-12-23T18:01:30Z")
        self.assertEqual(forced["source"], "graphql")
        clamped = env.run("poll", "--instance", "42", "--settings", '{"fullInterval": 30}',
                          RADAR_NOW="2026-12-23T18:02:00Z")
        self.assertEqual(clamped["source"], "cache")  # 30 s clamps to 120 s

    def test_settings_usage_error(self):
        """Invalid --settings JSON -> exit 2 with an argparse message."""
        env = self.make_env()
        env.run("poll", "--settings", "{nope", expect_code=2)

    def test_crash_exit_1(self):
        """Fake `crash` (structurally broken GitHub data) -> uncaught crash, exit 1, traceback on stderr."""
        env = self.make_env("crash")
        env.run("poll", "--instance", "42", expect_code=1)

    def test_error_snapshot_keeps_cache(self):
        """Error snapshot (exit 0): offline after a good poll keeps cached items and counts."""
        env = self.make_env()
        good = env.run("poll", "--instance", "42")
        bad = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="offline", RADAR_NOW=LATER)
        self.assertEqual((bad["ok"], bad["error"]["code"]), (False, "offline"))
        self.assertEqual(bad["items"], good["items"])
        self.assertEqual(bad["counts"], good["counts"])
        self.assertEqual(bad["error"]["cachedAt"], good["fetchedAt"])
        missing = env.run("poll", "--instance", "42", RADAR_GH="/nonexistent", RADAR_NOW=LATER2)
        self.assertEqual(missing["error"]["code"], "gh_missing")
        self.assertEqual(missing["items"], good["items"])
        self.assertGreater(missing["seq"], bad["seq"])


class PollerTests(CliTestCase):
    """Hybrid poller and rate limits (Spec: Polling and limits; ADR-001; Safety Invariants 3 and 8)."""

    def api_calls(self, env):
        return [argv for argv in env.calls() if argv[:1] == ["api"]]

    def test_it003_cached_tick_on_304(self):
        """IT-003: third poll 60 s later, notifications 304 and full not due -> cache, 304, no popups, no graphql."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        second = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest",
                         RADAR_NOW="2026-12-23T18:03:00Z")
        self.assertEqual((second["source"], second["notifications"]), ("graphql", "304"))
        self.assertEqual(second["events"]["popups"][0]["reason"], {"code": "review_requested"})
        env.log.unlink()
        third = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest",
                        RADAR_NOW="2026-12-23T18:04:00Z")
        self.assertEqual((third["source"], third["notifications"], third["ok"]), ("cache", "304", True))
        self.assertEqual(third["events"]["popups"], [])
        self.assertEqual(third["items"], second["items"])
        self.assertEqual(third["nextPollAt"], "2026-12-23T18:05:00Z")
        calls = self.api_calls(env)
        self.assertEqual(len(calls), 1)
        self.assertIn("notifications", calls[0])
        self.assertIn('If-None-Match: W/"abc"', calls[0])
        self.assertFalse(any("graphql" in argv for argv in env.calls()))

    def test_early_full_on_notifications_activity(self):
        """Notifications 200 with a thread updated after the last full -> early full; inside the 60 s gap it waits."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_activity",
                       RADAR_NOW="2026-12-23T18:01:00Z")
        self.assertEqual((snap["source"], snap["notifications"]), ("graphql", "200"))
        self.assertEqual(snap["events"]["popups"][0]["itemId"], "PR_kwDOAbc204")
        quiet = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_activity",
                        RADAR_NOW="2026-12-23T18:02:00Z")
        self.assertEqual((quiet["source"], quiet["notifications"]), ("cache", "304"))

        gap = self.make_env()
        gap.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:00:20Z")
        inside = gap.run("poll", "--instance", "42", "--force", RADAR_FAKE_SCENARIO="scenario_activity",
                         RADAR_NOW="2026-12-23T18:00:40Z")  # manual refresh: full now, notifications not due
        self.assertEqual((inside["source"], inside["notifications"]), ("graphql", "skip"))
        waiting = gap.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_activity",
                          RADAR_NOW="2026-12-23T18:01:20Z")  # activity 18:00:30 < last full 18:00:40
        self.assertEqual((waiting["source"], waiting["notifications"]), ("cache", "200"))

    def test_it026_untracked_mention_never_triggers_early(self):
        """IT-026 (E2E-013): a 200 whose only thread is a mention on an untracked repo -> no early full
        query and no pending activity; a subscribed thread on a tracked item, or a review request on an
        untracked one -> early full query."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        quiet = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_mention_untracked",
                        RADAR_NOW="2026-12-23T18:01:00Z")
        self.assertEqual((quiet["source"], quiet["notifications"]), ("cache", "200"))
        self.assertEqual(quiet["nextPollAt"], "2026-12-23T18:02:00Z")  # the next check, not a gap-capped full
        self.assertIsNone(env.state_file("github.com-octocat-42.json")["notifications"].get("activityAt"))
        self.assertEqual(sum("operationName=Search" in argv for argv in env.calls()), 1)
        for scenario in ("scenario_activity_tracked", "scenario_request_untracked", "scenario_activity_draft"):
            other = self.make_env()
            other.run("poll", "--instance", "42")
            snap = other.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO=scenario, RADAR_NOW="2026-12-23T18:01:00Z")
            self.assertEqual((snap["source"], snap["notifications"]), ("graphql", "200"), scenario)

    def test_it026_silenced_entries_never_trigger_early(self):
        """IT-026 (R1-006): subscribed threads on a team-requested out-of-scope PR (acme/api#60), a muted
        PR (octocat/dotfiles#9) and an excluded-repo PR (acme/cli#7) -> no early full query."""
        env = self.make_env()
        settings = json.dumps({"excludedRepos": ["acme/cli"]})
        env.run("poll", "--instance", "42", "--settings", settings)
        env.run("act", "--instance", "42", "--settings", settings, "mute", "PR_kwDOAbc777",
                RADAR_NOW="2026-12-23T18:00:10Z")
        quiet = env.run("poll", "--instance", "42", "--settings", settings,
                        RADAR_FAKE_SCENARIO="scenario_activity_silenced", RADAR_NOW="2026-12-23T18:01:00Z")
        self.assertEqual((quiet["source"], quiet["notifications"]), ("cache", "200"))
        self.assertIsNone(env.state_file("github.com-octocat-42.json")["notifications"].get("activityAt"))
        self.assertEqual(sum("operationName=Search" in argv for argv in env.calls()), 1)

    def test_manual_refresh_minimum(self):
        """--force at most once per 10 s (full.lastManualAt); a refused force is a normal tick."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        first = env.run("poll", "--instance", "42", "--force", RADAR_NOW="2026-12-23T18:00:30Z")
        self.assertEqual(first["source"], "graphql")
        self.assertEqual(env.state_file("github.com-octocat-42.json")["full"]["lastManualAt"], "2026-12-23T18:00:30Z")
        again = env.run("poll", "--instance", "42", "--force", RADAR_NOW="2026-12-23T18:00:35Z")
        self.assertEqual((again["source"], again["ok"]), ("cache", True))
        third = env.run("poll", "--instance", "42", "--force", RADAR_NOW="2026-12-23T18:00:40Z")
        self.assertEqual(third["source"], "graphql")

    def test_it009_errors_keep_cache(self):
        """IT-009: offline after a good poll -> ok=false, offline, cached items and counts; unauth -> host in detail."""
        env = self.make_env()
        good = env.run("poll", "--instance", "42")
        bad = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="offline", RADAR_NOW=LATER)
        self.assertEqual((bad["ok"], bad["source"], bad["error"]["code"]), (False, "cache", "offline"))
        self.assertEqual((bad["items"], bad["counts"]), (good["items"], good["counts"]))
        self.assertEqual(bad["error"]["cachedAt"], good["fetchedAt"])
        self.assertEqual(bad["error"]["retryAt"], "2026-12-23T18:11:00Z")
        self.assertIn("api.github.com", bad["error"]["detail"])
        self.assertEqual(bad["events"]["popups"], [])
        unauth = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="unauth", RADAR_NOW=LATER2)
        self.assertEqual((unauth["ok"], unauth["error"]["code"]), (False, "gh_unauthenticated"))
        self.assertIn("github.com", unauth["error"]["detail"])
        self.assertEqual(unauth["items"], good["items"])
        recovered = env.run("poll", "--instance", "42", RADAR_NOW=LATER3)
        self.assertEqual((recovered["ok"], recovered["error"], recovered["events"]["popups"]), (True, None, []))

    def test_it015_notifications_unavailable(self):
        """IT-015: notifications 404 -> warning + "unavailable"; full query still runs on its schedule only."""
        env = self.make_env("scenario_notif_404")
        snap = env.run("poll", "--instance", "42")
        self.assertEqual((snap["source"], snap["notifications"], snap["ok"]), ("graphql", "unavailable", True))
        self.assertEqual(snap["warnings"], ["notifications_unavailable"])
        self.assertEqual(snap["nextPollAt"], "2026-12-23T18:03:00Z")  # full interval only
        env.log.unlink()
        cached = env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:01:00Z")
        self.assertEqual((cached["source"], cached["notifications"]), ("cache", "unavailable"))
        self.assertEqual(cached["warnings"], ["notifications_unavailable"])
        self.assertEqual(self.api_calls(env), [])
        due = env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:03:00Z")
        self.assertEqual((due["source"], due["notifications"]), ("graphql", "unavailable"))
        self.assertEqual(len([a for a in self.api_calls(env) if "notifications" in a]), 1)  # re-probed with the full
        fixed = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_mixed",
                        RADAR_NOW="2026-12-23T18:06:00Z")
        self.assertEqual((fixed["notifications"], fixed["warnings"]), ("200", []))

    def test_it017_low_budget_and_secondary(self):
        """IT-017: remaining 420 -> low_budget, nextPollAt >= full + 600 s; secondary (Retry-After 90) -> backoff."""
        env = self.make_env("scenario_low_budget")
        snap = env.run("poll", "--instance", "42")
        self.assertEqual((snap["rate"]["mode"], snap["rate"]["remaining"]), ("low_budget", 420))
        self.assertEqual(snap["nextPollAt"], "2026-12-23T18:10:00Z")
        env.log.unlink()
        slow = env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:05:00Z")
        self.assertEqual((slow["source"], slow["notifications"]), ("cache", "skip"))
        self.assertEqual(self.api_calls(env), [])

        env = self.make_env()
        env.run("poll", "--instance", "42")
        hit = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="secondary", RADAR_NOW=LATER)
        self.assertEqual((hit["ok"], hit["error"]["code"], hit["rate"]["mode"]),
                         (False, "secondary_rate_limit", "secondary_backoff"))
        self.assertEqual(hit["error"]["retryAt"], "2026-12-23T18:11:30Z")
        self.assertEqual(hit["nextPollAt"], "2026-12-23T18:11:30Z")
        self.assertEqual(env.state_file("github.com-octocat-42.json")["full"]["intervalOverride"], 360)
        env.log.unlink()
        waiting = env.run("poll", "--instance", "42", "--force", RADAR_NOW="2026-12-23T18:11:00Z")
        self.assertEqual((waiting["error"]["code"], waiting["error"]["retryAt"]),
                         ("secondary_rate_limit", "2026-12-23T18:11:30Z"))
        self.assertEqual(self.api_calls(env), [])  # nothing sent inside the wait, manual included
        retry = env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:11:30Z")
        self.assertEqual((retry["ok"], retry["source"], retry["rate"]["mode"]), (True, "graphql", "secondary_backoff"))
        self.assertEqual(retry["nextPollAt"], "2026-12-23T18:17:30Z")  # doubled interval (360 s)
        restored = env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:17:30Z")
        self.assertEqual((restored["source"], restored["rate"]["mode"]), ("graphql", "normal"))

    def test_ut085_exhausted_blocks_forced_refresh(self):
        """UT-085 (process level): RATE_LIMITED -> rate_limited until resetAt; --force sends no GitHub request."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        hit = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="rate_exhausted", RADAR_NOW=LATER)
        self.assertEqual((hit["ok"], hit["error"]["code"], hit["error"]["retryAt"], hit["rate"]["mode"]),
                         (False, "rate_limited", "2026-12-23T18:40:00Z", "exhausted"))
        env.log.unlink()
        forced = env.run("poll", "--instance", "42", "--force", RADAR_NOW=LATER2)
        self.assertEqual((forced["error"]["code"], forced["error"]["retryAt"], forced["nextPollAt"]),
                         ("rate_limited", "2026-12-23T18:40:00Z", "2026-12-23T18:40:00Z"))
        self.assertEqual(forced["items"], hit["items"])
        self.assertEqual(self.api_calls(env), [])
        self.assertIsNone(env.state_file("github.com-octocat-42.json")["full"]["lastManualAt"])
        resumed = env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:40:00Z")
        self.assertEqual((resumed["ok"], resumed["source"], resumed["rate"]["mode"]), (True, "graphql", "normal"))

    def test_it023_shared_deadline(self):
        """IT-023: fixture slow (40 s) -> poll returns within the 25 s deadline with offline and the cached items."""
        env = self.make_env()
        good = env.run("poll", "--instance", "42")
        started = time.monotonic()
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="slow", RADAR_FAKE_DELAY="40", RADAR_NOW=LATER)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 27)
        self.assertEqual((snap["ok"], snap["error"]["code"]), (False, "offline"))
        self.assertEqual(snap["items"], good["items"])


class NotificationTests(CliTestCase):
    """Popups, sound, DND and catch-up end to end (Spec: Notifications and sound; US-017–US-021, US-033.EC-2)."""

    STATE = "github.com-octocat-42.json"

    def test_it002_rerequest_popup_and_sound(self):
        """IT-002: baseline, then scenario_rerequest -> popups[0].reason review_requested, sound needs_me."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest", RADAR_NOW=LATER)
        self.assertEqual(snap["events"]["popups"][0]["reason"]["code"], "review_requested")
        self.assertEqual((snap["events"]["sound"], snap["events"]["summary"]), ("needs_me", None))
        self.assertEqual(snap["warnings"], [])
        self.assertEqual(env.state_file(self.STATE)["items"][snap["events"]["popups"][0]["itemId"]]["notified"],
                         ["changed", "entered_needs_me:review_requested"])  # + the changed marker (R1-001)
        again = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest", RADAR_NOW=LATER2)
        self.assertEqual((again["source"], again["events"]["popups"], again["events"]["sound"]), ("graphql", [], None))

    def test_it005_corrupt_state_then_catch_up(self):
        """IT-005: garbage state -> exit 0, baseline, *.corrupt-* kept; 45 min later with changes -> catch_up."""
        env = self.make_env()
        env.state_dir.mkdir(parents=True)
        (env.state_dir / self.STATE).write_text("{garbage")
        first = env.run("poll", "--instance", "42")
        self.assertTrue(first["events"]["baseline"])
        self.assertEqual(len(list(env.state_dir.glob(self.STATE + ".corrupt-*"))), 1)
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest",
                       RADAR_NOW="2026-12-23T18:45:00Z")
        self.assertEqual(snap["events"]["summary"], {"kind": "catch_up", "counts": {"needs_me": 1},
                                                     "itemIds": ["PR_kwDOAbc204"]})
        self.assertEqual((snap["events"]["popups"], snap["events"]["sound"]), ([], "needs_me"))
        self.assertFalse(env.state_file(self.STATE)["catchUpPending"])

    def test_it011_dnd(self):
        """IT-011: RADAR_DND=1 -> popups kept, sound null, dnd true; DND unreadable (no qdbus6 or qdbus) -> dnd false."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest", RADAR_NOW=LATER,
                       RADAR_DND="1")
        self.assertEqual((len(snap["events"]["popups"]), snap["events"]["sound"], snap["dnd"]), (1, None, True))

        with tempfile.TemporaryDirectory() as bindir:
            (Path(bindir) / "python3").symlink_to(sys.executable)  # fake gh's `env python3`; no qdbus6 or qdbus here
            run_env = env.env(PATH=bindir, RADAR_NOW=LATER2)
            run_env.pop("RADAR_DND")
            proc = subprocess.run([sys.executable, str(RADAR), "poll", "--instance", "42"], env=run_env,
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        snap = json.loads(proc.stdout)
        self.assertEqual((snap["ok"], snap["dnd"]), (True, False))

    def test_ut102_exhausted_window_is_not_a_gap(self):
        """UT-102 (process level): QML sleeps through an exhausted window (nextPollAt = resetAt), so the tick
        40 min later is on schedule -> individual popups, no catch-up; a suspend past resetAt -> catch-up."""
        for resume, kind in (("2026-12-23T18:40:30Z", None), ("2026-12-23T19:30:00Z", "catch_up")):
            with self.subTest(resume=resume):
                env = self.make_env()
                env.run("poll", "--instance", "42")
                hit = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="rate_exhausted", RADAR_NOW=LATER)
                self.assertEqual((hit["error"]["code"], hit["nextPollAt"]), ("rate_limited", "2026-12-23T18:40:00Z"))
                blocked = env.run("poll", "--instance", "42", "--force", RADAR_NOW=LATER2)  # middle-click inside
                self.assertEqual(blocked["error"]["code"], "rate_limited")
                snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest", RADAR_NOW=resume)
                self.assertEqual(snap["source"], "graphql")
                summary = snap["events"]["summary"]
                self.assertEqual(summary and summary["kind"], kind)
                self.assertEqual(len(snap["events"]["popups"]), 0 if kind else 1)
                self.assertEqual(snap["events"]["sound"], "needs_me")

    def test_low_budget_wait_is_not_a_gap(self):
        """Low budget stretches the full interval to 600 s and QML waits for nextPollAt: no catch-up."""
        env = self.make_env("scenario_low_budget")
        first = env.run("poll", "--instance", "42")
        self.assertEqual(first["nextPollAt"], "2026-12-23T18:10:00Z")
        env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T18:10:00Z")
        state = env.state_file(self.STATE)
        self.assertFalse(state["catchUpPending"])
        self.assertEqual(state["expectedTickAt"], "2026-12-23T18:20:00Z")

    def test_offline_gap_then_recovery_catches_up(self):
        """US-033.EC-2: offline ticks for 20 min after a good poll -> the recovery poll sends one catch-up summary."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        for minute in range(2, 21, 2):
            bad = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="offline",
                          RADAR_NOW=f"2026-12-23T18:{minute:02d}:00Z")
            self.assertEqual(bad["events"], {"baseline": False, "summary": None, "sound": None, "popups": []})
        state = env.state_file(self.STATE)
        self.assertEqual((state["lastTickAt"], state["catchUpPending"]), ("2026-12-23T18:20:00Z", True))
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest",
                       RADAR_NOW="2026-12-23T18:21:00Z")
        self.assertEqual((snap["ok"], snap["events"]["summary"]["kind"], snap["events"]["popups"]),
                         (True, "catch_up", []))

        short = self.make_env()
        short.run("poll", "--instance", "42")
        short.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="offline", RADAR_NOW="2026-12-23T18:04:00Z")
        snap = short.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest",
                         RADAR_NOW="2026-12-23T18:06:00Z")
        self.assertEqual((snap["events"]["summary"], len(snap["events"]["popups"])), (None, 1))

    def test_pending_catch_up_defers_cache_tick_transitions(self):
        """Catch-up pending after resume and the full query fails (network drops after the notifications
        check), then a notifications-only tick inside the 60 s retry gap sees a snooze end -> nothing is
        announced yet; the next full query sends the one catch_up summary with it."""
        env = self.make_env()
        settings = json.dumps({"notifyChanged": True})
        first = env.run("poll", "--instance", "42", "--settings", settings)
        target = first["items"][0]["id"]
        env.run("act", "--instance", "42", "snooze", target, "--for", "1h")
        offline = env.run("poll", "--instance", "42", "--settings", settings,
                          RADAR_FAKE_SCENARIO="graphql_offline", RADAR_NOW="2026-12-23T19:00:00Z")
        self.assertFalse(offline["ok"])
        self.assertTrue(env.state_file(self.STATE)["catchUpPending"])
        cached = env.run("poll", "--instance", "42", "--settings", settings, RADAR_NOW="2026-12-23T19:00:59Z")
        self.assertEqual((cached["source"], cached["notifications"]), ("cache", "304"))
        self.assertEqual(cached["events"], {"baseline": False, "summary": None, "sound": None, "popups": []})
        self.assertEqual(by_id(cached)[target]["change"], {"code": "snooze_ended"})
        self.assertTrue(env.state_file(self.STATE)["catchUpPending"])
        snap = env.run("poll", "--instance", "42", "--settings", settings, RADAR_FAKE_SCENARIO="scenario_rerequest",
                       RADAR_NOW="2026-12-23T19:02:00Z")
        self.assertEqual(snap["source"], "graphql")
        self.assertEqual(snap["events"]["summary"]["kind"], "catch_up")
        self.assertEqual(sum(snap["events"]["summary"]["counts"].values()), 2)  # the re-request + the return
        self.assertIn(target, snap["events"]["summary"]["itemIds"])
        self.assertEqual((snap["events"]["popups"], snap["events"]["sound"]), ([], "needs_me"))
        self.assertFalse(env.state_file(self.STATE)["catchUpPending"])

    def test_missing_sound_file_warns(self):
        """US-018.EC-1: the chosen class's custom file is missing -> warning sound_file_missing (QML plays the default)."""
        env = self.make_env()
        settings = json.dumps({"soundNeedsMeSource": "file:/nonexistent/ping.oga"})
        env.run("poll", "--instance", "42", "--settings", settings)
        snap = env.run("poll", "--instance", "42", "--settings", settings, RADAR_FAKE_SCENARIO="scenario_rerequest",
                       RADAR_NOW=LATER)
        self.assertEqual((snap["events"]["sound"], snap["warnings"]), ("needs_me", ["sound_file_missing"]))


class ActTests(CliTestCase):
    def changed_env(self):
        """Baseline on step1, then step2: PR_kwDOAbc123 is new, PR_kwDOAbc203 changed (checks)."""
        env = self.make_env("scenario_step1")
        env.run("poll", "--instance", "42")
        snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_step2", RADAR_NOW=LATER)
        return env, snap

    def test_it006_act_seen(self):
        """IT-006: act seen -> item not changed; state seenFingerprint == fingerprint."""
        env, snap = self.changed_env()
        self.assertTrue(by_id(snap)["PR_kwDOAbc203"]["changed"])
        out = env.run("act", "--instance", "42", "seen", "PR_kwDOAbc777", "PR_kwDOAbc203", RADAR_NOW=LATER)
        self.assertEqual((out["source"], out["events"]["popups"]), ("cache", []))
        self.assertFalse(by_id(out)["PR_kwDOAbc777"]["changed"])
        self.assertFalse(by_id(out)["PR_kwDOAbc203"]["changed"])
        entry = env.state_file("github.com-octocat-42.json")["items"]["PR_kwDOAbc777"]
        self.assertEqual(entry["seenFingerprint"], entry["fingerprint"])
        unknown = env.run("act", "--instance", "42", "seen", "NOPE", RADAR_NOW=LATER)
        self.assertEqual(unknown["warnings"], ["unknown_item"])

    def test_it007_seen_all_except(self):
        """IT-007: seen-all --except PR_kwDOAbc123 -> only that item keeps changed."""
        env, snap = self.changed_env()
        self.assertEqual(snap["counts"]["anyChanged"], 2)
        out = env.run("act", "--instance", "42", "seen-all", "--except", "PR_kwDOAbc123", RADAR_NOW=LATER)
        changed = [item["id"] for item in out["items"] if item["changed"]]
        self.assertEqual(changed, ["PR_kwDOAbc123"])
        self.assertEqual((out["counts"]["anyChanged"], out["counts"]["changed"]), (1, 0))

    def test_it027_act_unseen(self):
        """IT-027: act unseen -> changed again (code unseen), persisted; later polls on the same data keep it
        changed and announce nothing, even with every popup and sound on; act seen clears it."""
        loud = json.dumps({"notifyChanged": True, "notifyWaiting": True, "soundWaiting": True})
        env = self.make_env()
        first = env.run("poll", "--instance", "42", "--settings", loud)
        waiting = next(i["id"] for i in first["items"] if i["section"] == "waiting")
        needs = next(i["id"] for i in first["items"] if i["section"] == "needs_me")
        out = env.run("act", "--instance", "42", "--settings", loud, "unseen", waiting, needs)
        items = by_id(out)
        self.assertEqual((items[waiting]["changed"], items[waiting]["change"], items[waiting]["section"]),
                         (True, {"code": "unseen"}, "changed"))
        self.assertEqual((items[needs]["changed"], items[needs]["section"]), (True, "needs_me"))
        self.assertEqual((out["counts"]["anyChanged"], out["counts"]["changed"]), (2, 1))
        self.assertEqual((out["source"], out["events"]["popups"], out["events"]["sound"]), ("cache", [], None))
        entry = env.state_file("github.com-octocat-42.json")["items"][waiting]
        self.assertEqual(entry["pendingChange"], {"code": "unseen"})
        self.assertIn("changed", entry["notified"])
        for now in (LATER, LATER2):
            again = env.run("poll", "--instance", "42", "--settings", loud, RADAR_NOW=now)
            self.assertEqual(again["source"], "graphql")
            self.assertEqual((again["events"]["popups"], again["events"]["summary"], again["events"]["sound"]),
                             ([], None, None))
            self.assertEqual((by_id(again)[waiting]["changed"], by_id(again)[waiting]["change"]),
                             (True, {"code": "unseen"}))
        seen = env.run("act", "--instance", "42", "seen", waiting, needs, RADAR_NOW=LATER2)
        self.assertFalse(by_id(seen)[waiting]["changed"])
        self.assertEqual(by_id(seen)[waiting]["section"], "waiting")
        self.assertIsNone(env.state_file("github.com-octocat-42.json")["items"][waiting]["pendingChange"])
        unknown = env.run("act", "--instance", "42", "unseen", "NOPE", RADAR_NOW=LATER2)
        self.assertEqual(unknown["warnings"], ["unknown_item"])
        env.run("act", "--instance", "42", "unseen", expect_code=2)


    def test_it008_snooze_mute_unmute(self):
        """IT-008: snooze --for 1h -> silenced.snoozed; poll at +1h -> snooze_ended; mute -> silenced.muted; unmute."""
        env = self.make_env()
        first = env.run("poll", "--instance", "42")
        target = first["items"][0]["id"]
        snap = env.run("act", "--instance", "42", "snooze", target, "--for", "1h")
        self.assertEqual((snap["source"], snap["events"]["popups"]), ("cache", []))
        self.assertNotIn(target, by_id(snap))
        self.assertEqual([(s["id"], s["until"]) for s in snap["silenced"]["snoozed"]],
                         [(target, "2026-12-23T19:00:00Z")])
        self.assertEqual(snap["counts"]["snoozed"], 1)
        back = env.run("poll", "--instance", "42", RADAR_NOW="2026-12-23T19:00:00Z")
        self.assertEqual((by_id(back)[target]["changed"], by_id(back)[target]["change"]),
                         (True, {"code": "snooze_ended"}))
        self.assertEqual(back["silenced"]["snoozed"], [])
        muted = env.run("act", "--instance", "42", "mute", target, RADAR_NOW="2026-12-23T19:00:00Z")
        self.assertNotIn(target, by_id(muted))
        self.assertEqual([m["id"] for m in muted["silenced"]["muted"]], [target])
        self.assertTrue(env.state_file("github.com-octocat-42.json")["items"][target]["muted"])
        shown = env.run("act", "--instance", "42", "unmute", target, RADAR_NOW="2026-12-23T19:00:00Z")
        self.assertIn(target, by_id(shown))
        self.assertEqual(shown["silenced"]["muted"], [])

    def test_snooze_kinds_and_usage(self):
        """--until-tomorrow (09:00 local via TZ), --until-change, unknown id, and a missing kind (exit 2)."""
        env = self.make_env()
        first = env.run("poll", "--instance", "42")
        target = first["items"][0]["id"]
        calls_after_poll = len(env.calls())
        env.run("act", "--instance", "42", "snooze", target, "--until-tomorrow", TZ="America/Sao_Paulo",
                RADAR_NOW="2026-12-24T02:30:00Z")
        entry = env.state_file("github.com-octocat-42.json")["items"][target]
        self.assertEqual(entry["snooze"], {"until": "2026-12-24T12:00:00Z", "untilChange": None})
        env.run("act", "--instance", "42", "snooze", target, "--until-change")
        entry = env.state_file("github.com-octocat-42.json")["items"][target]
        self.assertEqual((entry["snooze"]["until"], entry["snooze"]["untilChange"]), (None, entry["fingerprint"]))
        unknown = env.run("act", "--instance", "42", "snooze", "NOPE", "--for", "4h")
        self.assertEqual(unknown["warnings"], ["unknown_item"])
        env.run("act", "--instance", "42", "snooze", target, expect_code=2)
        env.run("act", "--instance", "42", "snooze", target, "--for", "2h", expect_code=2)
        self.assertEqual(len(env.calls()), calls_after_poll)  # act never runs gh

class ScopeTests(CliTestCase):
    def test_it013_scope_settings(self):
        """IT-013: team requests off + excludedRepos -> no team-only item; the query carries -repo:acme/legacy;
        out_of_scope >= 1. An excluded repo GitHub still returns is dropped by the backend too."""
        env = self.make_env()
        settings = json.dumps({"includeTeamRequests": False, "excludedRepos": ["acme/legacy", "acme/web"]})
        snap = env.run("poll", "--instance", "42", "--settings", settings)
        team_only = {"PR_kwDOAbc401", "PR_kwDOAbc403"}
        self.assertFalse(team_only & set(by_id(snap)))
        self.assertFalse(any(item["repo"] == "acme/web" for item in snap["items"]))
        self.assertGreaterEqual(snap["counts"]["out_of_scope"], 1)
        graphql = [argv for argv in env.calls() if "graphql" in argv]
        self.assertTrue(graphql)
        searches = [arg for argv in graphql for arg in argv if arg.startswith(("authored=", "direct=", "team="))]
        self.assertTrue(searches)
        for arg in searches:
            self.assertIn("-repo:acme/legacy", arg)
            self.assertIn("-repo:acme/web", arg)
        with_team = env.run("poll", "--instance", "43", "--settings", json.dumps({"includeTeamRequests": True}))
        self.assertIn("PR_kwDOAbc401", by_id(with_team))

class OperatorTests(CliTestCase):
    def test_it018_dry_run(self):
        """IT-018: poll --dry-run twice -> state dir stays empty, events empty both times."""
        env = self.make_env()
        empty = {"baseline": False, "summary": None, "sound": None, "popups": []}
        for _ in range(2):
            snap = env.run("poll", "--dry-run", "--instance", "42")
            self.assertEqual(snap["events"], empty)
            self.assertEqual(snap["counts"]["needs_me"], 2)
        self.assertFalse(env.state_dir.exists() and any(env.state_dir.iterdir()))

    def test_it019_state(self):
        """IT-019: state after one poll -> schema 1 and an items key per tracked id."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        state = env.run("state", "--instance", "42")
        self.assertEqual(state["schema"], 1)
        self.assertEqual(len(state["items"]), 11)
        self.assertEqual(state["items"]["PR_kwDOAbc777"]["reasons"], [{"code": "ci_failing"}])

    def test_it020_reset(self):
        """IT-020: act reset -> ok + key, file removed, next poll is a baseline."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        out = env.run("act", "--instance", "42", "reset")
        self.assertEqual(out, {"schema": 1, "ok": True, "reset": "github.com-octocat-42"})
        self.assertFalse((env.state_dir / "github.com-octocat-42.json").exists())
        snap = env.run("poll", "--instance", "42", RADAR_NOW=LATER)
        self.assertTrue(snap["events"]["baseline"])

    def test_state_without_any_poll(self):
        """state with no state file -> {"schema": 1, "items": {}}."""
        env = self.make_env()
        self.assertEqual(env.run("state", "--instance", "42"), {"schema": 1, "items": {}})


class ConcurrencyTests(CliTestCase):
    def test_it021_concurrent_polls(self):
        """IT-021: 3 concurrent polls -> all exit 0, state parses, distinct seq, exactly one needs-me popup."""
        env = self.make_env()
        env.run("poll", "--instance", "42")
        procs = [env.popen("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_rerequest", RADAR_NOW=LATER)
                 for _ in range(3)]
        snaps = []
        for proc in procs:
            out, err = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, err)
            snaps.append(json.loads(out))
        env.state_file("github.com-octocat-42.json")
        self.assertEqual(len({s["seq"] for s in snaps}), 3)
        popups = [p for s in snaps for p in s["events"]["popups"] if p["transition"] == "entered_needs_me"]
        self.assertEqual(len(popups), 1)
        self.assertEqual(popups[0]["itemId"], "PR_kwDOAbc204")
        self.assertEqual(popups[0]["reason"], {"code": "review_requested"})

    def test_it022_seen_during_slow_poll(self):
        """IT-022: act seen during a slow poll returns < 1 s; the poll keeps the acknowledgement."""
        env, _ = ActTests.changed_env(self)
        proc = env.popen("poll", "--instance", "42", RADAR_FAKE_SCENARIO="slow", RADAR_FAKE_BASE="scenario_step2",
                         RADAR_FAKE_DELAY="3", RADAR_NOW=LATER2)
        time.sleep(1.0)
        started = time.monotonic()
        out = env.run("act", "--instance", "42", "seen", "PR_kwDOAbc203", RADAR_NOW=LATER2)
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertFalse(by_id(out)["PR_kwDOAbc203"]["changed"])
        stdout, stderr = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, stderr)
        snap = json.loads(stdout)
        self.assertEqual(snap["source"], "graphql")
        self.assertFalse(by_id(snap)["PR_kwDOAbc203"]["changed"])
        self.assertGreater(snap["seq"], out["seq"])
        entry = env.state_file("github.com-octocat-42.json")["items"]["PR_kwDOAbc203"]
        self.assertEqual(entry["seenAt"], LATER2)
        self.assertEqual(entry["seenFingerprint"], entry["fingerprint"])

    def test_it024_item_shape_stable(self):
        """IT-024: graphql, cache and act snapshots carry identical item objects (apart from seen-derived fields)."""
        env, graphql_snap = ActTests.changed_env(self)
        cache_snap = env.run("poll", "--instance", "42", RADAR_FAKE_SCENARIO="scenario_step2",
                             RADAR_NOW="2026-12-23T18:11:00Z")
        self.assertEqual(cache_snap["source"], "cache")
        act_snap = env.run("act", "--instance", "42", "seen", "PR_kwDOAbc203", RADAR_NOW="2026-12-23T18:11:00Z")
        seen_fields = {"changed", "change", "section"}
        for other in (cache_snap, act_snap):
            for item_id, item in by_id(graphql_snap).items():
                peer = by_id(other)[item_id]
                if item_id == "PR_kwDOAbc203" and other is act_snap:
                    peer = {k: v for k, v in peer.items() if k not in seen_fields}
                    item = {k: v for k, v in item.items() if k not in seen_fields}
                self.assertEqual(peer, item, item_id)

    def test_it025_instances_independent(self):
        """IT-025: two instances with different settings alternate 4 times; each notifies its own transitions once."""
        env = self.make_env("scenario_step1")
        settings = {"1": "{}", "2": '{"includeTeamRequests": true}'}
        times = ["2026-12-23T18:00:00Z", LATER, LATER2, LATER3]
        scenarios = ["scenario_step1", "scenario_step2", "scenario_step2", "scenario_step2"]
        popups = {"1": [], "2": []}
        for now, scenario in zip(times, scenarios):
            for instance in ("1", "2"):
                snap = env.run("poll", "--instance", instance, "--settings", settings[instance],
                               RADAR_FAKE_SCENARIO=scenario, RADAR_NOW=now)
                popups[instance].append([p["itemId"] for p in snap["events"]["popups"]])
        self.assertTrue((env.state_dir / "github.com-octocat-1.json").exists())
        self.assertTrue((env.state_dir / "github.com-octocat-2.json").exists())
        for instance in ("1", "2"):
            self.assertEqual(popups[instance], [[], ["PR_kwDOAbc123"], [], []], instance)
        # marking seen in one instance does not affect the other
        env.run("act", "--instance", "1", "seen", "PR_kwDOAbc123", RADAR_NOW=LATER3)
        other = env.run("act", "--instance", "2", "seen", "NOPE", RADAR_NOW=LATER3)
        self.assertTrue(by_id(other)["PR_kwDOAbc123"]["changed"])


if __name__ == "__main__":
    unittest.main()
