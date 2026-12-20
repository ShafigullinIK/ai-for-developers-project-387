#!/bin/sh
set -eu

port=$1
host=${2-127.0.0.1}
socket_dir=${3-}
storage_dir="$PWD/.postgres"
data_dir="$storage_dir/data"

if [ ! -d "$data_dir" ]; then
    database=${POSTGRES_DB:-call_calendar}
    username=${POSTGRES_USER:-call_calendar}
    password=${POSTGRES_PASSWORD:-call_calendar}

    mkdir -p "$storage_dir"
    pending_dir=$(mktemp -d "$storage_dir/init.XXXXXX")
    trap 'rm -rf "$pending_dir"' EXIT
    trap 'exit 1' HUP INT TERM

    printf '%s\n' "$password" | initdb -D "$pending_dir" \
        --username="$username" --encoding=UTF8 --auth=scram-sha-256 --pwfile=/dev/stdin
    case "$database" in
        postgres|template0|template1) ;;
        *)
            database_identifier=$(printf '%s' "$database" | sed 's/"/""/g')
            printf 'CREATE DATABASE "%s";\n' "$database_identifier" \
                | postgres --single -j -D "$pending_dir" -c exit_on_error=on postgres
            ;;
    esac
    mv "$pending_dir" "$data_dir"

    trap - EXIT HUP INT TERM
fi

exec postgres -D "$data_dir" -h "$host" -p "$port" -k "$socket_dir" -c lc_messages=C
