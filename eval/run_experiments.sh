#!/usr/bin/env bash
# Lance les expériences de l'évaluation, l'une après l'autre, sans toucher au code.
#
# Prérequis : la pile Docker tourne (deploy/compose) et le corpus est chargé.
# Usage, depuis la racine du dépôt :
#   bash eval/run_experiments.sh                 # tout (environ 5 h : à lancer le soir)
#   bash eval/run_experiments.sh base dense      # seulement certaines expériences
# Expériences : reindex seuil base dense sans-norm chunk-1000 chunk-1500
# (reindex : réindexe avec la configuration de référence, utile après un changement de .env)
# Les résultats s'ajoutent à eval/results/summary.md ; la configuration d'origine est remise à la fin.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COMPOSE_DIR="$ROOT/deploy/compose"
ENV_FILE="$COMPOSE_DIR/.env"
KEY="${KEY:-dev-admin-key}"
QDRANT="${QDRANT:-http://localhost:6333}"
[ $# -eq 0 ] && set -- reindex seuil base dense sans-norm chunk-1000 chunk-1500

log() { printf '\n=== %s — %s\n' "$(date +%H:%M:%S)" "$*"; }
compose() { (cd "$COMPOSE_DIR" && docker compose "$@"); }

# set_env KEY VALUE : écrit (ou ajoute) KEY=VALUE dans deploy/compose/.env
set_env() {
  python3 - "$ENV_FILE" "$1" "$2" <<'PY'
import re, sys
path, key, value = sys.argv[1:]
text = open(path, encoding="utf-8").read()
line = f"{key}={value}"
if re.search(rf"^{key}=.*$", text, flags=re.M):
    text = re.sub(rf"^{key}=.*$", line, text, flags=re.M)
else:
    text = text.rstrip("\n") + "\n" + line + "\n"
open(path, "w", encoding="utf-8").write(text)
PY
}

# Applique la configuration à l'API (sans réindexer).
restart_api() {
  compose up -d --force-recreate api >/dev/null
  for _ in $(seq 1 60); do
    curl -sf http://localhost:8000/health >/dev/null 2>&1 && return 0
    sleep 2
  done
  echo "L'API ne répond pas après 2 minutes." >&2; exit 1
}

# Vide Qdrant et réindexe tout le corpus avec la configuration courante du .env.
reindex() {
  log "Réindexation (CHUNK_SIZE=$(grep '^CHUNK_SIZE=' "$ENV_FILE" | cut -d= -f2), ARABIC_NORMALIZE=$(grep '^ARABIC_NORMALIZE=' "$ENV_FILE" | cut -d= -f2 || echo 1))"
  curl -sf -X DELETE "$QDRANT/collections/chunks" >/dev/null || true
  local since; since="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  compose up -d --force-recreate ingestion-worker >/dev/null
  # le worker recrée la collection, réindexe les 24 documents, puis écrit "Listening for events"
  for _ in $(seq 1 360); do
    if compose logs --since "$since" ingestion-worker 2>/dev/null | grep -q "Listening for events"; then
      local points
      points="$(curl -sf "$QDRANT/collections/chunks" | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["points_count"])')"
      log "Index prêt : $points passages"
      restart_api
      return 0
    fi
    sleep 10
  done
  echo "Réindexation trop longue (plus d'une heure) : voir docker compose logs ingestion-worker" >&2; exit 1
}

# Configuration de référence du projet (choisie au vu des premières expériences)
baseline() {
  set_env RETRIEVAL_MODE hybrid
  set_env ARABIC_NORMALIZE 1
  set_env CHUNK_SIZE 500
  set_env CHUNK_OVERLAP 75
  set_env SCORE_THRESHOLD 0.55
}

run() { log "Évaluation : $1"; python3 "$ROOT/eval/run_eval.py" --key "$KEY" --label "$@"; }

cp "$ENV_FILE" "$ENV_FILE.avant-experiences"
trap 'log "Interrompu : la configuration d origine est dans deploy/compose/.env.avant-experiences"' ERR
baseline
restart_api

for exp in "$@"; do
  case "$exp" in
    reindex)    reindex ;;
    seuil)      log "Calibrage du seuil"; python3 "$ROOT/eval/calibrate_threshold.py" ;;
    base)       run reference-500 --judge ;;
    dense)      set_env RETRIEVAL_MODE dense; restart_api; run dense-500; set_env RETRIEVAL_MODE hybrid; restart_api ;;
    sans-norm)  set_env ARABIC_NORMALIZE 0; reindex; run reference-500-sans-normalisation; set_env ARABIC_NORMALIZE 1; reindex ;;
    chunk-1000) set_env CHUNK_SIZE 1000; set_env CHUNK_OVERLAP 150; reindex; run hybride-1000 ;;
    chunk-1500) set_env CHUNK_SIZE 1500; set_env CHUNK_OVERLAP 225; reindex; run hybride-1500 ;;
    *) echo "Expérience inconnue : $exp" >&2; exit 1 ;;
  esac
done

# Retour à la configuration de référence (réindexation seulement si la taille des segments a changé).
if [ "$(grep '^CHUNK_SIZE=' "$ENV_FILE" | cut -d= -f2)" != "500" ]; then baseline; reindex; else baseline; restart_api; fi
log "Terminé. Résultats : eval/results/summary.md (et eval/results/seuil.md)"
cat "$ROOT/eval/results/summary.md"
