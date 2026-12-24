#!/usr/bin/env python3
"""Decide what CI has to run, so each code state is tested once.

The `plan` job of .github/workflows/release-please.yml runs this on its checkout and
writes `mode` to $GITHUB_OUTPUT (and the reason to $GITHUB_STEP_SUMMARY):

  full   run both suites (test and test-plasma5)
  skip   an identical tree already passed both suites
  quick  only release files or documentation differ from a tree that passed both suites

A manual run and a pull request that changes code are always `full`, and so is every
doubt: an API or git error, an unexpected checkout, no matching run.

Evidence is a workflow run whose `test` and `test-plasma5` jobs both concluded with
success (never `skipped`), for a commit on main's first-parent history. The tree that a
run tested must be known exactly:

  push, manual   the run's head commit is that main commit
  pull request   the run tested the merge of the PR head into main, not the head itself.
                 It counts for the main commit that merged it only if the head has the
                 same tree as that commit and contains that commit's first parent, and
                 the run is older than that commit. Every main commit the run can have
                 merged is then part of the head, so the merge equals the head.
                 (A rebase merge of several commits does not match and runs in full.)

Needs a full clone, git, GITHUB_EVENT_NAME, GITHUB_REPOSITORY and GH_TOKEN with
actions:read. Stdlib only.
"""

import json
import os
import re
import subprocess
import sys
import urllib.request
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = "release-please.yml"
SUITES = ("test", "test-plasma5")
HISTORY = 100  # main commits and workflow runs to look back

RELEASE_FILES = {".release-please-manifest.json", "CHANGELOG.md"}
DOC_DIRS = ("docs/", ".compozy/")
# Markdown in these is package content or test input, not documentation.
CODE_DIRS = ("contents/", "plasma5/", "tests/", "tools/", "docker/")
VERSION_LINE = re.compile(r'(\s*"Version": ")[0-9A-Za-z.+-]+(",?\s*)')

Plan = namedtuple("Plan", "mode reason url")
Change = namedtuple("Change", "path old_mode new_mode status")


def is_inert(path):
    """True for release files and documentation: files no suite depends on."""
    if path in RELEASE_FILES or path.startswith(DOC_DIRS):
        return True
    return path.endswith(".md") and not path.startswith(CODE_DIRS)


def only_version_changed(old, new):
    """True if two metadata.json texts differ in the value of one "Version" line only."""
    old, new = old.splitlines(True), new.splitlines(True)
    changed = [pair for pair in zip(old, new) if pair[0] != pair[1]]
    if len(old) != len(new) or len(changed) != 1:
        return False
    before, after = (VERSION_LINE.fullmatch(line) for line in changed[0])
    return bool(before and after and before.groups() == after.groups())


class Repo:
    """The git questions the decision needs, asked in one clone."""

    def __init__(self, root=ROOT):
        self.root = str(root)

    def _run(self, *args):
        return subprocess.run(("git",) + args, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def _git(self, *args):
        result = self._run(*args)
        if result.returncode:
            raise RuntimeError("git %s: %s" % (args[0], os.fsdecode(result.stderr).strip()))
        return os.fsdecode(result.stdout)

    def commit(self, rev):
        return self._git("rev-parse", "--verify", rev + "^{commit}").strip()

    def tree(self, rev):
        return self._git("rev-parse", "--verify", rev + "^{tree}").strip()

    def parents(self, rev):
        return self._git("rev-list", "--no-walk", "--parents", rev).split()[1:]

    def commit_time(self, rev):
        return int(self._git("show", "-s", "--format=%ct", rev))

    def main_history(self, tip):
        return self._git("rev-list", "--first-parent", "-n", str(HISTORY), tip).split()

    def contains(self, head, commit):
        """True if commit is head or one of its ancestors; fetches head (a PR head) if needed."""
        if self._run("cat-file", "-e", head + "^{commit}").returncode:
            self._git("fetch", "--no-tags", "--quiet", "origin", head)
        result = self._run("merge-base", "--is-ancestor", commit, head)
        if result.returncode not in (0, 1):
            raise RuntimeError("git merge-base: %s" % os.fsdecode(result.stderr).strip())
        return result.returncode == 0

    def code_changes(self, old, new):
        """Paths that differ between two commits and are neither release files nor documentation."""
        fields = self._git("diff-tree", "-r", "-z", "--raw", "--no-renames", old, new).split("\0")
        changes = []
        for info, path in zip(fields[::2], fields[1::2]):
            old_mode, new_mode, _, _, status = info.lstrip(":").split()
            changes.append(Change(path, old_mode, new_mode, status))
        return [c.path for c in changes if not is_inert(c.path) and not self._version_bump(c, old, new)]

    def _version_bump(self, change, old, new):
        return (change.path == "metadata.json" and change.status == "M" and change.old_mode == change.new_mode
                and only_version_changed(self._git("show", old + ":metadata.json"),
                                         self._git("show", new + ":metadata.json")))


class Api:
    """The workflow's recent runs and their jobs, from the GitHub REST API."""

    def __init__(self, repository, token, base="https://api.github.com"):
        self.url = "%s/repos/%s/actions" % (base, repository)
        self.token = token

    def _get(self, path):
        request = urllib.request.Request(self.url + path, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + self.token,
            "X-GitHub-Api-Version": "2022-11-28",
        })
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)

    def runs(self):
        return self._get("/workflows/%s/runs?per_page=%d" % (WORKFLOW, HISTORY))["workflow_runs"]

    def jobs(self, run_id):
        return self._get("/runs/%d/jobs?filter=latest&per_page=100" % run_id)["jobs"]


