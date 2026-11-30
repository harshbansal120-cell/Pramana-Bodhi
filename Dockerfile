# Build the React application with Node, then copy it into the Python runtime image.
FROM node:22-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PRAMANA_DATA=/var/data
WORKDIR /app
COPY requirements-render.txt ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements-render.txt
COPY backend/ ./backend/
COPY course.yaml ./
COPY --from=frontend-build /app/frontend/dist ./frontend/dist
RUN mkdir -p /var/data
EXPOSE 10000
# The first log line says where to open the app (the landing page, with "Explore the interactive demo").
CMD ["sh", "-c", "echo \"Pramana Bodhi is starting: open http://localhost:${PORT:-10000} (landing page with the interactive demo)\" && uvicorn pramana.api:app --app-dir backend --host 0.0.0.0 --port ${PORT:-10000}"]
