#!/bin/sh
# Crée les deux Secrets attendus par les manifests. Les secrets ne sont jamais versionnés dans Git.
# Usage : sh deploy/k8s/secrets.example.sh   (après : kubectl create namespace rag-souverain)
set -e
NS=rag-souverain
# rag-secrets : identifiants MinIO ; le mot de passe est tiré au hasard (32 caractères hexadécimaux).
# « create --dry-run -o yaml | kubectl apply » : crée le Secret, ou le met à jour s'il existe déjà.
kubectl -n "$NS" create secret generic rag-secrets \
  --from-literal=MINIO_ACCESS_KEY=ragadmin \
  --from-literal=MINIO_SECRET_KEY="$(openssl rand -hex 16)" \
  --dry-run=client -o yaml | kubectl apply -f -
# rag-api-keys : fichier des clés API, monté dans l'API en /config/api_keys.json.
kubectl -n "$NS" create secret generic rag-api-keys \
  --from-file=api_keys.json=deploy/compose/config/api_keys.example.json \
  --dry-run=client -o yaml | kubectl apply -f -
