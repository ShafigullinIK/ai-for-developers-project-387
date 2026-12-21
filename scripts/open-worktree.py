import argparse
import fcntl
import os
import re
import subprocess
import sys
from pathlib import Path

from worktree_ports import prepare_ports


def git_output(*args):
    return os.fsdecode(subprocess.check_output(["git", *args]))


def registered_worktrees():
    output = git_output("worktree", "list", "--porcelain", "-z")
    trees = {}
    for record in output.rstrip("\0").split("\0\0"):
        fields = {}
        for field in record.split("\0"):
            key, _, value = field.partition(" ")
            fields[key] = value
        trees[Path(fields["worktree"]).resolve()] = fields.get("branch")
    return trees


def issue_branch(prefix, issue):
    refs = git_output("for-each-ref", "--format=%(refname)", prefix).splitlines()
    branches = [
        ref.removeprefix(prefix)
        for ref in refs
        if ref.startswith(f"{prefix}codex/issue-{issue}-")
    ]
    if len(branches) > 1:
        raise SystemExit(f"Несколько веток для issue #{issue}: {', '.join(branches)}")
    return next(iter(branches), None)


def open_worktree(issue, slug):
    trees = registered_worktrees()
    primary = next(iter(trees))
    branch = issue_branch("refs/heads/", issue)
    if branch:
        for path, ref in trees.items():
            if ref == f"refs/heads/{branch}":
                if path == primary or not path.is_dir():
                    raise SystemExit(
                        f"Рабочее дерево ветки {branch} недоступно: {path}"
                    )
                prepare_ports(path, list(trees))
                return path
        options = []
        start = branch
    else:
        subprocess.run(["git", "fetch", "--prune", "origin"], check=True)
        branch = issue_branch("refs/remotes/origin/", issue)
        if branch:
            options = ["--track", "-b", branch]
            start = f"refs/remotes/origin/{branch}"
        else:
            branch = f"codex/issue-{issue}-{slug}"
            options = ["--no-track", "-b", branch]
            start = "refs/remotes/origin/main"

    name = branch.removeprefix("codex/")
    if override := os.environ.get("CALL_CALENDAR_WORKTREES_DIR"):
        target = Path(override).expanduser().resolve() / name / primary.name
    else:
        target = primary / ".worktrees" / name
    if target in trees or target.exists() or target.is_symlink():
        raise SystemExit(f"Путь для нового рабочего дерева уже занят: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "worktree", "add", *options, target, start],
        stdout=sys.stderr,
        check=True,
    )
    prepare_ports(target, [*trees, target])
    return target


def main():
    parser = argparse.ArgumentParser(description="Открыть рабочее дерево задачи GitHub")
    parser.add_argument("issue")
    parser.add_argument("slug")
    args = parser.parse_args()
    if not re.fullmatch(r"[1-9][0-9]*", args.issue):
        parser.error("номер issue должен быть положительным целым числом")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.slug):
        parser.error("slug должен состоять из строчных латинских букв, цифр и дефисов")

    common_dir = git_output("rev-parse", "--path-format=absolute", "--git-common-dir")
    root = Path(git_output("rev-parse", "--show-toplevel").removesuffix("\n"))
    lock_file = Path(common_dir.removesuffix("\n")) / "issue-worktrees.lock"
    with lock_file.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run(
            ["sh", "scripts/install-worktree-hook.sh"],
            cwd=root,
            check=True,
            stdout=sys.stderr,
        )
        print(open_worktree(args.issue, args.slug))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
