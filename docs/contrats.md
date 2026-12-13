# Contrats et conventions — RAG souverain (Projet 5, Cloud & IA, Pr. Ameksa)

Ce document décrit le projet, l'architecture, les contrats entre services et nos règles de travail.
**On le met à jour dès qu'un contrat change.**

## 1. Le projet en une phrase

Assistant RAG entièrement local qui répond à des questions sur un corpus de documents privés
(FR / AR / EN), avec citation des sources (document + page) et refus explicite quand le corpus
ne contient pas l'information.

### Contrainte non négociable : souveraineté
- **Aucun appel à une API externe** (pas d'OpenAI, Mistral cloud, Cohere, HF Inference, etc.).
- Embeddings, reranking et génération tournent en local (Ollama, modèles téléchargés une fois).
- Les documents ne quittent jamais MinIO / Qdrant / les conteneurs du projet.

## 2. Architecture

```
IHM admin ──► MinIO ──(event)──► Redis ──► ingestion-worker ──► Qdrant
                                                 │                 ▲
                                                 ▼                 │
                                              Ollama ◄──────── API /ask ◄──► IHM chat
                                     (bge-m3 + LLM local)
```

| Service            | Rôle                                                         | Port local |
|--------------------|--------------------------------------------------------------|------------|
| `minio`            | Stockage objet des documents bruts                           | 9000 (API), 9001 (console) |
| `redis`            | File des événements MinIO (notification target `queue`)       | 6379       |
| `ingestion-worker` | Consomme les événements, extrait, découpe, embedde, indexe    | —          |
| `qdrant`           | Base vectorielle (dense + sparse, recherche hybride)          | 6333 (dashboard `/dashboard`) |
| `ollama`           | Embeddings `bge-m3` + LLM de génération                       | 11434      |
| `api`              | FastAPI : `/ask`, `/documents`, `/health`, auth par collection | 8000       |
| `ui`               | React + three.js : chat avec sources, globe 3D, admin des documents | 3000       |

### Ollama sur Mac (important)
Docker sur macOS n'a pas accès au GPU Metal : Ollama conteneurisé = CPU seul, très lent.
- **En dev** : Ollama tourne nativement sur le Mac, les conteneurs l'appellent via
  `OLLAMA_URL=http://host.docker.internal:11434`.
- **En K8s** : Ollama a son Deployment + PVC (modèles), avec un modèle plus petit pour la démo.
- Le code ne doit jamais supposer où tourne Ollama : toujours passer par `OLLAMA_URL`.

## 3. Stack

- Python 3.11, FastAPI, Pydantic v2, `qdrant-client`, `minio`, `redis`, `httpx`
- Extraction : PyMuPDF (PDF, avec numéro de page), python-docx (DOCX), lecture brute (TXT)
- Embeddings denses : `bge-m3` via Ollama (dimension 1024)
- Sparse / BM25 : encodeur maison dans `libs/ragcore` (aucun téléchargement de modèle), IDF calculé par Qdrant
- LLM : `qwen2.5:7b` via Ollama en dev (configurable)
- Reranking (bonus, phase 2) : `BAAI/bge-reranker-v2-m3` en local
- Évaluation : `eval/run_eval.py` (bonne source, fidélité jugée par Ollama, refus, latence), expériences pilotées par la configuration
- Déploiement : Docker Compose → Minikube (PV/PVC) ; CI GitHub Actions → images GHCR ; CD Argo CD
- Interface : React 19 + TypeScript + three.js (Vite), nginx ; police embarquée (aucun CDN)
- Lint/format : `ruff` ; tests : `pytest` (Python), `vitest` (UI)

## 4. Contrats entre services (à respecter strictement)

### 4.1 Organisation MinIO
- Bucket unique : `documents`
- Clé objet : `<collection>/<nom_fichier>` — ex. `reglement/reglement_2026.pdf`
- La **collection** = premier segment de la clé. Elle sert au contrôle d'accès.
- Formats acceptés : `.pdf`, `.docx`, `.txt` (les autres sont ignorés et loggés).

### 4.2 Événements
- MinIO publie `s3:ObjectCreated:*` et `s3:ObjectRemoved:*` sur le bucket `documents`
  vers Redis (format `access`, clé de liste `minio_events`).
- Le worker fait un `BLPOP` sur `minio_events`.
- Au démarrage, le worker fait un **rescan** du bucket pour indexer ce qui aurait été manqué
  (comparaison avec les `doc_id` déjà présents dans Qdrant).

### 4.3 Qdrant
- Collection Qdrant unique : `chunks`
- Vecteurs nommés : `dense` (1024, cosine) et `bm25` (sparse, modifier IDF)
- ID de point déterministe : `uuid5(NAMESPACE_URL, f"{doc_id}:{chunk_index}")` → ré-indexation idempotente
- `doc_id` = `sha256` de la clé objet MinIO
- Ré-upload d'un document = suppression de tous ses points (filtre `doc_id`) puis ré-indexation
- Suppression dans MinIO = suppression de ses points
- **Payload de chaque point :**

```json
{
  "doc_id": "sha256 de la clé objet",
  "collection": "reglement",
  "source": "reglement_2026.pdf",
  "object_key": "reglement/reglement_2026.pdf",
  "page": 12,
  "chunk_index": 37,
  "text": "contenu du segment",
  "language": "fr",
  "ingested_at": "2026-11-12T10:30:00Z"
}
```

Index de payload à créer : `collection` (keyword), `doc_id` (keyword).
Pour DOCX/TXT sans pagination native, `page` = `null`.

### 4.3 bis — Bibliothèque partagée `libs/ragcore` (le contrat sous forme de code)
Tout ce que le worker et l'API doivent calculer **à l'identique** est dans `ragcore`, installée par les deux services :
- `doc_id_from_key`, `point_id`, `collection_from_key` (identifiants et collection) ;
- `ChunkPayload` (schéma Pydantic du payload ci-dessus), `DENSE_VECTOR="dense"`, `SPARSE_VECTOR="bm25"` ;
- `normalize` / `tokenize` (minuscules, accents latins et diacritiques arabes supprimés, variantes d'alef unifiées) ;
- `encode_document` (worker, partie TF de BM25) et `encode_query` (API, poids 1 par terme).
  L'API **doit** utiliser `encode_query` pour la partie sparse de la recherche hybride.
Toute modification de `ragcore` = modification de contrat → ré-indexation complète nécessaire.

### 4.4 API `/ask`

Requête :
```json
{ "question": "Quelle est la procédure de rattrapage ?", "collections": ["reglement"], "top_k": 5 }
```
En-tête : `X-API-Key: <clé>` — chaque clé est associée à une liste de collections autorisées.
Les collections demandées sont intersectées avec les collections autorisées.

Réponse quand le corpus contient l'information :
```json
{
  "answered": true,
  "answer": "La procédure de rattrapage ... [1] ... [2]",
  "citations": [
    { "id": 1, "source": "reglement_2026.pdf", "page": 12, "collection": "reglement", "excerpt": "...", "score": 0.82 }
  ],
  "latency_ms": 2140
}
```

Réponse de refus (aucun segment au-dessus de `SCORE_THRESHOLD`, ou le LLM signale l'absence d'info) :
```json
{ "answered": false, "answer": "Je ne trouve pas cette information dans les documents disponibles.", "citations": [], "latency_ms": 310 }
```

Erreurs : 401 (clé absente/invalide), 403 (aucune collection autorisée), 422 (requête invalide).

### 4.5 Configuration (variables d'environnement, voir `.env.example`)
`MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET=documents`,
`REDIS_URL`, `QDRANT_URL`, `QDRANT_COLLECTION=chunks`,
`OLLAMA_URL`, `EMBED_MODEL=bge-m3`, `LLM_MODEL=qwen2.5:7b`,
`CHUNK_SIZE=500`, `CHUNK_OVERLAP=75` (en caractères),
`TOP_K=5`, `SCORE_THRESHOLD=0.55` (valeurs choisies par l'évaluation, `eval/results/`), `API_KEYS_FILE=/config/api_keys.json`.

## 5. Structure du dépôt

```
rag-souverain/
├── services/
│   ├── api/                # FastAPI /ask, auth, retrieval, génération
│   ├── ingestion-worker/   # events, extraction, chunking, embeddings, indexation
│   └── ui/                 # chat + admin
├── libs/
│   └── ragcore/            # contrats partagés (ids, payload, BM25, normalisation)
├── deploy/
│   ├── compose/            # docker-compose.yml + init MinIO
│   └── k8s/                # manifests, PV/PVC, Argo CD
├── eval/                   # questions de test, scripts d'évaluation et d'expériences, résultats
├── docs/                   # sujet, rapport, décisions d'architecture (docs/adr/)
├── .github/workflows/      # CI/CD
├── .env.example
└── docs/contrats.md
```

Chaque service a son `Dockerfile`, son `requirements.txt` (versions épinglées), son dossier `tests/`
et un endpoint ou un mécanisme de santé. Les images se construisent avec la **racine du dépôt comme
contexte** (`docker build -f services/<svc>/Dockerfile .`) pour y copier `libs/ragcore/src/ragcore`.
Dans les images, les dépendances viennent de `requirements.lock` (versions + hashes, wheels seulement :
`--only-binary :all: --require-hashes`, exigé par l'analyse SonarQube Cloud du dépôt). Après un changement de
`requirements.txt`, régénérer le lock (commande en tête du fichier).

## 6. Organisation du binôme

Projet réalisé à deux (Mohamed et Saad) sur un **dépôt GitHub commun** où les deux poussent.
Chaque tâche a sa branche `feat/<tâche>`, fusionnée dans `main` par une pull request relue par l'autre.

Une branche ne touche qu'à sa tâche : pas de modification « au passage » dans un autre service.

## 7. Conventions

- Code et noms de variables en anglais ; commentaires et docstrings en français ; README et docs en français.
- Type hints partout, fonctions courtes, logs structurés (`logging`, niveau via `LOG_LEVEL`).
- Aucun secret commité : uniquement `.env.example`. `.env` est dans `.gitignore`.
- Commits : Conventional Commits (`feat(worker): ...`, `fix(api): ...`, `chore(deploy): ...`).
- Une branche par tâche (`feat/worker-chunking`), merge dans `main` via pull request.
- Avant chaque commit : `ruff check`, `ruff format`, `pytest` sur le service touché.

## 8. Feuille de route

- **Phase 0 — Fondations** : repo, structure, Compose (MinIO, Redis, Qdrant), Ollama natif, squelettes, CI lint.
- **Phase 1 — MVP bout en bout** : dépôt d'un PDF → indexation → `/ask` répond avec citations.
- **Phase 2 — Qualité** : recherche hybride, refus, auth par collection, reranking, IHM chat + admin.
- **Phase 3 — Production** : manifests K8s + PV/PVC, images sur GHCR, Argo CD.
- **Phase 4 — Évaluation & rapport** : jeu de questions (dont hors corpus), juge local, comparaison
  des choix d'architecture (taille de chunk, dense vs hybride, avec/sans rerank), rapport.

## 9. État actuel

- [x] Ingestion : worker complet (25 tests), `ragcore` (10 tests)
- [x] API : `/ask` (recherche hybride RRF, deux refus, citations), `/documents`, clés d'accès (20 tests)
- [x] Interface : React + three.js, FR/AR, mode démo si l'API est injoignable (11 tests)
- [x] Docker Compose, manifests Kubernetes + PVC + Argo CD, CI GitHub Actions
- [x] Corpus GIEC + OMS (24 documents) indexé ; premier lancement Compose réussi sur un Mac M1
- [x] Image MinIO construite depuis les sources (`deploy/compose/minio/`) : MinIO ne publie plus d'images
- [x] 60 questions d'évaluation, calibrage du seuil, script des expériences (`eval/run_experiments.sh`)
- [ ] Lancer les expériences et reporter les résultats dans le cahier et la présentation
- [ ] Premier lancement sur Minikube (`deploy/k8s/README.md`)

## 10. Réglages d'évaluation (hors contrat)

- `RETRIEVAL_MODE` (API) : `hybrid` (défaut) ou `dense` — mesure ce qu'apporte BM25.
- `ARABIC_NORMALIZE` (worker **et** API, lu par `ragcore.text`) : `1` (défaut) ou `0`. Change la tokenisation BM25 :
  réindexation complète obligatoire, comme toute modification de `ragcore`.
