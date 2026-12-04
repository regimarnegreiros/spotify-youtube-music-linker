# ==============================================================================
# Estágio 1: Build do Frontend Svelte 5 com Vite
# ==============================================================================
FROM node:24-alpine AS frontend-builder

WORKDIR /app/frontend

COPY frontend/package.json ./
RUN npm install

COPY frontend/ ./
RUN npm run build

# ==============================================================================
# Estágio 2: Runtime do Backend Python FastAPI
# ==============================================================================
FROM python:3.13-slim AS runner

WORKDIR /app

# Instalar dependências de sistema necessárias para compilação C++ (RapidFuzz)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Instalar dependências Python
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# Copiar código do backend
COPY backend/ ./backend/

# Copiar frontend compilado do Estágio 1
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Criar pasta de dados persistentes
RUN mkdir -p /app/data

ENV HOST=0.0.0.0
ENV PORT=8000
ENV DATA_DIR=/app/data

EXPOSE 8000

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
