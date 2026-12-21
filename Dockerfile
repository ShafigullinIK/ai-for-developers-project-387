FROM --platform=$BUILDPLATFORM node:26.13.1-trixie-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5 AS frontend
ARG BUILDARCH
ENV CI=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl xz-utils \
    && rm -rf /var/lib/apt/lists/* \
    && case "$BUILDARCH" in \
        amd64) heavy_arch=x86_64; heavy_sha=93929e20003a47b77a9c3bdd29a57cbeff85a90af536db8fbd8a1ae63e5cc0ca ;; \
        arm64) heavy_arch=aarch64; heavy_sha=8e71812229f2269dd7bacedf27a384a1dc16cfd2d29db5063f523c09a15117b9 ;; \
        *) echo "Unsupported build architecture: $BUILDARCH" >&2; exit 1 ;; \
    esac \
    && curl --fail --silent --show-error --location \
        "https://github.com/mokevnin/heavy/releases/download/v0.1.2/heavy-$heavy_arch-unknown-linux-gnu.tar.xz" \
        --output /tmp/heavy.tar.xz \
    && printf '%s  /tmp/heavy.tar.xz\n' "$heavy_sha" | sha256sum --check \
    && tar --extract --xz --file=/tmp/heavy.tar.xz --directory=/usr/local/bin \
        --strip-components=1 --wildcards '*/heavy' \
    && rm /tmp/heavy.tar.xz

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY api/ api/
COPY frontend/ frontend/
COPY openapi-ts.config.ts tsconfig.json vite.config.ts ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM python:3.14.3-slim-trixie@sha256:5e59aae31ff0e87511226be8e2b94d78c58f05216efda3b07dbbed938ec8583b AS python-base

FROM python-base AS dependencies
WORKDIR /app
COPY --from=uv /uv /bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

FROM python-base
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-common \
    && printf '\ncreate_main_cluster = false\n' >> /etc/postgresql-common/createcluster.conf \
    && apt-get install -y --no-install-recommends postgresql-17 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --user-group call-calendar \
    && install -d -o call-calendar -g call-calendar /app/.postgres

ENV PATH="/app/.venv/bin:/usr/lib/postgresql/17/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SERVE_STATIC=1 \
    WEB_CONCURRENCY=2
COPY --from=dependencies /app/.venv .venv/
COPY --from=frontend /app/build/static/ build/static/
COPY call_calendar/ call_calendar/
COPY templates/ templates/
COPY scripts/start-container.sh scripts/start-postgres.sh scripts/
COPY manage.py ./
RUN DJANGO_DEBUG=1 python manage.py collectstatic --noinput

USER call-calendar
CMD ["bash", "scripts/start-container.sh"]
