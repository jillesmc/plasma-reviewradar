"""Unit tests for tools/ci_plan.py: which checks CI runs for a commit.

Real throwaway git repositories with a fake runs API. Skipped without git (the Plasma 5
container has none); the `test` job covers them.
"""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

TOOL = Path(__file__).resolve().parents[1] / "tools" / "ci_plan.py"

_spec = importlib.util.spec_from_file_location("ci_plan_tool", str(TOOL))
ci_plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_plan)

PASSED = {"test": "success", "test-plasma5": "success", "release-please": "skipped"}
SKIPPED = {"plan": "success", "test": "skipped", "test-plasma5": "skipped", "quick": "success"}


def metadata(version, name="Widget"):
    return json.dumps({"KPlugin": {"Name": name, "Version": version, "License": "GPL"}}, indent=4) + "\n"


class FakeApi:
    def __init__(self):
        self.recorded, self.results = [], {}

    def add(self, event, sha, tree, minute, results=PASSED):
        run_id = len(self.recorded) + 1
        created = datetime.fromtimestamp(minute * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.recorded.insert(0, {"id": run_id, "event": event, "head_sha": sha, "created_at": created,
                                 "head_commit": {"tree_id": tree}, "html_url": "https://runs/%d" % run_id})
        self.results[run_id] = [{"name": name, "conclusion": result} for name, result in results.items()]
        return run_id

    def runs(self):
        return self.recorded

    def jobs(self, run_id):
        return self.results[run_id]


@unittest.skipUnless(shutil.which("git"), "needs git")
class PlanCase(unittest.TestCase):
    """`self.minute` is the clock: every commit and run happens one minute after the last."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.minute = 30000000
        self.api = FakeApi()
        self.repo = ci_plan.Repo(self.root)
        self.git("init", "-q", "-b", "main")
        self.base = self.commit({"contents/main.qml": "one\n", "README.md": "readme\n", "CHANGELOG.md": "0.1.0\n",
                                 ".release-please-manifest.json": '{".": "0.1.0"}\n',
                                 "metadata.json": metadata("0.1.0")})

    def git(self, *args):
        self.minute += 1
        stamp = "%d +0000" % (self.minute * 60)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_AUTHOR_DATE=stamp,
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org", GIT_COMMITTER_DATE=stamp)
        return subprocess.run(("git",) + args, cwd=str(self.root), env=env, check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def branch(self, name, files, start="main"):
        """A pull request branch with one commit; leaves main checked out."""
        self.git("checkout", "-q", "-b", name, start)
        head = self.commit(files)
        self.git("checkout", "-q", "main")
        return head

    def merge(self, name):
        self.git("merge", "-q", "--no-ff", "-m", "merge", name)
        return self.git("rev-parse", "HEAD")

    def ran(self, event, sha, results=PASSED):
        self.minute += 1
        return self.api.add(event, sha, self.git("rev-parse", sha + "^{tree}"), self.minute, results)

    def plan(self, event="push", **kwargs):
        return ci_plan.safe_plan(event, self.repo, self.api, **kwargs)

    def assertMode(self, mode, event="push", **kwargs):
        plan = self.plan(event, **kwargs)
        self.assertEqual(plan.mode, mode, plan.reason)
        return plan


class Push(PlanCase):
    def test_merge_of_a_tested_pull_request_is_skipped(self):
        run = self.ran("pull_request", self.branch("pr", {"contents/main.qml": "two\n"}))
        self.merge("pr")
        self.assertEqual(self.assertMode("skip").url, "https://runs/%d" % run)

    def test_squash_merge_of_a_tested_pull_request_is_skipped(self):
        self.ran("pull_request", self.branch("pr", {"contents/main.qml": "two\n"}))
        self.git("merge", "-q", "--squash", "pr")
        self.git("commit", "-q", "-m", "squashed")
        self.assertMode("skip")

    def test_main_moved_before_the_merge_runs_in_full(self):
        head = self.branch("pr", {"contents/main.qml": "two\n"})
        self.ran("push", self.commit({"contents/other.qml": "other\n"}))
        self.ran("pull_request", head)
        self.merge("pr")
        self.assertMode("full")

    def test_equal_trees_do_not_hide_that_the_run_tested_a_merge(self):
        # The run tested head + bad.qml; the revert makes the merged tree equal to the head's.
        head = self.branch("pr", {"contents/main.qml": "two\n"})
        self.commit({"contents/bad.qml": "bad\n"})
        self.ran("pull_request", head)
        self.git("revert", "--no-edit", "HEAD")
        merged = self.merge("pr")
        self.assertEqual(self.repo.tree(merged), self.repo.tree(head))
        self.assertMode("full")

    def test_run_created_after_the_merge_is_no_evidence(self):
        head = self.branch("pr", {"contents/main.qml": "two\n"})
        self.merge("pr")
        self.ran("pull_request", head)
        self.assertMode("full")

    def test_suites_that_did_not_both_succeed_are_no_evidence(self):
        head = self.branch("pr", {"contents/main.qml": "two\n"})
        for results in (SKIPPED, dict(PASSED, test="failure"), dict(PASSED, **{"test-plasma5": "cancelled"}),
                        dict(PASSED, test=None), {"test": "success"}, {}):
            self.ran("pull_request", head, results)
        self.merge("pr")
        self.assertMode("full")

    def test_no_run_at_all_runs_in_full(self):
        self.assertMode("full")

    def test_the_current_run_is_not_its_own_evidence(self):
        run = self.ran("push", self.base)
        self.assertMode("full", run_id=run)

    def test_manual_run_on_the_same_commit_is_evidence(self):
        self.ran("workflow_dispatch", self.base)
        self.assertMode("skip")

    def test_release_and_docs_only_is_quick(self):
        run = self.ran("push", self.base)
        self.commit({"README.md": "new\n", "docs/a.png": "x", ".compozy/x.json": "{}", "CHANGELOG.md": "0.2.0\n",
                     ".release-please-manifest.json": '{".": "0.2.0"}\n', "metadata.json": metadata("0.2.0")})
        self.assertEqual(self.assertMode("quick").url, "https://runs/%d" % run)

    def test_quick_traces_back_past_quick_runs(self):
        run = self.ran("push", self.base)
        for text in ("a\n", "b\n"):
            self.ran("push", self.commit({"README.md": text}), SKIPPED)
        self.assertEqual(self.assertMode("quick").url, "https://runs/%d" % run)

    def test_docs_after_an_untested_code_change_run_in_full(self):
        self.ran("push", self.base)
        self.ran("push", self.commit({"contents/main.qml": "two\n"}), dict(PASSED, test="failure"))
        self.commit({"README.md": "new\n"})
        self.assertMode("full")

    def test_release_merge_after_a_skipped_main_run(self):
        # PR tested -> main skipped -> release PR quick -> release merge quick, all from one full run.
        run = self.ran("pull_request", self.branch("pr", {"contents/main.qml": "two\n"}))
        self.ran("push", self.merge("pr"), dict(SKIPPED, quick="skipped"))
        self.ran("pull_request", self.branch("release", {"metadata.json": metadata("0.2.0")}), SKIPPED)
        self.merge("release")
        self.assertEqual(self.assertMode("quick").url, "https://runs/%d" % run)


class PullRequest(PlanCase):
    def check_out_merge_of(self, name):
        self.git("checkout", "-q", "--detach", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge ref", name)

    def test_code_change_runs_in_full(self):
        self.ran("push", self.base)
        self.branch("pr", {"contents/main.qml": "two\n", "README.md": "new\n"})
        self.check_out_merge_of("pr")
        self.assertIn("contents/main.qml", self.assertMode("full", "pull_request").reason)

    def test_docs_on_a_tested_base_is_quick(self):
        self.ran("push", self.base)
        self.branch("pr", {"README.md": "new\n"})
        self.check_out_merge_of("pr")
        self.assertMode("quick", "pull_request")

    def test_docs_on_an_untested_base_runs_in_full(self):
        self.branch("pr", {"README.md": "new\n"})
        self.check_out_merge_of("pr")
        self.assertMode("full", "pull_request")

    def test_checkout_that_is_not_the_merge_ref_runs_in_full(self):
        self.ran("push", self.base)
        self.commit({"README.md": "new\n"})
        self.assertMode("full", "pull_request")


class Doubt(PlanCase):
    def test_manual_and_unknown_events_always_run_in_full(self):
        self.ran("push", self.base)
        self.assertMode("skip")
        for event in ("workflow_dispatch", "schedule", ""):
            self.assertMode("full", event)

    def test_api_and_git_errors_run_in_full(self):
        self.ran("push", self.base)
        for name in ("runs", "jobs"):
            with mock.patch.object(self.api, name, side_effect=OSError("down")):
                self.assertIn("down", self.assertMode("full").reason)
        self.repo = ci_plan.Repo(self.root / "missing")
        self.assertMode("full")


class Changes(PlanCase):
    def code(self, files):
        return self.repo.code_changes(self.base, self.commit(files))

    def test_metadata_counts_as_code_unless_only_the_version_changed(self):
        self.assertEqual(self.code({"metadata.json": metadata("0.2.0-rc.1")}), [])
        self.assertEqual(self.code({"metadata.json": metadata("0.2.0", "Other")}), ["metadata.json"])
        self.assertEqual(self.code({"metadata.json": metadata("0.2.0") + "\n"}), ["metadata.json"])

    def test_metadata_mode_change_and_removal_count_as_code(self):
        (self.root / "metadata.json").chmod(0o755)
        self.assertEqual(self.code({"metadata.json": metadata("0.2.0")}), ["metadata.json"])
        (self.root / "metadata.json").unlink()
        self.assertEqual(self.code({}), ["metadata.json"])

    def test_a_file_moved_into_docs_still_counts(self):
        (self.root / "docs").mkdir()
        (self.root / "contents/main.qml").rename(self.root / "docs/main.qml")
        self.assertEqual(self.code({}), ["contents/main.qml"])

    def test_paths(self):
        for path in ("README.md", "docs/screenshots/a.png", ".compozy/a.json", "CHANGELOG.md", "notes/x.md"):
            self.assertTrue(ci_plan.is_inert(path), path)
        for path in ("contents/README.md", "tests/fixtures/a.md", "docsx/a", "LICENSE", "release-please-config.json",
                     "metadata.json", ".github/workflows/release-please.yml", "sub/CHANGELOG", "tools/ci_plan.py"):
            self.assertFalse(ci_plan.is_inert(path), path)


class Output(unittest.TestCase):
    def test_writes_the_mode_and_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            output, summary = Path(tmp, "output"), Path(tmp, "summary")
            env = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_OUTPUT": str(output),
                   "GITHUB_STEP_SUMMARY": str(summary)}
            with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ci_plan.main(), 0)
            self.assertEqual(output.read_text(), "mode=full\n")
            self.assertIn("always runs everything", summary.read_text())


if __name__ == "__main__":
    unittest.main()
