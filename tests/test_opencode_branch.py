import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "opencode_branch.py"
BRANCH = "opencode/fix-$(date)"


@pytest.fixture
def checkout(tmp_path):
    env = {
        "PATH": f"{tmp_path}{os.pathsep}{os.defpath}",
        "HOME": str(tmp_path),
        "GITHUB_EVENT_PATH": str(tmp_path / "event.json"),
        "GITHUB_REPOSITORY": "owner/calendar",
        "GITHUB_RUN_ID": "101",
        "GITHUB_RUN_ATTEMPT": "2",
    }

    def git(*args):
        return subprocess.check_output(
            ["git", *args], env=env, cwd=tmp_path, text=True
        ).strip()

    git("init", "-b", "base")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.com")
    git("remote", "add", "origin", ".")
    git("commit", "--allow-empty", "-m", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("switch", "--detach")
    git("commit", "--allow-empty", "-m", "feature")
    git("update-ref", f"refs/remotes/origin/{BRANCH}", "HEAD")
    git("switch", "--detach", "origin/main")

    gh = tmp_path / "gh"
    gh.write_text(
        '#!/bin/sh\ntest "$*" = "api repos/owner/calendar/pulls/42" && cat pr.json\n'
    )
    gh.chmod(0o755)

    def run(event, *, state="open", **changes):
        head = {
            "ref": BRANCH,
            "repo": {"full_name": "owner/calendar"},
            "sha": git("rev-parse", f"origin/{changes.get('ref', BRANCH)}"),
            **changes,
        }
        (tmp_path / "pr.json").write_text(json.dumps({"state": state, "head": head}))
        (tmp_path / "event.json").write_text(json.dumps(event))
        return subprocess.run(
            [sys.executable, SCRIPT], env=env, cwd=tmp_path
        ).returncode

    return git, run


def test_issue_gets_a_new_branch_from_the_trusted_commit(checkout):
    git, run = checkout
    assert run({"issue": {"number": 42}}) == 0
    assert git("branch", "--show-current") == "opencode/task-42-101-2"
    assert git("rev-parse", "HEAD") == git("rev-parse", "origin/main")


@pytest.mark.parametrize(
    "event",
    [{"issue": {"number": 42, "pull_request": {}}}, {"pull_request": {"number": 42}}],
)
def test_both_comment_types_use_the_existing_pr_branch(checkout, event):
    git, run = checkout
    assert run(event) == 0
    assert git("branch", "--show-current") == BRANCH
    assert git("rev-parse", "--abbrev-ref", "@{upstream}") == f"origin/{BRANCH}"
    assert git("rev-parse", "HEAD") == git("rev-parse", f"origin/{BRANCH}")


@pytest.mark.parametrize(
    "changes",
    [
        {"repo": {"full_name": "fork/calendar"}},
        {"repo": None},
        {"state": "closed"},
        {"sha": "0" * 40},
        {"ref": "main"},
    ],
)
def test_invalid_or_stale_pr_stops_before_switching(checkout, changes):
    git, run = checkout
    assert run({"pull_request": {"number": 42}}, **changes) != 0
    assert git("branch", "--show-current") == ""
    assert git("rev-parse", "HEAD") == git("rev-parse", "origin/main")
