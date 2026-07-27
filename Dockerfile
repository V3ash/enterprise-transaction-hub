FROM python:3.12.13-slim-bookworm@sha256:8a7e7cc04fd3e2bd787f7f24e22d5d119aa590d429b50c95dfe12b3abe52f48b AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
COPY services/query-api/requirements.lock ./requirements.lock
RUN python -m pip wheel \
    --require-hashes \
    --wheel-dir /wheels \
    --requirement requirements.lock

FROM python:3.12.13-slim-bookworm@sha256:8a7e7cc04fd3e2bd787f7f24e22d5d119aa590d429b50c95dfe12b3abe52f48b AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    QUERY_API_HOST=0.0.0.0 \
    QUERY_API_PORT=8080 \
    QUERY_API_DATABASE_URL=sqlite:////app/data/query-api.db

RUN groupadd --system --gid 10001 app && \
    useradd --system --uid 10001 --gid app --home-dir /app app && \
    mkdir -p /app/data && chown -R app:app /app

COPY --from=builder /wheels /wheels
COPY services/query-api/requirements.lock /requirements.lock
RUN python -m pip install \
    --no-cache-dir \
    --no-index \
    --find-links=/wheels \
    --require-hashes \
    --requirement /requirements.lock && \
    rm -rf /wheels /requirements.lock

WORKDIR /app
COPY --chown=app:app services/query-api/src ./src
COPY --chown=app:app services/query-api/alembic.ini ./
COPY --chown=app:app services/query-api/migrations ./migrations

USER 10001:10001
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/ready', timeout=2)"]

CMD ["python", "-m", "transaction_query_api"]
