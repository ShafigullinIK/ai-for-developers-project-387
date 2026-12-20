import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]


def run(cwd, *command, check=True):
    return subprocess.run(
        command, cwd=cwd, check=check, text=True, stdout=subprocess.PIPE, timeout=30
    )


@pytest.fixture
def primary(tmp_path, monkeypatch):
    for key in tuple(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.delenv("CALL_CALENDAR_WORKTREES_DIR", raising=False)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    run(tmp_path, "git", "config", "--global", "user.name", "Calendar Test")
    run(tmp_path, "git", "config", "--global", "user.email", "test@example.invalid")

    origin = tmp_path / "calendar.git"
    repo = tmp_path / "calendar"
    run(tmp_path, "git", "init", "--bare", "-b", "main", origin)
    run(tmp_path, "git", "clone", origin, repo)
    shutil.copytree(PROJECT / "scripts", repo / "scripts")
    shutil.copytree(PROJECT / ".githooks", repo / ".githooks")
    shutil.copy2(PROJECT / ".gitignore", repo / ".gitignore")
    run(repo, "git", "add", ".")
    run(repo, "git", "commit", "-m", "chore: seed project")
    run(repo, "git", "push", "origin", "main")
    return repo


def open_worktree(repo, number, slug):
    result = run(repo, sys.executable, "scripts/open-worktree.py", str(number), slug)
    return Path(result.stdout.strip())


def service_ports(tree):
    values = dict(
        line.split("=", 1)
        for line in (tree / ".env").read_text().splitlines()
        if line.startswith(("POSTGRES_PORT=", "DJANGO_PORT="))
    )
    return [int(values[key]) for key in ("POSTGRES_PORT", "DJANGO_PORT")]


def test_parallel_worktrees_open_under_primary_at_latest_main(primary, tmp_path):
    upstream = tmp_path / "upstream"
    run(tmp_path, "git", "clone", tmp_path / "calendar.git", upstream)
    run(upstream, "git", "commit", "--allow-empty", "-m", "fix: advance main")
    run(upstream, "git", "push", "origin", "main")
    latest = run(upstream, "git", "rev-parse", "HEAD").stdout

    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(open_worktree, primary, 12, "booking")
        second = pool.submit(open_worktree, primary, 13, "confirmation")
        duplicate = pool.submit(open_worktree, primary, 12, "booking")
        booking, confirmation = first.result(), second.result()

    assert duplicate.result() == booking
    assert booking == primary / ".worktrees" / "issue-12-booking"
    assert confirmation == primary / ".worktrees" / "issue-13-confirmation"
    assert len(set(service_ports(booking) + service_ports(confirmation))) == 4
    for tree in (booking, confirmation):
        assert run(tree, "git", "rev-parse", "HEAD").stdout == latest
    assert run(primary, "git", "status", "--porcelain").stdout == ""


def test_registered_external_worktree_resumes_edits(primary, tmp_path, monkeypatch):
    external = tmp_path / "external"
    monkeypatch.setenv("CALL_CALENDAR_WORKTREES_DIR", str(external))
    booking = open_worktree(primary, 12, "booking")
    assert booking == external / "issue-12-booking" / "calendar"

    monkeypatch.delenv("CALL_CALENDAR_WORKTREES_DIR")
    draft = booking / "draft.txt"
    draft.write_text("unfinished edit")
    env_file = booking / ".env"
    updated_env = env_file.read_text() + "EXAMPLE_SETTING=keep\n"
    env_file.write_text(updated_env)
    env_file.chmod(0o400)
    assert open_worktree(primary, 12, "renamed-task") == booking
    assert draft.read_text() == "unfinished edit"
    assert env_file.read_text() == updated_env
    assert env_file.stat().st_mode & 0o777 == 0o400

    confirmation = open_worktree(booking, 13, "confirmation")
    assert confirmation == primary / ".worktrees" / "issue-13-confirmation"
    assert len(set(service_ports(booking) + service_ports(confirmation))) == 4
    assert run(primary, "git", "status", "--porcelain").stdout == ""


def test_mise_loads_only_the_nested_worktree_config(tmp_path):
    primary = tmp_path / "calendar"
    checkout = primary / ".worktrees" / "issue-12-booking"
    checkout.mkdir(parents=True)
    (primary / "mise.toml").write_text('[env]\nPRIMARY_SETTING = "primary"\n')
    (checkout / "mise.toml").write_text('[env]\nWORKTREE_SETTING = "worktree"\n')
    shutil.copy2(PROJECT / ".worktrees" / ".miserc.toml", checkout.parent)

    result = subprocess.run(
        ["mise", "env", "--json"],
        cwd=checkout,
        env={
            "HOME": str(tmp_path),
            "PATH": os.environ["PATH"],
            "MISE_TRUSTED_CONFIG_PATHS": str(primary),
            "MISE_OFFLINE": "1",
        },
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    settings = json.loads(result.stdout)
    assert settings["WORKTREE_SETTING"] == "worktree"
    assert "PRIMARY_SETTING" not in settings


def test_commit_hook_protects_primary_main_and_detached_head(primary):
    run(primary, "sh", "scripts/install-worktree-hook.sh")
    tree = open_worktree(primary, 21, "booking")
    commit = ("git", "commit", "--allow-empty", "-m", "test: check worktree guard")
    assert run(primary, *commit, check=False).returncode != 0
    run(primary, "git", "switch", "-c", "other-primary")
    assert run(primary, *commit, check=False).returncode != 0
    run(tree, *commit)
    run(tree, "git", "switch", "--detach")
    assert run(tree, *commit, check=False).returncode != 0
    run(tree, "git", "switch", "main")
    assert run(tree, *commit, check=False).returncode != 0
    run(tree, "git", "tag", "main")
    assert run(tree, *commit, check=False).returncode != 0


@pytest.mark.parametrize("hook_location", ["default", "relative", "global"])
def test_existing_hook_requires_explicit_integration(primary, tmp_path, hook_location):
    if hook_location == "relative":
        run(primary, "git", "config", "--local", "core.hooksPath", "team-hooks")
    if hook_location == "global":
        external = tmp_path / "shared hooks"
        run(primary, "git", "config", "--global", "core.hooksPath", external)
    hook = Path(
        run(
            primary,
            "git",
            "rev-parse",
            "--path-format=absolute",
            "--git-path",
            "hooks/pre-commit",
        ).stdout.strip()
    )
    hook.parent.mkdir(exist_ok=True)
    shebang = "#!/bin/sh\n"
    original = 'touch "$(git rev-parse --absolute-git-dir)/foreign-hook-ran"\n'
    hook.write_text(shebang + original)
    hook.chmod(0o755)
    install = ("sh", "scripts/install-worktree-hook.sh")
    refused = subprocess.run(install, cwd=primary, capture_output=True, text=True)
    assert refused.returncode != 0
    assert hook.read_text() == shebang + original
    dispatch = refused.stderr.splitlines()[-1]
    hook.write_text(shebang + dispatch + "\n" + original)
    hook.chmod(0o644)
    assert run(primary, *install, check=False).returncode != 0
    assert not os.access(hook, os.X_OK)
    hook.chmod(0o755)
    run(primary, *install)
    assert hook.read_text() == shebang + dispatch + "\n" + original
    commit = ("git", "commit", "--allow-empty", "-m", "test: run both hooks")
    assert run(primary, *commit, check=False).returncode != 0
    assert not (primary / ".git" / "foreign-hook-ran").exists()

    tree = tmp_path / "another-worktree"
    run(primary, "git", "worktree", "add", "-b", "codex/issue-22-task", tree)
    if hook_location == "relative":
        # Relative hook paths resolve separately in each checkout.
        assert run(tree, *install, check=False).returncode != 0
        target = tree / "team-hooks" / "pre-commit"
        assert not target.exists()
        target.parent.mkdir()
        shutil.copy2(hook, target)
    run(tree, *install)
    run(tree, *commit)
    local_git = Path(run(tree, "git", "rev-parse", "--absolute-git-dir").stdout.strip())
    assert (local_git / "foreign-hook-ran").exists()

    if hook_location == "global":
        other = tmp_path / "independent"
        run(tmp_path, "git", "init", "-b", "main", other)
        run(other, *commit)
