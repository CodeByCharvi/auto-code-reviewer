FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git nodejs npm && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/jstools ./jstools
RUN cd jstools && npm ci --omit=dev --no-audit --no-fund && npm cache clean --force
COPY backend/app ./app
COPY backend/static ./static
RUN useradd -m appuser && mkdir -p /app/data && chown -R appuser /app
USER appuser
ENV STATIC_DIR=/app/static UPLOAD_DIR=/app/data/uploads DATABASE_URL=sqlite:////app/data/app.db
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
