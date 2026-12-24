"""gh client unit tests. Spec: Integration Points; System Architecture › GhClient; US-030, US-033."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import FAKE_GH, script_gh

from radar import gh, poller
from radar.settings import Settings
from radar.state import empty_state


class GhTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        for key in ("RADAR_FAKE_LOGIN", "RADAR_FAKE_BASE", "RADAR_FAKE_DELAY"):
            os.environ.pop(key, None)

    def use_fake(self, scenario="scenario_mixed"):
        log = Path(self.tmp.name) / "fake.log"
        os.environ.update({"RADAR_GH": str(FAKE_GH), "RADAR_FAKE_SCENARIO": scenario, "RADAR_FAKE_LOG": str(log)})
        return log

    def use_script(self, **kwargs):
        path, log = script_gh(self.tmp.name, **kwargs)
        os.environ["RADAR_GH"] = str(path)
        return log


class QueryBuilding(unittest.TestCase):
    def test_ut046_queries(self):
        """UT-046: six aliases; every query ends with archived:false plus exclusions."""
        queries = gh.build_queries(["acme", "acme/legacy"])
        self.assertEqual(set(queries), {"authored", "direct", "team", "reviewed", "issues", "assigned"})
        for alias, text in queries.items():
            with self.subTest(alias=alias):
                self.assertTrue(text.endswith("archived:false -org:acme -repo:acme/legacy"), text)
        self.assertTrue(gh.build_queries()["direct"].endswith("user-review-requested:@me -author:@me archived:false"))


class Auth(GhTestCase):
    def test_ut090_active_login(self):
        """UT-090: active_login via gh auth status --json; no graphql call."""
        log = self.use_fake()
        self.assertEqual(gh.active_login("github.com"), "octocat")
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(calls, [["auth", "status", "--active", "--hostname", "github.com", "--json", "hosts"]])

    def test_ut091_not_logged_in(self):
        """UT-091: 'not logged into any GitHub hosts' exit 4 -> gh_unauthenticated (and empty hosts with exit 0)."""
        self.use_script(stderr="You are not logged into any GitHub hosts. To log in, run: gh auth login\n", code=4)
        with self.assertRaises(gh.GhError) as ctx:
            gh.active_login("github.com")
        self.assertEqual(ctx.exception.code, "gh_unauthenticated")
        self.use_fake("unauth")
        with self.assertRaises(gh.GhError) as ctx:
            gh.active_login("ghe.acme.io")
        self.assertEqual(ctx.exception.code, "gh_unauthenticated")
        self.assertIn("ghe.acme.io", ctx.exception.detail)

    def test_ut093_gh_missing(self):
        """UT-093: RADAR_GH=/nonexistent -> gh_missing."""
        os.environ["RADAR_GH"] = "/nonexistent"
        with self.assertRaises(gh.GhError) as ctx:
            gh.active_login("github.com")
        self.assertEqual(ctx.exception.code, "gh_missing")


class ErrorMapping(GhTestCase):
    def test_ut094_offline(self):
        """UT-094: 'dial tcp ... no such host' -> offline; a call timeout -> offline."""
        self.use_script(stderr="error connecting to api.github.com\ndial tcp: lookup api.github.com: no such host\n",
                        code=1)
        with self.assertRaises(gh.GhError) as ctx:
            gh.search_all("github.com", gh.build_queries())
        self.assertEqual(ctx.exception.code, "offline")
        self.use_script(sleep=3, stdout="HTTP/2.0 200 OK\r\n\r\n{}")
        with mock.patch.object(gh, "CALL_TIMEOUT_S", 0.5):
            with self.assertRaises(gh.GhError) as ctx:
                gh.search_all("github.com", gh.build_queries())
        self.assertEqual(ctx.exception.code, "offline")

    def test_deadline_shared(self):
        """Every call of a poll shares one deadline: an exhausted deadline fails fast as offline."""
        self.use_fake()
        deadline = gh.Deadline(0)
        with self.assertRaises(gh.GhError) as ctx:
            gh.search_all("github.com", gh.build_queries(), deadline)
        self.assertEqual(ctx.exception.code, "offline")

    def test_ut095_secondary_limit(self):
        """UT-095: 403 + Retry-After 60 + secondary text -> secondary_rate_limit, retry_after 60."""
        body = json.dumps({"message": "You have exceeded a secondary rate limit"})
        self.use_script(stdout="HTTP/2.0 403 Forbidden\r\nRetry-After: 60\r\n\r\n" + body,
                        stderr="gh: You have exceeded a secondary rate limit (HTTP 403)\n", code=1)
        with self.assertRaises(gh.GhError) as ctx:
            gh.search_all("github.com", gh.build_queries())
        self.assertEqual((ctx.exception.code, ctx.exception.retry_after), ("secondary_rate_limit", 60))

    def test_secondary_checked_before_rate_limit(self):
        """403 precedence: secondary text wins over 'rate limit exceeded'; plain exhaustion -> rate_limited."""
        err = gh.map_error(403, {}, "API rate limit exceeded ... secondary rate limit", "")
        self.assertEqual(err.code, "secondary_rate_limit")
        self.assertEqual(gh.map_error(403, {"x-ratelimit-remaining": "0"}, "API rate limit exceeded", "").code,
                         "rate_limited")
        self.assertEqual(gh.map_error(401, {}, "Bad credentials", "").code, "gh_unauthenticated")

    def test_ut096_graphql_errors(self):
        """UT-096: GraphQL errors[] -> api_error with GitHub's message."""
        self.use_script(stdout="HTTP/2.0 200 OK\r\n\r\n" + json.dumps({"errors": [{"message": "Something went wrong"}]}),
                        stderr="gh: Something went wrong\n", code=1)
        with self.assertRaises(gh.GhError) as ctx:
            gh.search_all("github.com", gh.build_queries())
        self.assertEqual((ctx.exception.code, ctx.exception.detail), ("api_error", "Something went wrong"))


