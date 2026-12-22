"""Exercise the workflow entry points with a local Issues API and CLI responses."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "npm_audit.py"
SAMPLE = "DEMO-NPM-001"
CLEAN = {
    "auditReportVersion": 2,
    "metadata": {"vulnerabilities": {"total": 0}},
    "vulnerabilities": {},
}
NOTE = {"problem": "Нужна проверка пакета.", "action": "Проверить обновление."}


@pytest.fixture
def audit(tmp_path):
    gh = tmp_path / "gh"
    gh.write_text(
        """#!/usr/bin/env python3
import json
import sys
from pathlib import Path
db = Path("issues.json")
issues = json.loads(db.read_text())
_, api, path, *args = sys.argv
endpoint = "repos/owner/calendar/issues"
assert api == "api"
if args == ["--paginate", "--slurp"]:
    assert path == endpoint + "?state=all&per_page=100"
    print(json.dumps([issues[:1], issues[1:]]))
else:
    method = args[1]
    assert args == ["--method", method, "--input", "-"]
    if method == "POST":
        assert path == endpoint
        issue = dict(number=len(issues)+1, user=dict(login="github-actions[bot]"),
                     html_url="https://github.com/owner/calendar/issues/1")
        issues.append(issue)
    else:
        assert method == "PATCH"
        issue = issues[int(path.split("/")[-1])-1]
    issue.update(json.load(sys.stdin))
    db.write_text(json.dumps(issues))
    print(json.dumps(issue))
