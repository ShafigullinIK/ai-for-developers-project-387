#!/bin/sh
set -eu

image=${1:?Usage: sh scripts/smoke-docker.sh IMAGE}
port=${PORT:-18080}
platform=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")
container=$(docker run --platform "$platform" --detach --publish "127.0.0.1::${port}" --env "PORT=$port" "$image")
trap 'status=$?; if [ "$status" -ne 0 ]; then docker logs "$container"; fi; docker rm -f "$container" >/dev/null' EXIT
base_url="http://$(docker port "$container" "$port/tcp")"

health=$(curl --fail --silent --show-error --retry 20 --retry-all-errors \
    --retry-delay 1 --max-time 5 "$base_url/api/health")
test "$health" = '{"status": "ok"}'
printf 'HTTP 200 /api/health %s\n' "$health"

curl --fail --silent --show-error "$base_url/" | grep -Fq '/static/frontend/app.js'
printf 'HTTP 200 /\n'
hexlet_status=$(curl --fail --silent --show-error --header "Host: calendar.test:$port" \
    --output /dev/null --write-out '%{http_code}' "$base_url/")
test "$hexlet_status" = 200
printf 'HTTP 200 / (Host: calendar.test:%s)\n' "$port"
curl --fail --silent --show-error --output /dev/null "$base_url/static/frontend/app.js"
printf 'HTTP 200 /static/frontend/app.js\n'
curl --fail --silent --show-error "$base_url/api/call-types" | grep -Fq '"id": "short"'
printf 'HTTP 200 /api/call-types (short)\n'
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$image"
