# API d'interrogation (FastAPI)

Reçoit une question, cherche les passages utiles dans Qdrant, fait rédiger une réponse citée par le
LLM local, ou refuse quand le corpus ne contient pas l'information.

## Endpoints

| Méthode | Chemin | Rôle |
|---------|--------|------|
| `GET` | `/health` | état de l'API, de Qdrant et d'Ollama |
| `POST` | `/ask` | question → réponse citée ou refus (contrat `docs/contrats.md` §4.4) |
| `GET` | `/documents` | documents indexés, limités aux collections de la clé |
| `POST` | `/documents` | dépôt d'un fichier (multipart `file` + `collection`) dans MinIO |
| `DELETE` | `/documents/{collection}/{fichier}` | suppression dans MinIO |

Toutes les routes sauf `/health` demandent l'en-tête `X-API-Key`. Documentation interactive : http://localhost:8000/docs

## Le parcours d'une question (`app/service.py`)

1. **Contrôle d'accès** (`auth.py`) : la clé donne les collections autorisées (`"*"` = toutes),
   intersectées avec celles demandées. Clé absente ou inconnue → 401, aucune collection → 403.
2. **Embedding** de la question avec `bge-m3` (`ollama.py`).
3. **Recherche hybride** (`retrieval.py`) : 20 passages par le sens (vecteur `dense`) + 20 par les mots
   (vecteur `bm25`, encodé avec `ragcore.encode_query`), filtrés sur les collections, fusionnés par
   **Reciprocal Rank Fusion** (score = Σ 1/(60 + rang)). On garde les `top_k` premiers.
4. **Refus n° 1** : si la meilleure similarité cosinus est sous `SCORE_THRESHOLD`, on refuse sans appeler le LLM.
5. **Génération** (`answer.py`) : extraits numérotés [1]…[5] + consigne stricte (n'utiliser que les extraits,
   citer chaque phrase, répondre dans la langue de la question : français, arabe ou anglais).
6. **Refus n° 2** : si le LLM renvoie la phrase de refus, ou une réponse **sans aucune citation**
   (donc non fondée), on renvoie le refus.
7. Les `citations` ne contiennent que les extraits réellement cités, avec fichier, page, extrait et score.

## Réglages (variables d'environnement)

`QDRANT_URL`, `OLLAMA_URL`, `EMBED_MODEL`, `LLM_MODEL`, `TOP_K`, `SCORE_THRESHOLD` (0,55 par défaut, calibré avec `eval/calibrate_threshold.py`
avec l'évaluation), `API_KEYS_FILE`, `MINIO_*`, `MAX_UPLOAD_MB`.

## Lancer et tester

```bash
pip install -r requirements-dev.txt
pytest                              # 19 tests, aucun service nécessaire
uvicorn app.main:app --reload       # http://localhost:8000/docs
```

Les tests tournent sans service : Qdrant en mémoire, Ollama simulé.
