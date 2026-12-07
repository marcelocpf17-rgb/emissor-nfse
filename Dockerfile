# Pacote do app para a nuvem: compila as telas e roda o servidor Python.
FROM node:22-slim AS telas
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    NFSE_BANCO=sqlite:////data/emissor.db \
    NFSE_PASTA_ARQUIVOS=/data/arquivos
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./
COPY --from=telas /app/frontend/dist /app/frontend/dist
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*"]
