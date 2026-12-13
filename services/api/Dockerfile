# Image de l'API. Contexte de build = racine du dépôt (pour accéder à libs/ragcore) :
#   docker build -f services/api/Dockerfile .
# Image de base : Python 3.11 en version "slim" (plus légère).
FROM python:3.11-slim

# Pas de fichiers .pyc, logs affichés tout de suite (sans tampon), pas de cache pip,
# et /app dans le chemin Python pour trouver les paquets "app" et "ragcore".
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

# Dossier de travail dans le conteneur.
WORKDIR /app

# Dépendances verrouillées : versions exactes + hashes, wheels seulement
# (aucun script d'installation n'est exécuté). Copiées avant le code pour profiter du cache Docker.
COPY services/api/requirements.lock .
RUN pip install --no-cache-dir --only-binary :all: --require-hashes -r requirements.lock

# Contrats partagés (ragcore) : simples sources Python copiées à côté du service, rien à compiler.
COPY libs/ragcore/src/ragcore ./ragcore

# Le code de l'API.
COPY services/api/app ./app

# On ne tourne pas en root : un utilisateur dédié limite les dégâts en cas de faille.
RUN useradd --create-home --uid 10001 api
USER api

# L'API écoute sur le port 8000. Docker appelle /health toutes les 15 s pour savoir si elle va bien.
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3).status==200 else 1)"

# Démarre le serveur uvicorn ; 0.0.0.0 = accessible depuis l'extérieur du conteneur.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
