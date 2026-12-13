#!/bin/sh
# Construit nos 4 images avec Docker Compose, puis les charge dans Minikube (tag "local").
# Usage, depuis la racine du dépôt, une fois Minikube démarré : sh deploy/k8s/minikube-images.sh
set -e
# Se place dans deploy/compose, quel que soit le dossier d'où le script est lancé.
cd "$(dirname "$0")/../compose"
# Compose exige un .env pour lire docker-compose.yml : on part de l'exemple s'il manque.
[ -f .env ] || cp ../../.env.example .env
docker compose build ingestion-worker api ui minio

# Compose nomme les images "<projet>-<service>:latest" (MinIO a un nom fixé dans docker-compose.yml) ;
# on leur donne les noms attendus par les manifests.
docker tag rag-souverain-ingestion-worker:latest rag-souverain/ingestion-worker:local
docker tag rag-souverain-api:latest rag-souverain/api:local
docker tag rag-souverain-ui:latest rag-souverain/ui:local
docker tag rag-souverain/minio:RELEASE.2025-04-22T22-12-26Z rag-souverain/minio:local

# Copie chaque image de Docker vers Minikube, qui a son propre stockage d'images.
for image in ingestion-worker api ui minio; do
  echo "Chargement de rag-souverain/$image:local dans Minikube..."
  minikube image load "rag-souverain/$image:local"
done
# Vérification : les 4 images doivent apparaître.
minikube image ls | grep rag-souverain
