# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS client
WORKDIR /client
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ .
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 reader && mkdir data && chown reader:reader data
COPY --chown=reader:reader server/ server/
COPY --chown=reader:reader migrations/ migrations/
COPY --chown=reader:reader *.csv ./
COPY --chown=reader:reader --from=client /client/dist web/dist/
USER reader
EXPOSE 3000
CMD ["python","-m","uvicorn","server.api:app","--host","0.0.0.0","--port","3000"]
