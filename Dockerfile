# The whole application in one container, for hosts that give one small free service (docs/DEPLOY.md).
# backend/Dockerfile and frontend/Dockerfile build the two parts separately.
FROM node:24-slim AS web
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
# The proxy target is fixed when Next.js builds. The backend is reachable only from inside this container.
ENV BACKEND_URL=http://127.0.0.1:8000
RUN npm run build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr libstdc++6 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/backend
COPY backend/requirements.txt backend/requirements-platforms.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-platforms.txt
COPY backend/ .
COPY samples/ /srv/samples/
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /app/.next/standalone /srv/web
COPY --from=web /app/.next/static /srv/web/.next/static
RUN python -m compileall -q app scripts migrations && useradd -r app && chown -R app /srv
USER app
CMD ["bash", "scripts/start_all.sh"]
