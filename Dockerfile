FROM node:24-bookworm-slim AS frontend
WORKDIR /ui
COPY presentation/package*.json ./
RUN npm ci --no-fund --no-audit
COPY presentation/ ./
RUN npm run build

FROM python:3.11-slim

WORKDIR /app
ENV MALLOC_ARENA_MAX=2 MALLOC_MMAP_THRESHOLD_=131072
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# libpq bundled with psycopg must use the image CA bundle for verify-full.
ENV PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY alembic.ini ./
COPY persistence/ ./persistence/
COPY business_logic/*.py ./business_logic/
COPY interfaces/*.py ./interfaces/
COPY intelligence/*.py ./intelligence/

COPY --from=frontend /ui/dist ./presentation/dist
USER 10001:10001
CMD ["sh", "-c", "exec python -m uvicorn interfaces.main:create_app --factory --host 0.0.0.0 --port \"${PORT:-8000}\" --no-access-log"]
