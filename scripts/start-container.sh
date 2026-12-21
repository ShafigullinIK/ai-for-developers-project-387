#!/bin/bash
set -euo pipefail

stop_children() {
    if [[ -n ${app_pid:-} ]]; then
        kill -TERM "$app_pid" 2>/dev/null || true
        wait "$app_pid" || true
    fi
    if [[ -n ${postgres_pid:-} ]]; then
        if [[ ${postgres_ready:-0} == 1 ]]; then
            kill -INT "$postgres_pid" 2>/dev/null || true
        else
            # Signal the initialization shell and any command it is waiting for.
            kill -TERM -- "-$postgres_pid" 2>/dev/null || kill -TERM "$postgres_pid" 2>/dev/null || true
        fi
        wait "$postgres_pid" || true
    fi
}

trap stop_children EXIT
trap 'exit 0' TERM INT

if [[ -z ${DATABASE_URL:-} && -z ${POSTGRES_HOST:-} ]]; then
    export DJANGO_SECRET_KEY=${DJANGO_SECRET_KEY:-$(python -c 'from secrets import token_urlsafe; print(token_urlsafe(48))')}
    export POSTGRES_HOST="$PWD/.postgres"
    database_port=${POSTGRES_PORT:-5432}
    setsid sh scripts/start-postgres.sh "$database_port" "" "$POSTGRES_HOST" &
    postgres_pid=$!

    deadline=$((SECONDS + 30))
    until pg_isready --host="$POSTGRES_HOST" --port="$database_port" --quiet; do
        if (( SECONDS >= deadline )) || ! kill -0 "$postgres_pid" 2>/dev/null; then
            echo "Embedded PostgreSQL failed to start." >&2
            exit 1
        fi
        sleep 0.2
    done
    postgres_ready=1
fi

python manage.py migrate --noinput &
app_pid=$!
wait "$app_pid"
unset app_pid

set -- gunicorn --bind "0.0.0.0:${PORT:-8000}" call_calendar.wsgi:application
if [[ -z ${postgres_pid:-} ]]; then
    exec "$@"
fi
"$@" &
app_pid=$!
wait -n "$postgres_pid" "$app_pid"
