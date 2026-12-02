FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM postgres:15-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    DATABASE_MODE=embedded \
    PGDATA=/var/lib/postgresql/15/data \
    STATIC_FILES_DIR=/app/frontend/dist \
    FIXTURES_DIR=/app/docs/contracts/douyin

RUN sed -i 's|http://deb.debian.org/debian|http://mirrors.aliyun.com/debian|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv supervisor ca-certificates ffmpeg fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/venv \
    && ln -s /usr/bin/python3 /usr/local/bin/python \
    && useradd --system --uid 10001 --create-home --home-dir /home/zaozhanggui zaozhanggui
ENV PATH=/opt/venv/bin:$PATH

WORKDIR /app
# The project metadata declares backend/app as the wheel package path.
COPY backend/pyproject.toml /app/pyproject.toml
COPY backend/app /app/backend/app
RUN pip install --no-cache-dir --index-url https://mirrors.aliyun.com/pypi/simple /app
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/alembic /app/backend/alembic
COPY docs/contracts /app/docs/contracts
COPY deploy/modelscope /app/deploy/modelscope
COPY --from=frontend-build /build/frontend/dist /app/frontend/dist
RUN chmod 0755 /app/deploy/modelscope/*.sh

WORKDIR /app/backend
EXPOSE 7860
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s --retries=3 \
  CMD ["python", "/app/deploy/modelscope/healthcheck.py"]
ENTRYPOINT ["/app/deploy/modelscope/entrypoint.sh"]
