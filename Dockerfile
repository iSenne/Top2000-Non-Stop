# Builder: install the pinned wheels into a venv; only the venv reaches the final image.
# The base is pinned by tag and multi-arch index digest, so a re-pushed tag cannot change the build.
FROM python:3.12.16-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS builder

COPY requirements.txt constraints.txt /tmp/
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt -c /tmp/constraints.txt

FROM python:3.12.16-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

# Install FFmpeg for decoding jingles and live NPO Radio 2 Icecast audio
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=10001:10001 app ./app
COPY --chown=10001:10001 jingles ./jingles

# /data holds config.json and logs/, so the root filesystem can be read-only.
RUN mkdir /data && chown 10001:10001 /app /data

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NONSTOP_DATA_DIR=/data
ENV PUBLIC_WEB_MODE=1
ENV PORT=8000
# Event times in the UI and log timestamps follow this; the news logic uses Europe/Amsterdam regardless.
ENV TZ=Europe/Amsterdam
EXPOSE 8000

USER 10001:10001

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
