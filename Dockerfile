# Pinned base image + pinned wheels => reproducible build.
FROM python:3.12.3-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY pyproject.toml ./
COPY src ./src
COPY tests ./tests
COPY data ./data
ENV PYTHONPATH=/app/src

# Default: full end-to-end demo on the bundled sample data (~1 min). Report lands in /app/out.
CMD ["python", "-m", "bondengine", "demo", "--out", "/app/out"]
