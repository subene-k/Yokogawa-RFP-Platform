# API + worker image (same code, different command).
FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

# Document processing tools (Phase 3): Tesseract OCR and headless LibreOffice for legacy .doc/.xls conversion.
# Phase 9: python3-uno (system Python) refreshes the table of contents before an export is written as PDF;
# Liberation fonts are metric-compatible with Arial / Times / Courier used in Word masters (SIL OFL).
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr libreoffice-writer-nogui \
      libreoffice-calc-nogui python3-uno fonts-dejavu-core fonts-liberation2 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
# Pinned runtime dependencies only (dev/test tools live in requirements-dev.lock.txt).
RUN pip install -r requirements.txt && rm requirements.txt

COPY backend/pyproject.toml ./
COPY backend/src ./src
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
RUN pip install --no-deps .

RUN useradd --system --uid 10001 --home /app yrfp && mkdir -p /data/storage && chown -R yrfp /app /data
USER yrfp
EXPOSE 8000
CMD ["uvicorn", "--factory", "yrfp.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
