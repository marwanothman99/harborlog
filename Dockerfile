FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MOORWISE_DB=/data/moorwise.db

WORKDIR /app
RUN pip install --no-cache-dir uv==0.5.11
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN uv sync --locked --no-dev \
    && useradd --create-home moorwise \
    && mkdir -p /data \
    && chown -R moorwise:moorwise /app /data

USER moorwise
VOLUME ["/data"]
HEALTHCHECK --interval=60s --timeout=10s \
    CMD /app/.venv/bin/moorwise doctor || exit 1
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["--help"]
