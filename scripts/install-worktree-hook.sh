#!/bin/sh
set -eu

root=$(git rev-parse --show-toplevel)
source_hook="$root/.githooks/pre-commit"
hook=$(git rev-parse --path-format=absolute --git-path hooks/pre-commit)
common_dir=$(git rev-parse --path-format=absolute --git-common-dir)
dispatch='(guard="$(git rev-parse --path-format=absolute --git-common-dir)/call-calendar-pre-commit"; [ ! -f "$guard" ] || "$guard") || exit $?'

is_project_hook() {
    [ -f "$1" ] && [ "$(sed -n '2p' "$1")" = '# call-calendar worktree guard' ]
}

if [ -x "$hook" ] && cmp -s "$source_hook" "$hook"; then
    exit 0
fi

if [ -f "$hook" ] && [ -x "$hook" ] && [ "$(sed -n '2p' "$hook")" = "$dispatch" ]; then
    # This opt-in guard is shared by all worktrees, including older revisions.
    destination="$common_dir/call-calendar-pre-commit"
else
    destination="$hook"
    if git config --get core.hooksPath >/dev/null || [ -L "$hook" ] || {
        [ -e "$hook" ] && ! is_project_hook "$hook"
    }; then
        printf '%s\n' "Подключите проверку вручную в $hook." \
            'Вставьте эту строку сразу после shebang shell-хука и дайте хуку право на исполнение:' \
            "$dispatch" >&2
        exit 1
    fi
fi

if [ -x "$destination" ] && cmp -s "$source_hook" "$destination"; then
    exit 0
fi
if [ -L "$destination" ] || { [ -e "$destination" ] && ! is_project_hook "$destination"; }; then
    printf 'Путь для проектного хука занят: %s\n' "$destination" >&2
    exit 1
fi
mkdir -p "$(dirname "$destination")"
pending=$(mktemp "$destination.XXXXXX")
trap 'rm -f "$pending"' EXIT
cp "$source_hook" "$pending"
chmod +x "$pending"
mv "$pending" "$destination"
