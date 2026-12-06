# Pinned base image; the runtime has zero third-party dependencies (stdlib only).
FROM python:3.12.8-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src
WORKDIR /app

# Test dependency is pinned and hash-free lockfile-installed only when requested at build time.
COPY requirements.lock ./
ARG WITH_TESTS=0
RUN if [ "$WITH_TESTS" = "1" ]; then pip install --no-cache-dir -r requirements.lock; fi

COPY pyproject.toml ./
COPY src ./src
COPY tests ./tests
COPY data ./data

EXPOSE 8000
# End-to-end: price the sample set + benchmark (~15 s), then serve the UI on :8000.
CMD ["sh", "-c", "python -m yubi_bond evaluate --out /app/out && python -m yubi_bond serve --port 8000"]
