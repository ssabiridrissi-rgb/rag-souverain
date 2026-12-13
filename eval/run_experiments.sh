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
# -e : arrêt à la première erreur ; -u : variable non définie = erreur ;
# -o pipefail : une commande qui échoue au milieu d'un « | » fait échouer toute la ligne.
set -euo pipefail

# Racine du dépôt (le dossier parent de eval/), en chemin absolu.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COMPOSE_DIR="$ROOT/deploy/compose"
ENV_FILE="$COMPOSE_DIR/.env"
# Valeurs modifiables depuis l'extérieur, ex. KEY=ma-cle bash eval/run_experiments.sh
KEY="${KEY:-dev-admin-key}"
QDRANT="${QDRANT:-http://localhost:6333}"
# Sans argument, on remplace la liste des arguments par toutes les expériences.
[[ $# -eq 0 ]] && set -- reindex seuil base dense sans-norm chunk-1000 chunk-1500

# log : affiche un titre horodaté ; compose : lance docker compose depuis deploy/compose.
log() { printf '\n=== %s — %s\n' "$(date +%H:%M:%S)" "$*"; }
compose() { (cd "$COMPOSE_DIR" && docker compose "$@"); }

# set_env KEY VALUE : écrit (ou ajoute) KEY=VALUE dans deploy/compose/.env
# (petit script Python passé par « heredoc » : remplace la ligne si elle existe, sinon l'ajoute)
set_env() {
  local key="$1" value="$2"
  python3 - "$ENV_FILE" "$key" "$value" <<'PY'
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
# --force-recreate : recrée le conteneur pour qu'il relise le .env ; puis attend /health
# (60 essais toutes les 2 s = 2 minutes au maximum).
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
  # Suppression de la collection (|| true : pas d'erreur si elle n'existe pas encore).
  curl -sf -X DELETE "$QDRANT/collections/chunks" >/dev/null || true
  # Heure de départ, pour ne lire que les logs produits après le redémarrage du worker.
  local since; since="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  compose up -d --force-recreate ingestion-worker >/dev/null
  # le worker recrée la collection, réindexe les 24 documents, puis écrit "Listening for events"
  # 360 essais toutes les 10 s = une heure au maximum.
  for _ in $(seq 1 360); do
    if compose logs --since "$since" ingestion-worker 2>/dev/null | grep -q "Listening for events"; then
      # Nombre de passages indexés, lu dans la réponse JSON de Qdrant.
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

# run LABEL [options] : lance une évaluation sous ce nom (les options passent à run_eval.py).
run() {
  local label="$1"
  shift
  log "Évaluation : $label"
  python3 "$ROOT/eval/run_eval.py" --key "$KEY" --label "$label" "$@"
}

# --- Programme principal ---
# Sauvegarde du .env actuel, et message en cas d'erreur pour savoir où le retrouver.
cp "$ENV_FILE" "$ENV_FILE.avant-experiences"
trap 'log "Interrompu : la configuration d origine est dans deploy/compose/.env.avant-experiences"' ERR
baseline
restart_api

# Chaque expérience change un seul réglage par rapport à la référence, l'évalue, puis le remet.
# dense : sans BM25 ; sans-norm : sans normalisation de l'arabe ; chunk-* : segments plus longs.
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
if [[ "$(grep '^CHUNK_SIZE=' "$ENV_FILE" | cut -d= -f2)" != "500" ]]; then baseline; reindex; else baseline; restart_api; fi
log "Terminé. Résultats : eval/results/summary.md (et eval/results/seuil.md)"
cat "$ROOT/eval/results/summary.md"
