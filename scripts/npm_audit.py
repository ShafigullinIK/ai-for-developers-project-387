"""Plan and publish weekly npm audits. Only 'validate' receives model output."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from npm_report import findings
from opencode import last_text

TMP = Path(os.environ["RUNNER_TEMP"])
REPORT = TMP / "npm-audit.json"
INPUT = TMP / "npm-input.json"
ANSWER = TMP / "npm-answer.json"
TRAINING = os.getenv("TRAINING") == "true"
PREFIX = "[Учебная] " if TRAINING else ""
JOURNAL = PREFIX + "Журнал аудита npm · Календарь звонков"
NOTICE = "Учебный пример. Дефект приложения не подтверждён.\n\n" if TRAINING else ""


def training_report():
    return {
        "training": True,
        "findings": {
            "DEMO-NPM-001": {
                "package": "demo-calendar-tool",
                "title": "Учебный пример устаревшей зависимости для сборки",
                "versions": ["1.0.0"],
                "severity": "учебная",
                "dev_only": True,
            }
        },
    }


def github(suffix, *args, payload=None):
    path = f"repos/{os.environ['GITHUB_REPOSITORY']}/issues{suffix}"
    result = subprocess.check_output(
        ["gh", "api", path, *args],
        input=json.dumps(payload) if payload is not None else None,
        text=True,
    )
    return json.loads(result)


def inventory(entries):
    """List all issues, including closed ones. Never pass issue text to the model."""
    pages = github("?state=all&per_page=100", "--paginate", "--slurp")
    if not pages or not all(isinstance(page, list) for page in pages):
        raise SystemExit("Could not read the list of issues")
    journal = None
    known = {}
    for page in pages:
        for issue in page:
            if "pull_request" in issue:
                continue
            title = issue["title"]
            body = issue.get("body") or ""
            if issue["user"]["login"] == "github-actions[bot]" and body.startswith(
                "<!-- npm-audit-journal:"
            ):
                if title == JOURNAL:
                    journal = issue
                continue
            for key in entries:
                if re.search(rf"\b{re.escape(key)}\b", title + "\n" + body, re.I):
                    known[key] = issue["number"]
    return journal, known


def run_links():
    env = os.environ
    root = f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}"
    run = f"{root}/actions/runs/{env['GITHUB_RUN_ID']}"
    run += f"/attempts/{env['GITHUB_RUN_ATTEMPT']}"
    return (
        f"[Запуск]({run}) · [Исходный отчёт]({env['REPORT_URL']}) · "
        f"[package-lock.json]({root}/blob/{env['GITHUB_SHA']}/package-lock.json)"
    )


def summary(text):
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as out:
        print(f"## {JOURNAL}\n\n{NOTICE}{text}\n\n{run_links()}", file=out)


def marker(entries):
    # Ignore runner timestamps, issue numbers and npm's dependency ordering.
    data = json.dumps(entries, sort_keys=True).encode()
    return f"<!-- npm-audit-journal:{hashlib.sha256(data).hexdigest()} -->"


def plan():
    try:
        report = json.loads(REPORT.read_text())
        if TRAINING:
            if report != training_report():
                raise ValueError("Unexpected training report")
            entries = report["findings"]
        else:
            lock = json.loads(Path("package-lock.json").read_text())
            entries = findings(report, lock, int(os.environ["NPM_STATUS"]))
    except ValueError as error:
        summary("Нет достоверных данных. Состояние зависимостей неизвестно.")
        raise SystemExit("Invalid npm audit report") from error

    journal, known = inventory(entries)
    if (
        journal
        and journal["body"].startswith(marker(entries))
        and known.keys() == entries.keys()
    ):
        summary(
            f"Изменений нет. [Последний вывод агента]({journal['html_url']}). "
            "Повторный вызов OpenCode и публикация пропущены."
        )
        return
    data = {"training": TRAINING, "findings": entries, "existing": known}
    INPUT.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True))
    print("changed=true")


def validate():
    """Reject incomplete output before any issue is created."""
    data = json.loads(INPUT.read_text())
    text = last_text(sys.stdin)
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    answer = json.loads(text)
    new = data["findings"].keys() - data["existing"].keys()
    if not isinstance(answer["issues"], dict) or answer["issues"].keys() != new:
        raise SystemExit("OpenCode returned unexpected advisory IDs")
    fields = [answer["summary"]]
    for note in answer["issues"].values():
        fields.extend([note["problem"], note["action"]])
    for field in fields:
        if not isinstance(field, str) or not 0 < len(field.strip()) <= 1000:
            raise SystemExit("Missing or oversized OpenCode text")
        key = os.getenv("OPENCODE_API_KEY")
        if key and key in field:
            raise SystemExit("Refusing to publish a credential")
    ANSWER.write_text(json.dumps(answer))


def save(title, body, *, number=None, labels=None):
    payload = {"title": title, "body": body}
    if labels:
        payload["labels"] = labels
    return github(
        f"/{number}" if number else "",
        "--method",
        "PATCH" if number else "POST",
        "--input",
        "-",
        payload=payload,
    )


def publish():
    entries = json.loads(INPUT.read_text())["findings"]
    answer = json.loads(ANSWER.read_text())
    # Recheck after inference in case someone has filed the issue meanwhile.
    journal, known = inventory(entries)
    missing = entries.keys() - known.keys() - answer["issues"].keys()
    if missing:
        raise SystemExit("Issue removed during analysis. Run the audit again.")
    lines = [marker(entries), NOTICE + answer["summary"]]
    if not entries:
        lines.append("В корневом package-lock.json известных проблем не найдено.")
    for key, item in entries.items():
        package = item["package"]
        versions = ", ".join(item["versions"])
        advisory = f"[{key}]({item['url']})" if "url" in item else key
        scope = " · зависимость разработки" if item["dev_only"] else ""
        detail = f"{advisory} · `{package}` {versions} · {item['severity']}{scope}"
        if key not in known:
            note = answer["issues"][key]
            body = (
                f"{NOTICE}Календарь звонков · {detail}\n\n"
                f"## Проблема\n\n{note['problem']}\n\n"
                f"## Предлагаемое действие\n\n{note['action']}\n\n"
                f"Решение о реализации принимает владелец.\n\n{run_links()}"
            )
            issue = save(
                f"{PREFIX}npm audit · {package} · {key}", body, labels=["needs-triage"]
            )
            known[key] = issue["number"]
        lines.append(f"{detail} → #{known[key]}")
    body = "\n\n".join([*lines, run_links()])
    log = save(JOURNAL, body, number=journal["number"] if journal else None)
    summary(f"{answer['summary']}\n\n[Журнал и задачи]({log['html_url']})")


if __name__ == "__main__":
    match sys.argv[1]:
        case "training":
            print(json.dumps(training_report(), ensure_ascii=False))
        case "plan":
            plan()
        case "validate":
            validate()
        case "publish":
            publish()
        case _:
            raise SystemExit("Unknown audit operation")
