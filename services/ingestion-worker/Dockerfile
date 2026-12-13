# Image du worker d'ingestion. Contexte de build = racine du dépôt (pour accéder à libs/ragcore) :
#   docker build -f services/ingestion-worker/Dockerfile .
# Image de base : Python 3.11 en version "slim" (plus légère).
FROM python:3.11-slim

# Pas de fichiers .pyc, logs affichés tout de suite (sans tampon), pas de cache pip,
# et /app dans le chemin Python pour trouver les paquets "worker" et "ragcore".
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

# Dossier de travail dans le conteneur.
WORKDIR /app

# Dépendances verrouillées : versions exactes + hashes, wheels seulement
# (aucun script d'installation n'est exécuté). Copiées avant le code pour profiter du cache Docker.
COPY services/ingestion-worker/requirements.lock .
RUN pip install --no-cache-dir --only-binary :all: --require-hashes -r requirements.lock

# Contrats partagés (ragcore) : simples sources Python copiées à côté du service, rien à compiler.
COPY libs/ragcore/src/ragcore ./ragcore

# Le code du worker.
COPY services/ingestion-worker/worker ./worker

# On ne tourne pas en root : un utilisateur dédié limite les dégâts en cas de faille.
RUN useradd --create-home --uid 10001 worker
USER worker

# Le worker touche ce fichier à chaque tour de boucle : s'il a plus de 60 s, il est bloqué.
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import os,time,sys; sys.exit(0 if time.time()-os.path.getmtime(os.path.expanduser('~/.worker-heartbeat'))<60 else 1)"

# Commande lancée au démarrage du conteneur.
CMD ["python", "-m", "worker.main"]
