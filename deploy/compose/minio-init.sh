#!/bin/sh
# Initialise MinIO : alias, bucket, notifications d'événements vers Redis.
# Idempotent : peut être relancé sans effet de bord.
# Lancé par le service minio-init de docker-compose.yml, une fois MinIO en bonne santé.
# -e : arrêt à la première erreur ; -u : erreur si une variable n'est pas définie.
set -eu

BUCKET="${MINIO_BUCKET:-documents}"
# Identifiant de la cible Redis déclarée côté serveur par les variables MINIO_NOTIFY_REDIS_*_PRIMARY
# (le suffixe "PRIMARY" donne le "PRIMARY" de l'ARN).
ARN="arn:minio:sqs::PRIMARY:redis"

# "local" devient un raccourci vers le serveur MinIO, utilisé par toutes les commandes mc suivantes.
mc alias set local http://minio:9000 "$MINIO_ACCESS_KEY" "$MINIO_SECRET_KEY"

# Crée le bucket s'il n'existe pas encore.
mc mb --ignore-existing "local/$BUCKET"

# On retire puis on remet la règle pour éviter l'erreur "already exists" au redémarrage
# put = dépôt ou remplacement d'un fichier, delete = suppression : le worker indexe ou désindexe.
mc event remove "local/$BUCKET" "$ARN" --event put,delete >/dev/null 2>&1 || true
mc event add "local/$BUCKET" "$ARN" --event put,delete

echo "Bucket '$BUCKET' prêt, événements branchés :"
mc event list "local/$BUCKET"
