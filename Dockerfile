# ============================================================
# Stage 1 — dependency build
# ============================================================
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libffi-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY src/ ./src/
# Install the project and all extras into the build image's site-packages
RUN pip install --upgrade pip && pip install --no-cache-dir "."

# ============================================================
# Stage 2 — runtime
# ============================================================
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 AS runtime

# WeasyPrint requires cairo, pango, and gdk-pixbuf at runtime.
# These are NOT available on Alpine — python:3.11-slim (Debian) is required.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libpangocairo-1.0-0 \
        libcairo2 \
        libgdk-pixbuf-2.0-0 \
        libffi8 \
    && rm -rf /var/lib/apt/lists/*

# Non-root user for least privilege
RUN useradd --create-home --uid 1000 --no-log-init appuser

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages \
                    /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application source and the Alembic migrations (run by a Kubernetes Job
# before each rollout: `alembic upgrade head`).
COPY src/ ./src/
COPY alembic.ini ./
COPY migrations/ ./migrations/

# Numeric UID: Kubernetes can only enforce runAsNonRoot on a numeric user.
USER 1000

# Default command — overridden per service in docker-compose.yml
# --proxy-headers: behind Traefik, take the client IP from X-Forwarded-For so the
# per-IP rate limiter does not see every user as the ingress controller. Only
# Traefik can reach the pods (NetworkPolicy), so its headers are trusted.
CMD ["uvicorn", "ledgercore.api.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
