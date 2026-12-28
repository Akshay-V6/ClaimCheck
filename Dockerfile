FROM node:22-slim AS ui
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY examples /app/examples
COPY frontend ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY backend ./backend
RUN pip install --no-cache-dir ./backend
COPY --from=ui /app/frontend/dist ./ui
ENV CLAIMCHECK_UI=/app/ui CLAIMCHECK_DB=/data/claimcheck.db
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "claimcheck.api:app", "--host", "0.0.0.0", "--port", "8000"]