def suites_passed(jobs):
    """True if each suite ran exactly once and succeeded; a skipped suite proves nothing."""
    return all([job["conclusion"] for job in jobs if job["name"] == suite] == ["success"] for suite in SUITES)


def tested_exactly(run, commit, repo):
    """True if the tree that this run checked out is the tree of this main commit."""
    if run["event"] in ("push", "workflow_dispatch"):
        return run["head_sha"] == commit
    if run["event"] != "pull_request" or (run["head_commit"] or {}).get("tree_id") != repo.tree(commit):
        return False
    created = datetime.strptime(run["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    parents = repo.parents(commit)
    return (bool(parents) and created.timestamp() <= repo.commit_time(commit)
            and repo.contains(run["head_sha"], parents[0])
            and repo.tree(run["head_sha"]) == repo.tree(commit))


def make_plan(event, repo, api, run_id=None):
    """The Plan for the checked-out commit. Raises on git and API errors; see safe_plan."""
    if event not in ("push", "pull_request"):
        return Plan("full", "a %s run always runs everything" % event, None)
    head = tip = repo.commit("HEAD")
    if event == "pull_request":
        parents = repo.parents(head)
        if len(parents) != 2:
            return Plan("full", "the checkout is not the pull request's merge commit", None)
        tip = parents[0]
        code = repo.code_changes(tip, head)
        if code:
            more = " and %d more" % (len(code) - 5) if len(code) > 5 else ""
            return Plan("full", "the pull request changes code: %s%s" % (json.dumps(code[:5]), more), None)

    runs = [run for run in api.runs() if run["id"] != run_id]
    close = None
    for commit in repo.main_history(tip):
        identical = repo.tree(commit) == repo.tree(head)
        if not identical and (close or repo.code_changes(commit, head)):
            continue
        for run in runs:
            if tested_exactly(run, commit, repo) and suites_passed(api.jobs(run["id"])):
                if identical:
                    return Plan("skip", "an identical tree (main commit %s) passed both suites" % commit[:7],
                                run["html_url"])
                close = close or Plan("quick", "only release files or documentation differ from main commit %s, "
                                      "whose tree passed both suites" % commit[:7], run["html_url"])
    return close or Plan("full", "no run passed both suites on this tree, or on one that differs only in "
                         "release files or documentation", None)


def safe_plan(*args, **kwargs):
    try:
        return make_plan(*args, **kwargs)
    except Exception as exc:  # any doubt means the suites run
        return Plan("full", "the lookup failed: %s" % json.dumps("%s: %s" % (type(exc).__name__, exc)), None)


def main():
    env = os.environ
    api = Api(env.get("GITHUB_REPOSITORY", ""), env.get("GH_TOKEN", ""),
              env.get("GITHUB_API_URL", "https://api.github.com"))
    plan = safe_plan(env.get("GITHUB_EVENT_NAME", "local"), Repo(), api, int(env.get("GITHUB_RUN_ID", 0)))
    report = "CI plan: **%s**: %s%s" % (plan.mode, plan.reason, " ([run](%s))" % plan.url if plan.url else "")
    print(report)
    for variable, line in (("GITHUB_STEP_SUMMARY", report), ("GITHUB_OUTPUT", "mode=" + plan.mode)):
        if env.get(variable):
            with open(env[variable], "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
