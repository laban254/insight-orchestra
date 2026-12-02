# Backend Dockerfile
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# The release version, injected at build time by publish-images.yml (the build
# arg is the git tag) and surfaced by /health. "dev" for local builds.
ARG VERSION=dev
ENV IO_VERSION=${VERSION}

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create uploads directory and run as an unprivileged user. UID 1000 matches the
# usual first host user, so the bind-mounted ./backend/uploads stays writable; if
# yours differs, `chown -R 1000:1000 backend/uploads` once (or rebuild with
# --build-arg APP_UID=<your uid>).
ARG APP_UID=1000
RUN groupadd --gid ${APP_UID} appuser \
 && useradd --uid ${APP_UID} --gid ${APP_UID} --create-home --shell /usr/sbin/nologin appuser \
 && mkdir -p uploads \
 && chown -R appuser:appuser /app /home/appuser
USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Run the application.
#
# Single worker on purpose. Agent progress is an in-process queue
# (app/agent_progress.py), so with more than one worker the SSE subscriber and
# the pipeline run can land on different processes — the events are then
# published into a queue nobody is reading and the agent timeline never moves.
# Raise this only once that queue is backed by something shared, e.g. Redis.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
