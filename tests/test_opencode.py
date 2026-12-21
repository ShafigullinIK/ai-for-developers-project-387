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
elif [ "$3" = "--paginate" ]; then
    test "$4" = "--slurp"
    case "$2" in
        "repos/owner/calendar/actions/workflows/opencode.yml/runs?per_page=100")
            cat runs.json ;;
        "repos/owner/calendar/actions/runs/"*"/jobs?filter=all&per_page=100")
            id=${2%/jobs*}
            cat "${id##*/}.json" ;;
        *) exit 1 ;;
    esac
else
    test "$2" = "repos/owner/calendar/pulls/42"
    echo "$HEAD_REPO"
fi
"""
    )
    gh.chmod(0o755)
    payload = tmp_path / "event.json"

    def run(operation, *, head="", messages=(), check=True, **env):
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
                "GITHUB_RUN_ID": "50",
                "GITHUB_RUN_ATTEMPT": "1",
                "GITHUB_SERVER_URL": "https://github.com",
                **env,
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


def history(path, *runs):
    pages = []
    for run_id, pr, attempts in runs:
        run = {"id": run_id, "display_title": f"OpenCode #{pr}"}
        pages.append({"total_count": len(runs), "workflow_runs": [run]})
        jobs = [
            {"name": "agent", "run_attempt": attempt, "conclusion": status}
            for attempt, status in enumerate(attempts, 1)
        ]
        (path / f"{run_id}.json").write_text(
            json.dumps([{"total_count": len(jobs), "jobs": jobs}])
        )
    (path / "runs.json").write_text(json.dumps(pages))


@pytest.mark.parametrize("inline", [False, True])
def test_both_comment_types_share_two_attempts(event, tmp_path, workflow, inline):
    if inline:
        event["pull_request"] = event.pop("issue")
    else:
        event["issue"]["pull_request"] = {}
    other = (60, 43, ["success", "success"])
    skipped = (20, 42, ["skipped"])
    current = (50, 42, [None])
    history(tmp_path, current, other, skipped)
    assert workflow("budget").stdout.strip() == "attempt=1"
    second = (40, 42, ["cancelled"])
    history(tmp_path, current, other, skipped, second)
    assert workflow("budget").stdout.strip() == "attempt=2"
    history(tmp_path, current, other, skipped, second, (30, 42, ["timed_out"]))
    blocked = workflow("budget", check=False)
    assert blocked.returncode and blocked.stdout.strip() == "reason=limit_exhausted"


def test_rerun_of_an_older_run_consumes_another_attempt(event, tmp_path, workflow):
    event["issue"]["pull_request"] = {}
    history(tmp_path, (50, 42, ["failure", None]))
    assert workflow("budget", GITHUB_RUN_ATTEMPT="2").stdout.strip() == "attempt=2"
    history(tmp_path, (51, 42, ["success"]), (50, 42, ["failure", None]))
    blocked = workflow("budget", GITHUB_RUN_ATTEMPT="2", check=False)
    assert blocked.returncode and "limit_exhausted" in blocked.stdout


def test_issue_needs_no_budget_but_pr_requires_complete_history(
    event, tmp_path, workflow
):
    assert not workflow("budget").stdout
    event["issue"]["pull_request"] = {}
    assert workflow("budget", check=False).returncode
    history(tmp_path, (40, 42, ["success"]))
    assert workflow("budget", check=False).returncode
    (tmp_path / "runs.json").write_text('[{"total_count": 2, "workflow_runs": []}]')
    assert workflow("budget", check=False).returncode


@pytest.mark.parametrize(
    ("status", "reason"), [(124, "timeout"), (1, "agent_failed"), (127, "infra")]
)
def test_failed_agent_reports_reason_sha_and_attempt_link(
    tmp_path, event, workflow, status, reason
):
    event["issue"]["pull_request"] = {}
    timer = tmp_path / "timeout"
    timer.write_text(f"#!/bin/sh\nexit {status}\n")
    timer.chmod(0o755)
    failed = workflow(
        "run",
        OPENCODE_API_KEY="test-model",
        AGENT_GITHUB_TOKEN="test-personal",
        check=False,
    )
    assert failed.returncode and failed.stdout.strip() == f"reason={reason}"
    assert not (tmp_path / "endpoint").exists()
    workflow("report", head="a" * 40, REASON=reason)
    body = json.loads((tmp_path / "payload").read_text())["body"]
    assert reason in body and "нужен человек" in body and "a" * 40 in body
    assert "https://github.com/owner/calendar/actions/runs/50/attempts/1" in body


def test_missing_key_is_infra_before_cli(tmp_path, workflow):
    result = workflow("run", check=False)
    assert result.returncode and "reason=infra" in result.stdout


def test_exhausted_inline_request_gets_report_without_model_key(
    tmp_path, event, workflow
):
    event["pull_request"] = event.pop("issue")
    workflow("report", head="b" * 40, REASON="limit_exhausted")
    body = json.loads((tmp_path / "payload").read_text())["body"]
    assert "limit_exhausted" in body and "b" * 40 in body
    assert (tmp_path / "endpoint").read_text().endswith("/comments/9/replies\n")


def test_agent_passes_inline_context_and_posts_only_final_answer(
    event, tmp_path, workflow
):
    event["pull_request"] = event.pop("issue")
    event["comment"]["body"] = "/oc Исправь эту строку"
    timer = tmp_path / "timeout"
    timer.write_text(
        """#!/bin/sh
set -eu
test "$1 $2 $3 $4" = "--kill-after=10s 15m opencode run"
printf '%s' "$*" > request
echo '{"type":"text","part":{"text":"Начинаю"}}'
echo '{"type":"text","part":{"text":"Готово"}}'
"""
    )
    timer.chmod(0o755)
    workflow("run", OPENCODE_API_KEY="test-model", AGENT_GITHUB_TOKEN="test-personal")
    prompt = (tmp_path / "request").read_text()
    assert f"gh api repos/{REPO}/pulls/comments/9" in prompt
    assert "git push origin HEAD" in prompt and prompt.endswith("Исправь эту строку")
    assert json.loads((tmp_path / "payload").read_text()) == {"body": "Готово"}
    assert (tmp_path / "endpoint").read_text().endswith("/comments/9/replies\n")
