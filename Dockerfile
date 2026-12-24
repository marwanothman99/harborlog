FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MOORWISE_DB=/data/harborlog.db

WORKDIR /app
RUN pip install --no-cache-dir uv==0.5.11
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN uv sync --locked --no-dev \
    && useradd --create-home harborlog \
    && mkdir -p /data \
    && chown -R harborlog:harborlog /app /data

USER harborlog
VOLUME ["/data"]
HEALTHCHECK --interval=60s --timeout=10s \
    CMD /app/.venv/bin/harborlog health || exit 1
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["--help"]
