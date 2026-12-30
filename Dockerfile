# syntax=docker/dockerfile:1
FROM python:3.12-slim AS build
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN pip install --no-cache-dir uv && uv sync --locked --no-dev --no-editable
RUN useradd --create-home --uid 10001 leasewright

FROM python:3.12-slim
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LEASEWRIGHT_DB=/data/leasewright.db
COPY --from=build /app/.venv /app/.venv
COPY --from=build /etc/passwd /etc/passwd
COPY --from=build /etc/group /etc/group
RUN mkdir -p /data && chown 10001:10001 /data
USER 10001
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD ["leasewright", "--db", "/data/leasewright.db", "admin", "healthcheck", "--quiet"]
ENTRYPOINT ["leasewright"]
CMD ["--help"]
