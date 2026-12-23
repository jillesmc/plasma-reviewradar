"""Shared helpers for the Review Radar test suites (stdlib unittest)."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "contents" / "code"
RADAR = CODE / "radar.py"
FAKE_GH = ROOT / "tests" / "fake_gh.py"
FIXTURES = ROOT / "tests" / "fixtures"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

LOGIN = "octocat"
NOW = "2026-12-23T18:00:00Z"


def node(node_id="PR_1", *, kind="pr", repo="acme/api", number=1, title="Title", author="alice",
         author_type="User", draft=False, state="OPEN", updated="2026-12-23T17:00:00Z", decision=None,
         checks=None, mergeable="MERGEABLE", requests=(), assignees=(), comment=None, review=None,
         relations=("authored",), assigned_at=None, created="2026-12-01T09:00:00Z"):
    """A normalized (persisted) Node, as classify consumes it."""

    def event(spec):
        if spec is None:
            return None
        login, at, *rest = spec
        return {"login": login, "type": (rest[0] if rest else "User") if login else None, "at": at}

    return {
        "id": node_id,
        "kind": kind,
        "repo": repo,
        "number": number,
        "title": title,
        "url": f"https://github.com/{repo}/{'pull' if kind == 'pr' else 'issues'}/{number}",
        "author": {"login": author, "type": author_type} if author else None,
        "isDraft": draft,
        "state": state,
        "createdAt": created,
        "updatedAt": updated,
        "reviewDecision": decision if kind == "pr" else None,
        "checks": checks if kind == "pr" else None,
        "mergeable": mergeable if kind == "pr" else None,
        "reviewRequests": [{"type": t, "login": login} for t, login in requests],
        "assignees": list(assignees),
        "latestComment": event(comment),
        "latestReview": event(review),
        "relations": sorted(relations),
        "assignedAt": assigned_at,
    }


def scenario(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class Env:
    """Temp state dir + fake gh environment for process-level runs."""

    def __init__(self, scenario_name="scenario_mixed", now=NOW, **extra):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tmp.name) / "state"
        self.log = Path(self.tmp.name) / "gh.log"
        self.vars = {
            "RADAR_GH": str(FAKE_GH),
            "RADAR_STATE_DIR": str(self.state_dir),
            "RADAR_FAKE_SCENARIO": scenario_name,
            "RADAR_FAKE_LOG": str(self.log),
            "RADAR_NOW": now,
            "RADAR_DND": "0",
        }
        self.vars.update(extra)

    def env(self, **overrides):
        env = dict(os.environ)
        for key in ("RADAR_FAKE_LOGIN", "RADAR_FAKE_BASE", "RADAR_FAKE_DELAY"):
            env.pop(key, None)
        env.update(self.vars)
        env.update({k: v for k, v in overrides.items() if v is not None})
        return env

    def popen(self, *args, **overrides):
        return subprocess.Popen([sys.executable, str(RADAR), *args], env=self.env(**overrides),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def run(self, *args, expect_code=0, **overrides):
        proc = subprocess.run([sys.executable, str(RADAR), *args], env=self.env(**overrides),
                              capture_output=True, text=True, timeout=120)
        if proc.returncode != expect_code:
            raise AssertionError(f"exit {proc.returncode} != {expect_code}\nstdout={proc.stdout}\nstderr={proc.stderr}")
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines() if line.strip()]

    def state_file(self, name):
        return json.loads((self.state_dir / name).read_text())

    def cleanup(self):
        self.tmp.cleanup()


def script_gh(directory, stdout="", stderr="", code=0, sleep=0.0):
    """Write a one-shot fake gh that prints fixed output and logs its argv."""
    path = Path(directory) / "gh-fixed.py"
    log = Path(directory) / "gh-fixed.log"
    path.write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import json, sys, time
        with open({str(log)!r}, "a") as fh:
            fh.write(json.dumps(sys.argv[1:]) + "\\n")
        time.sleep({sleep!r})
        sys.stdout.write({stdout!r})
        sys.stderr.write({stderr!r})
        sys.exit({code!r})
    """))
    path.chmod(0o755)
    return path, log
