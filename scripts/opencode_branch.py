"""Prepare the working branch for an authorized OpenCode comment."""

import json
import os
import subprocess
from pathlib import Path

from opencode import is_pull_request


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    number = (event.get("issue") or event["pull_request"])["number"]
    if not is_pull_request(event):
        run = os.environ["GITHUB_RUN_ID"]
        attempt = os.environ["GITHUB_RUN_ATTEMPT"]
        branch = f"opencode/task-{number}-{run}-{attempt}"
        subprocess.run(["git", "switch", "-c", branch], check=True)
        return

    repo = os.environ["GITHUB_REPOSITORY"]
    pr = json.loads(
        subprocess.check_output(["gh", "api", f"repos/{repo}/pulls/{number}"])
    )
    head = pr["head"]
    branch = head["ref"]
    if (
        pr["state"] != "open"
        or (head["repo"] or {}).get("full_name") != repo
        or branch in ("main", "HEAD")
        or branch.startswith("-")
    ):
        raise SystemExit("Expected an open PR from a branch in this repository")

    remote = f"refs/remotes/origin/{branch}"
    sha = subprocess.check_output(
        ["git", "show-ref", "--verify", "--hash", remote], text=True
    ).strip()
    if sha != head["sha"]:
        raise SystemExit("PR head changed since checkout")
    subprocess.run(["git", "switch", "-c", branch, "--track", remote], check=True)


if __name__ == "__main__":
    main()
