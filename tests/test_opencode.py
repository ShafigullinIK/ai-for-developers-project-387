import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "opencode.py"
REPO = "owner/calendar"


@pytest.fixture
def event():
    return {
        "action": "created",
        "issue": {"number": 42},
        "comment": {
            "id": 9,
            "user": {"login": "owner", "type": "User"},
            "body": "/oc explain this issue",
        },
    }


@pytest.fixture
def workflow(tmp_path, event):
    gh = tmp_path / "gh"
    gh.write_text(
        """#!/bin/sh
set -eu
if [ "$2" = "--method" ]; then
    echo "$3 $4" > endpoint
    cat > payload
else
    test "$2" = "repos/owner/calendar/pulls/42"
    echo "$HEAD_REPO"
fi
"""
    )
    gh.chmod(0o755)
    payload = tmp_path / "event.json"

    def run(operation, *, head="", messages=(), check=True):
        payload.write_text(json.dumps(event))
        return subprocess.run(
            [sys.executable, SCRIPT, operation],
            cwd=tmp_path,
            env={
                "PATH": f"{tmp_path}{os.pathsep}{os.defpath}",
                "GITHUB_EVENT_PATH": str(payload),
                "GITHUB_REPOSITORY": REPO,
                "HEAD_REPO": head,
                "GH_TOKEN": "fixture-marker",
            },
            input="".join(json.dumps(message) + "\n" for message in messages),
            text=True,
            capture_output=True,
            timeout=10,
            check=check,
        )

    return run


@pytest.mark.parametrize("command", ["/oc", "/opencode"])
def test_owner_command_passes_as_text(event, workflow, command):
    request = 'Объясни "$(date)"\nи покажи `README.md`'
    event["comment"]["body"] = f"{command} {request}"
    assert workflow("authorize").stdout.strip() == "allowed=true"
    assert workflow("prompt").stdout.rstrip().endswith(request)


@pytest.mark.parametrize("body", ["thanks", "try /oc", "/october", "/opencode-other"])
def test_ignores_non_commands(event, workflow, body):
    event["comment"]["body"] = body
    assert not workflow("authorize").stdout


def test_ignores_edits_bots_and_other_users(event, workflow):
    event["action"] = "edited"
    assert not workflow("authorize").stdout
    event["action"] = "created"
    event["comment"]["user"]["type"] = "Bot"
    assert not workflow("authorize").stdout
    event["comment"]["user"] = {"login": "someone", "type": "User"}
    assert not workflow("authorize").stdout


@pytest.mark.parametrize("review", [False, True])
def test_only_same_repository_pr_is_allowed(workflow, event, review):
    if review:
        event["pull_request"] = event.pop("issue")
    else:
        event["issue"]["pull_request"] = {"url": "https://example.com/pulls/42"}
    assert not workflow("authorize", head="fork/calendar").stdout
    assert not workflow("authorize", head="null").stdout
    assert workflow("authorize", head=REPO).stdout.strip() == "allowed=true"


@pytest.mark.parametrize(
    ("root", "endpoint"),
    [
        (None, "issues/42/comments"),
        (9, "pulls/42/comments/9/replies"),
        (6, "pulls/42/comments/6/replies"),
    ],
)
def test_posts_only_last_text_to_original_thread(
    workflow, event, tmp_path, root, endpoint
):
    if root:
        event["pull_request"] = event.pop("issue")
        if root != 9:
            event["comment"]["in_reply_to_id"] = root
    workflow(
        "reply",
        messages=[
            {"type": "text", "part": {"text": "working"}},
            {"type": "tool_use", "part": {"text": "tool output"}},
            {"type": "text", "part": {"text": "Готово"}},
            {"type": "step_finish"},
        ],
    )
    assert (
        tmp_path / "endpoint"
    ).read_text().strip() == f"POST repos/{REPO}/{endpoint}"
    assert json.loads((tmp_path / "payload").read_text()) == {"body": "Готово"}


@pytest.mark.parametrize(
    "messages",
    [
        [],
        [{"type": "text", "part": {"text": "fixture-marker"}}],
        [{"type": "text", "part": {"text": "partial"}}, {"type": "error"}],
    ],
)
def test_no_reply_on_failure_or_credential_echo(workflow, tmp_path, messages):
    result = workflow("reply", messages=messages, check=False)
    assert result.returncode != 0
    assert not (tmp_path / "endpoint").exists()
    assert "fixture-marker" not in result.stderr
