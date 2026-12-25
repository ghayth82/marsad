# نسخة الخادم من «مرصد التحقق»: الواجهة مبنية داخل الصورة، والخادم والعامل من الصورة نفسها.
FROM node:22.12-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12.8-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    MARSAD_HOME=/app MARSAD_MODE=server \
    MARSAD_DATA_DIR=/data MARSAD_BACKUP_DIR=/backups MARSAD_CONFIG_DIR=/config
WORKDIR /app
# أدوات المختبرات: ffmpeg للفيديو والصوت، وTesseract بالعربية لقراءة النص في الصور
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg tesseract-ocr tesseract-ocr-ara \
    && rm -rf /var/lib/apt/lists/*
COPY backend/pyproject.toml backend/requirements.lock backend/
# المكتبات بالإصدارات والبصمات المقفلة (requirements.lock)، ثم البرنامج نفسه دون جلب أي شيء آخر
RUN pip install --no-cache-dir --require-hashes -r backend/requirements.lock
COPY backend/marsad backend/marsad
RUN pip install --no-cache-dir --no-deps ./backend && rm -rf backend/build backend/*.egg-info
COPY --from=web /web/dist frontend/dist
ARG MARSAD_VERSION=dev
ENV MARSAD_VERSION=${MARSAD_VERSION}
RUN useradd --system --uid 10001 marsad && mkdir -p /data /backups /config \
    && chown marsad /data /backups /config
USER marsad
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
# --no-access-log: عنوان الزائر لا يُكتب بجانب رقم متابعة بلاغه (نموذج البلاغات يعد بذلك)؛ الأخطاء تبقى في السجل
CMD ["uvicorn", "marsad.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]
