FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/backend
COPY backend/requirements.txt backend/requirements-platforms.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-platforms.txt
COPY backend/ .
COPY samples/ /srv/samples/
RUN useradd -r app && chown -R app /srv
USER app
# One worker on purpose: assessments run on threads inside this process.
CMD ["sh", "-c", "alembic upgrade head && python -m scripts.seed && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
