import os
import subprocess
from pathlib import Path

import pytest

CHECK_SECRETS = Path(__file__).resolve().parents[1] / "scripts" / "check-secrets.sh"


def test_force_push_scans_only_commits_introduced_by_the_push(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")

    def git(cwd, *args):
        return subprocess.check_output(
            ["git", *args], cwd=cwd, text=True, timeout=30
        ).strip()

    def commit(message):
        git(
            publisher,
            "-c",
            "user.name=Project Checks",
            "-c",
            "user.email=checks@example.invalid",
            "commit",
            "--allow-empty",
            "-m",
            message,
        )
        return git(publisher, "rev-parse", "HEAD")

    origin = tmp_path / "origin.git"
    publisher = tmp_path / "publisher"
    runner = tmp_path / "runner"
    git(tmp_path, "init", "--bare", "-b", "main", origin)
    git(tmp_path, "clone", origin.as_uri(), publisher)
    common = commit("shared history")
    before = commit("previous tip")
    git(publisher, "push", "origin", "HEAD:main")
    git(publisher, "switch", "--detach", common)
    after = commit("replacement tip")
    git(publisher, "push", "--force", "origin", "HEAD:main")

    # File transport transfers reachable history like a fresh CI checkout.
    git(tmp_path, "clone", origin.as_uri(), runner)
    missing = subprocess.run(["git", "cat-file", "-e", before], cwd=runner, timeout=30)
    assert missing.returncode != 0

    betterleaks = tmp_path / "betterleaks"
    betterleaks.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
    betterleaks.chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path), os.environ["PATH"]]))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("CHECK_BASE", before)
    monkeypatch.setenv("CHECK_HEAD", after)

    def scan():
        return subprocess.check_output(
            ["sh", CHECK_SECRETS], cwd=runner, text=True, timeout=30
        ).splitlines()

    log_opts = f"--log-opts=--diff-merges=first-parent {before}..{after}"
    assert log_opts in scan()
    assert git(runner, "rev-list", f"{before}..{after}").splitlines() == [after]

    monkeypatch.setenv("CHECK_BASE", commit("unpublished tip"))
    with pytest.raises(subprocess.CalledProcessError):
        scan()

    monkeypatch.setenv("CHECK_BASE", before)
    git(runner, "remote", "remove", "origin")
    assert log_opts in scan()
