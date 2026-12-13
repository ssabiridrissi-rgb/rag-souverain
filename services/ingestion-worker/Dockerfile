# Contexte de build = racine du dépôt (pour accéder à libs/ragcore)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY services/ingestion-worker/requirements.txt .
RUN pip install -r requirements.txt

COPY libs/ragcore /tmp/ragcore
RUN pip install /tmp/ragcore && rm -rf /tmp/ragcore

COPY services/ingestion-worker/worker ./worker

RUN useradd --create-home --uid 10001 worker
USER worker

# Le worker touche ce fichier à chaque tour de boucle : s'il a plus de 60 s, il est bloqué.
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import os,time,sys; sys.exit(0 if time.time()-os.path.getmtime('/tmp/worker-heartbeat')<60 else 1)"

CMD ["python", "-m", "worker.main"]
