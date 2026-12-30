# syntax=docker/dockerfile:1

# ---- 1. 前端 ----
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund --cache /tmp/npm && rm -rf /tmp/npm
COPY frontend/ ./
RUN npm run build

# ---- 2. Python 依赖 ----
FROM python:3.12-slim-bookworm AS deps
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --no-compile --prefix=/install -r /tmp/requirements.txt

# ---- 3. 运行镜像 ----
FROM python:3.12-slim-bookworm
LABEL org.opencontainers.image.title="douyin-downloader-docker" \
      org.opencontainers.image.source="https://github.com/Lance-He/Douyin-Downloader-Docker" \
      org.opencontainers.image.version="1.1.0" \
      org.opencontainers.image.licenses="GPL-3.0-only" \
      org.opencontainers.image.description="抖音博主订阅下载器，基于 DouK-Downloader（https://github.com/JoeanAmier/TikTokDownloader，提交 c2028c7）二次开发"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONIOENCODING=utf-8 \
    LANG=C.UTF-8 \
    TZ=Asia/Shanghai \
    PUID=1000 \
    PGID=1000 \
    PORT=5555 \
    DATA_DIR=/data \
    DOWNLOAD_DIR=/downloads \
    STATIC_DIR=/app/web \
    UPSTREAM_DIR=/app/TikTokDownloader

COPY --from=deps /install /usr/local
COPY TikTokDownloader/src /app/TikTokDownloader/src
COPY TikTokDownloader/locale /app/TikTokDownloader/locale
COPY TikTokDownloader/license /app/TikTokDownloader/license
COPY backend/app /app/backend/app
COPY --from=web /web/dist /app/web
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/entrypoint.sh

# 上游导入时会 mkdir Volume，运行用户对 /app 没有写权限，所以预先建好
RUN mkdir -p /app/TikTokDownloader/Volume /data /downloads \
    && python -m compileall -q /app/backend/app /app/TikTokDownloader/src /usr/local/lib/python3.12/site-packages

WORKDIR /app/backend
EXPOSE 5555
VOLUME ["/data", "/downloads"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import os,urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT','5555')}/api/v1/health\", timeout=4).read()"]

ENTRYPOINT ["entrypoint.sh"]