class Calls(GhTestCase):
    def test_ut097_notifications_304(self):
        """UT-097: 304 printed with exit 1 -> (304, etag, [], 60), no exception."""
        self.use_script(stdout='HTTP/2.0 304 Not Modified\r\nEtag: W/"abc"\r\nX-Poll-Interval: 60\r\n\r\n',
                        stderr="gh: HTTP 304\n", code=1)
        self.assertEqual(gh.notifications_since("github.com", 'W/"abc"'), (304, 'W/"abc"', [], 60))

    def test_ut109_query_file_with_F(self):
        """UT-109: GraphQL is sent with -F query=@<file>, never -f query=@."""
        log = self.use_fake()
        raw, rate = gh.search_all("github.com", gh.build_queries())
        args = json.loads(log.read_text().splitlines()[-1])
        i = args.index("-F")
        self.assertTrue(args[i + 1].startswith("query=@") and args[i + 1].endswith("query.graphql"))
        self.assertNotIn("-f", [a for a, b in zip(args, args[1:]) if b.startswith("query=")])
        self.assertTrue(Path(args[i + 1][len("query=@"):]).is_file())
        self.assertEqual(rate["lastCost"], 14 + 2)  # plus one point per Hydrate batch of 10 ids
        self.assertEqual(len(raw["authored"]["nodes"]), 5)
        self.assertIn("reviewDecision", raw["authored"]["nodes"][0])  # fields come from Hydrate

    def test_node_lookup(self):
        """Node lookup returns state plus relations data; missing ids -> None (B-006)."""
        self.use_fake("scenario_lifecycle")
        found, rate = gh.nodes("github.com", ["PR_kwDOAbc205", "I_kwDOAbc302"], "octocat")
        self.assertEqual(found["PR_kwDOAbc205"]["state"], "MERGED")
        self.assertIn("myReviews", found["PR_kwDOAbc205"])
        self.assertIsNone(found["I_kwDOAbc302"])

    def test_ut092_pagination_to_200(self):
        """UT-092: issueCount 260, 50 per page -> follows `after` cursors to 200 nodes, then truncated 200 of 260."""
        log = self.use_fake("scenario_260_authored")
        raw, rate = gh.search_all("github.com", gh.build_queries())
        self.assertEqual((raw["authored"]["issueCount"], len(raw["authored"]["nodes"])), (260, 200))
        self.assertEqual(len({n["id"] for n in raw["authored"]["nodes"]}), 200)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        pages = [argv for argv in calls if "operationName=Page" in argv]
        self.assertEqual([[a for a in argv if a.startswith("after=")] for argv in pages],
                         [["after=50"], ["after=100"], ["after=150"]])
        self.assertTrue(all("q=" + gh.build_queries()["authored"] in argv for argv in pages))
        self.assertEqual(rate["lastCost"], 14 + 3 + 20)  # every page's and Hydrate batch's cost is summed
        hydrate = [argv for argv in calls if "operationName=Hydrate" in argv]
        sizes = [sum(a.startswith("ids[]=") for a in argv) for argv in hydrate]
        self.assertEqual((len(hydrate), max(sizes), sum(sizes)), (20, gh.HYDRATE_BATCH, 200))  # small batches
        fetched = poller.fetch("github.com", "octocat", Settings(), empty_state("github.com", "octocat", "t"),
                               gh.Deadline())
        self.assertEqual(fetched.truncated, [{"relation": "authored", "shown": 200, "total": 260}])
        self.assertEqual(len(fetched.nodes), 200)

    def test_ut110_notifications_403_precedence(self):
        """UT-110: /notifications 403 + Retry-After -> secondary_rate_limit; plain 403/404 -> notifications_unavailable."""
        self.use_script(stdout="HTTP/2.0 403 Forbidden\r\nRetry-After: 60\r\n\r\n" + json.dumps({"message": "Forbidden"}),
                        stderr="gh: Forbidden (HTTP 403)\n", code=1)
        with self.assertRaises(gh.GhError) as ctx:
            gh.notifications_since("github.com", 'W/"abc"')
        self.assertEqual((ctx.exception.code, ctx.exception.retry_after), ("secondary_rate_limit", 60))
        body = json.dumps({"message": "You have exceeded a secondary rate limit"})
        self.use_script(stdout="HTTP/2.0 403 Forbidden\r\n\r\n" + body, stderr="gh: (HTTP 403)\n", code=1)
        with self.assertRaises(gh.GhError) as ctx:
            gh.notifications_since("github.com", None)
        self.assertEqual(ctx.exception.code, "secondary_rate_limit")
        for status in (403, 404):
            with self.subTest(status=status):
                self.use_script(stdout=f"HTTP/2.0 {status} Nope\r\n\r\n" + json.dumps({"message": "Not Found"}),
                                stderr=f"gh: Not Found (HTTP {status})\n", code=1)
                with self.assertRaises(gh.GhError) as ctx:
                    gh.notifications_since("github.com", None)
                self.assertEqual(ctx.exception.code, "notifications_unavailable")

    def test_notifications_200_and_poll_interval(self):
        """200 -> new ETag, threads and GitHub's X-Poll-Interval."""
        threads = [{"id": "1", "updated_at": "2026-12-23T18:00:30Z"}]
        self.use_script(stdout='HTTP/2.0 200 OK\r\nEtag: W/"def"\r\nX-Poll-Interval: 120\r\n\r\n' + json.dumps(threads))
        self.assertEqual(gh.notifications_since("github.com", 'W/"abc"'), (200, 'W/"def"', threads, 120))

    def test_rate_limited_reset_header(self):
        """RATE_LIMITED GraphQL errors carry GitHub's X-RateLimit-Reset as reset_at."""
        self.use_fake("rate_exhausted")
        with self.assertRaises(gh.GhError) as ctx:
            gh.search_all("github.com", gh.build_queries())
        self.assertEqual((ctx.exception.code, ctx.exception.reset_at), ("rate_limited", "2026-12-23T18:40:00Z"))

if __name__ == "__main__":
    unittest.main()
