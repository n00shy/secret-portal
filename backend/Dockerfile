# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements.txt .
RUN /opt/venv/bin/pip install -r requirements.txt

FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/n00shy/secret-portal" \
      org.opencontainers.image.description="Secret Portal backend"
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
# Numeric UID so Kubernetes can verify runAsNonRoot. /app/data holds the SQLite file.
RUN useradd --system --uid 10001 --no-create-home app \
 && mkdir -p /app/data && chown 10001:10001 /app/data
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"
# Behind a reverse proxy set FORWARDED_ALLOW_IPS (uvicorn reads it) to the proxy
# address, so the login rate limiter sees real client IPs. Do not use "*" if the
# container is reachable directly. Migrations run separately:
#   alembic upgrade head
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