"""
    )
    gh.chmod(0o755)
    (tmp_path / "issues.json").write_text("[]")
    (tmp_path / "package-lock.json").write_text('{"packages":{}}')

    def run(command, *, notes=None, check=True, **settings):
        lines = ""
        if command == "validate":
            answer = {"summary": "Итог аудита", "issues": notes or {}}
            lines = json.dumps({"type": "text", "part": {"text": json.dumps(answer)}})
        return subprocess.run(
            [sys.executable, SCRIPT, command],
            cwd=tmp_path,
            env={
                "PATH": f"{tmp_path}{os.pathsep}{Path(sys.executable).parent}",
                "RUNNER_TEMP": str(tmp_path),
                "GITHUB_REPOSITORY": "owner/calendar",
                "GITHUB_SERVER_URL": "https://github.com",
                "GITHUB_RUN_ID": "42",
                "GITHUB_RUN_ATTEMPT": "1",
                "GITHUB_SHA": "a" * 40,
                "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
                "REPORT_URL": "https://example.org/artifact",
                "TRAINING": "true",
                "NPM_STATUS": "0",
                **settings,
            },
            input=lines,
            capture_output=True,
            text=True,
            timeout=10,
            check=check,
        )

    (tmp_path / "npm-audit.json").write_text(run("training").stdout)
    return run


def test_new_finding_creates_one_issue_and_one_journal_then_skips(audit, tmp_path):
    assert audit("plan").stdout.strip() == "changed=true"
    audit("validate", notes={SAMPLE: NOTE})
    audit("publish")
    db = tmp_path / "issues.json"
    before = db.read_text()
    task, journal = json.loads(before)
    assert SAMPLE in task["title"] and "Учебная" in task["title"]
    assert task["labels"] == ["needs-triage"]
    assert NOTE["problem"] in task["body"] and NOTE["action"] in task["body"]
    assert "Итог аудита" in journal["body"] and "#1" in journal["body"]
    for issue in (task, journal):
        assert "Дефект приложения не подтверждён" in issue["body"]
        assert "actions/runs/42/attempts/1" in issue["body"]
        assert "https://example.org/artifact" in issue["body"]
    assert not audit("plan", GITHUB_RUN_ID="43").stdout
    assert "пропущены" in (tmp_path / "summary.md").read_text()
    assert db.read_text() == before


def test_recognizes_existing_closed_issue_but_not_pr(audit, tmp_path):
    db = tmp_path / "issues.json"
    issue = {"number": 20, "title": "Аудит", "body": SAMPLE, "user": {"login": "a"}}
    db.write_text(
        json.dumps(
            [{**issue, "state": "closed"}, {**issue, "number": 21, "pull_request": {}}]
        )
    )
    audit("plan")
    data = json.loads((tmp_path / "npm-input.json").read_text())
    assert data["existing"] == {SAMPLE: 20}
    audit("validate")
    audit("publish")
    assert len(json.loads(db.read_text())) == 3


def test_live_report_updates_same_journal_without_reopening_findings(audit, tmp_path):
    live = {"TRAINING": "false", "NPM_STATUS": "1"}
    advisory_id = "GHSA-1234-abcd-5678"
    path = "node_modules/example"
    entry = {
        "url": f"https://github.com/advisories/{advisory_id}",
        "title": "Example advisory",
        "severity": "moderate",
        "range": "<2",
    }
    report = {
        "auditReportVersion": 2,
        "vulnerabilities": {"example": {"nodes": [path], "via": [entry]}},
        "metadata": {"vulnerabilities": {"total": 1}},
    }
    (tmp_path / "package-lock.json").write_text(
        json.dumps({"packages": {path: {"version": "1.0", "dev": True}}})
    )
    (tmp_path / "npm-audit.json").write_text(json.dumps(report))
    assert audit("plan", **live).stdout.strip() == "changed=true"
    audit("validate", notes={advisory_id: NOTE}, **live)
    audit("publish", **live)
    db = tmp_path / "issues.json"
    task, journal = json.loads(db.read_text())
    assert advisory_id in task["title"] and "Учебная" not in task["title"]
    assert entry["url"] in task["body"] and "зависимость разработки" in task["body"]
    assert not audit("plan", **live).stdout
    (tmp_path / "npm-audit.json").write_text(json.dumps(CLEAN))
    assert audit("plan", TRAINING="false").stdout.strip() == "changed=true"
    audit("validate", TRAINING="false")
    audit("publish", TRAINING="false")
    unchanged, updated = json.loads(db.read_text())
    assert unchanged == task
    assert updated["number"] == journal["number"]
    assert "известных проблем не найдено" in updated["body"]


def test_rechecks_before_writing_and_recovers_after_interruption(audit, tmp_path):
    audit("plan")
    audit("validate", notes={SAMPLE: NOTE})
    task = {"number": 1, "title": SAMPLE, "body": None, "user": {"login": "owner"}}
    db = tmp_path / "issues.json"
    db.write_text(json.dumps([task]))
    audit("publish")
    existing, journal = json.loads(db.read_text())
    assert existing == task
    assert "Журнал" in journal["title"] and "#1" in journal["body"]


def test_clean_report_and_unavailable_registry_are_different(audit, tmp_path):
    report = tmp_path / "npm-audit.json"
    report.write_text(json.dumps(CLEAN))
    assert audit("plan", TRAINING="false").stdout.strip() == "changed=true"
    audit("validate", TRAINING="false")
    audit("publish", TRAINING="false")
    db = tmp_path / "issues.json"
    [journal] = json.loads(db.read_text())
    assert "известных проблем не найдено" in journal["body"]
    assert not audit("plan", TRAINING="false").stdout
    report.write_text('{"error": {"code": "ENOENT"}}')
    assert audit("plan", TRAINING="false", NPM_STATUS="1", check=False).returncode
    assert "Нет достоверных данных" in (tmp_path / "summary.md").read_text()
    assert json.loads(db.read_text()) == [journal]


def test_missing_known_issue_stops_publication(audit, tmp_path):
    db = tmp_path / "issues.json"
    issue = {"number": 1, "title": SAMPLE, "user": {"login": "owner"}}
    db.write_text(json.dumps([issue]))
    audit("plan")
    audit("validate")
    db.write_text("[]")
    assert audit("publish", check=False).returncode
    assert db.read_text() == "[]"


@pytest.mark.parametrize(
    "notes", [{}, {"other": NOTE}, {SAMPLE: {**NOTE, "action": ""}}]
)
def test_invalid_analysis_fails_before_publication(audit, tmp_path, notes):
    audit("plan")
    assert audit("validate", notes=notes, check=False).returncode
    assert not (tmp_path / "npm-answer.json").exists()
    assert (tmp_path / "issues.json").read_text() == "[]"
