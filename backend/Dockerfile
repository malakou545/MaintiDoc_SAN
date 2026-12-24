# MaintiDoc API — image de production (CPU only)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models/hf \
    OLLAMA_HOST=http://host.docker.internal:11434

WORKDIR /app

# Dépendances système minimales (pas de GPU sur cette machine)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libgl1 libglib2.0-0 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# Torch CPU-only : évite les wheels CUDA (~3 Go inutiles sur machine sans GPU)
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r requirements.txt

COPY maintidoc ./maintidoc
COPY eval ./eval
COPY models ./models
COPY static ./static

# Données persistées via volumes docker-compose (qdrant, mcp, logs)
VOLUME ["/app/data"]
EXPOSE 8000

# Préchargement des modèles HF au démarrage (PRELOAD_MODELS=true dans .env)
CMD ["uvicorn", "maintidoc.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
