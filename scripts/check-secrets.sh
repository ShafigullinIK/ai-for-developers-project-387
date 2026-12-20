#!/bin/sh
set -eu

base=${CHECK_BASE:-}
case "$base" in
  ""|0000000000000000000000000000000000000000)
    # Local runs and new push refs have no event base.
    base=origin/main
    ;;
esac

# A force-push can leave the previous tip outside the checkout's history.
if [ "${GITHUB_EVENT_NAME:-}" = push ] &&
    printf '%s\n' "$base" | grep -Eqx '[0-9a-f]{40}' &&
    ! git cat-file -e "$base^{commit}" 2>/dev/null; then
    git fetch --no-tags --no-recurse-submodules --no-write-fetch-head -- origin "$base"
fi

base=$(git rev-parse --verify --end-of-options "$base^{commit}")
head=$(git rev-parse --verify --end-of-options "${CHECK_HEAD:-HEAD}^{commit}")

exec betterleaks git . --log-opts="--diff-merges=first-parent $base..$head" \
  --ignore-gitleaks-allow --gitleaks-ignore-path /dev/null --redact=100 --verbose
