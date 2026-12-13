# Guide du code

Ce document sert de carte du dépôt : à quoi sert chaque grand dossier, quels fichiers il contient
et quelles fonctions font le travail. Chaque fichier commence par un en-tête « Appelé par / Appelle »
et chaque fonction a sa docstring ou son commentaire : ce guide indique où regarder, le code donne le détail.

Les contrats entre services (format des événements, payload Qdrant, API `/ask`) sont dans
[`contrats.md`](contrats.md), les choix techniques dans [`adr/0001-architecture.md`](adr/0001-architecture.md).

## 1. Le système en deux trajets

Tout le projet se résume à deux chemins : un document qui entre, une question qui sort.

**Trajet 1 : un document est indexé**

```text
dépôt d'un fichier (interface ou scripts/load_corpus.py)
  → API POST /documents           services/api/app/main.py, documents.py
  → MinIO range le fichier        clé "<collection>/<nom>", ex. "sante/OMS_paludisme_fr.txt"
  → MinIO pousse un événement     dans la liste Redis "minio_events"
  → le worker le lit (BLPOP)      services/ingestion-worker/worker/main.py, events.py
  → extraction page par page      extract.py
  → découpage en segments         chunking.py (500 caractères, chevauchement 75)
  → vecteur dense (bge-m3)        embeddings.py, via Ollama
  → vecteur creux (BM25)          libs/ragcore/sparse.py
  → écriture dans Qdrant          indexer.py (un point par segment)
```

**Trajet 2 : une question reçoit une réponse**

```text
question (interface ou eval/run_eval.py)
  → API POST /ask                 main.py : vérifie la clé (auth.py)
  → AskService.ask                service.py
      → vecteur de la question    ollama.py (bge-m3)
      → recherche hybride         retrieval.py : dense + BM25, fusion RRF
      → refus 1 si score < 0,55   sans appeler le LLM
      → prompt + LLM              answer.py, ollama.py (qwen2.5)
      → refus 2 si le LLM refuse ou ne cite rien
      → réponse + citations [1]   answer.py
  → affichage                     services/ui (Answer.tsx, Globe.tsx)
```

## 2. Les dossiers

### `libs/ragcore/` : le code partagé par le worker et l'API

Ce que les deux services doivent calculer **exactement de la même façon** : si le worker et l'API
normalisaient les mots différemment, la recherche BM25 ne trouverait plus rien.

| Fichier | Rôle | Fonctions clés |
|---|---|---|
| `ids.py` | identifiants stables | `doc_id_from_key` (sha256 de la clé MinIO), `point_id` (uuid5 de doc_id + numéro), `collection_from_key` |
| `schema.py` | champs stockés avec chaque segment dans Qdrant | `ChunkPayload` |
| `text.py` | normalisation du texte (accents, lettres arabes) et découpage en mots | `normalize`, `tokenize` |
| `sparse.py` | vecteur BM25 « creux » : chaque mot devient un numéro (crc32) | `encode_document` (worker), `encode_query` (API) |

Tests : `libs/ragcore/tests/test_ragcore.py`.

### `services/ingestion-worker/` : de MinIO à Qdrant

Un programme qui tourne en continu : il attend les événements MinIO dans Redis et indexe ou désindexe
les fichiers. Au démarrage, il fait un « rescan » pour rattraper ce qui a changé pendant son arrêt.

| Fichier | Rôle | Fonctions clés |
|---|---|---|
| `main.py` | point d'entrée : connexions, rescan, boucle d'écoute Redis | `build`, `run`, `process_message`, `retry` |
| `config.py` | réglages lus dans les variables d'environnement | `Settings`, `get_settings` |
| `events.py` | traduit un message MinIO en événement simple (ajout / suppression) | `parse_message` |
| `storage.py` | lecture des fichiers dans MinIO | `MinioStore.get`, `size`, `list_keys` |
| `extract.py` | texte des PDF (page par page), DOCX et TXT | `extract` |
| `language.py` | langue du document (fr / ar / en) | `detect_language` |
| `chunking.py` | découpage récursif (paragraphe, ligne, phrase, mot) avec chevauchement | `chunk_text`, `chunk_pages` |
| `embeddings.py` | vecteurs denses via Ollama, par paquets | `OllamaEmbedder.embed` |
| `indexer.py` | collection Qdrant, écriture et suppression des points | `ensure_collection`, `upsert_chunks`, `delete_document` |
| `pipeline.py` | enchaîne toutes les étapes pour un fichier | `IngestionPipeline.handle`, `ingest`, `remove`, `rescan` |

Un message qui échoue est mis de côté dans la liste Redis `minio_events:failed`, et le worker continue.
Tests : `tests/` (Qdrant en mémoire, faux Redis, faux embedder : aucun service réel).

### `services/api/` : l'API HTTP (FastAPI)

| Fichier | Rôle | Fonctions clés |
|---|---|---|
| `main.py` | les routes et la création des services au démarrage | `/health`, `/ask`, `/documents` (GET, POST, DELETE), `authorize` |
| `config.py` | réglages (seuil, top_k, modèles...) | `Settings` |
| `auth.py` | clés d'API et collections autorisées (401 / 403) | `KeyStore.resolve` |
| `models.py` | format des requêtes et réponses | `AskRequest`, `AskResponse`, `Citation` |
| `retrieval.py` | recherche hybride dans Qdrant, fusion RRF (k = 60) | `Retriever.search`, `rrf_merge` |
| `ollama.py` | appels à Ollama : embedding de la question, génération | `OllamaClient.embed`, `chat` |
| `answer.py` | langue de la question, prompt, messages de refus, citations | `build_prompt`, `is_refusal`, `extract_citations` |
| `service.py` | le traitement complet de `/ask`, avec les deux refus | `AskService.ask` |
| `documents.py` | liste, dépôt et suppression de documents | `DocumentService.list`, `upload`, `delete` |

Tests : `tests/` (Qdrant en mémoire avec 3 passages, faux modèles, Ollama simulé avec respx).

### `services/ui/` : l'interface web (React + three.js)

Servie par nginx, qui relaie aussi `/api` vers l'API : le navigateur ne parle qu'à un seul serveur.

| Fichier | Rôle |
|---|---|
| `src/main.tsx`, `src/App.tsx` | démarrage ; App garde la langue, la clé d'API et la page affichée |
| `components/Header.tsx` | barre du haut : menu, mode (réel / démo), langue, clé |
| `components/AskView.tsx` | page de questions : barre de recherche, filtres, sujets, globe |
| `components/Answer.tsx` | affichage de la réponse, des citations [1] et des sources |
| `components/Globe.tsx` | globe 3D : un « continent » par collection, les passages cités s'allument |
| `components/CorpusView.tsx` | page Corpus : liste, dépôt et suppression des documents |
| `lib/api.ts` | toutes les requêtes vers l'API ; bascule en mode démo si elle est injoignable |
| `lib/demo.ts` | réponses d'exemple du mode démo |
| `lib/i18n.ts` | tous les textes en français et en arabe |
| `lib/catalog.ts` | collections, sujets cliquables et couleurs |
| `lib/globe-map.ts` | calculs de position sur la sphère (testables sans three.js) |
| `lib/text.ts`, `lib/storage.ts`, `lib/types.ts` | outils texte, mémoire du navigateur, types des données de l'API |
| `nginx.conf`, `Dockerfile`, `vite.config.ts` | service en production, image, serveur de développement |

Tests : `src/lib/lib.test.ts` (vitest).

### `deploy/` : faire tourner le système

| Dossier | Rôle |
|---|---|
| `compose/` | développement : `docker-compose.yml` lance MinIO, Redis, Qdrant, worker, API et interface ; Ollama tourne sur la machine hôte |
| `compose/minio/` | image MinIO reconstruite depuis les sources (MinIO ne publie plus d'images) |
| `compose/minio-init.sh` | crée le bucket et branche les événements vers Redis |
| `k8s/` | le même système dans Kubernetes (Minikube) : un fichier par composant, volumes persistants, Ollama inclus |
| `k8s/overlays/ghcr/`, `k8s/argocd/` | vrai cluster : images publiées par la CI, livraison continue avec Argo CD |

### `.github/workflows/` : intégration continue

`ci.yml` : à chaque pull request, ruff et pytest sur chaque service Python, typecheck + tests + build
de l'interface, validation du Compose ; puis construction des 4 images (publiées sur GHCR depuis `main`).

### `eval/` : mesurer la qualité

| Fichier | Rôle |
|---|---|
| `questions.jsonl` | 60 questions : en français et en arabe, dans le corpus ou hors corpus (pièges) |
| `run_eval.py` | pose chaque question à `/ask` et mesure : taux de réponse, bonne source, fidélité (`--judge`), refus corrects, latence |
| `calibrate_threshold.py` | choisit le seuil de refus (0,55) à partir des scores de similarité |
| `run_experiments.sh` | enchaîne les expériences (dense seul, sans normalisation, segments plus longs) |
| `results/` | résultats détaillés (`.json`) et tableaux de synthèse (`summary.md`, `seuil.md`) |

### Autres dossiers

| Dossier | Rôle |
|---|---|
| `corpus/` | les 24 documents publics (GIEC, OMS), un sous-dossier par collection : `climat`, `sante` |
| `scripts/` | `load_corpus.py` : envoie tout le corpus à l'API |
| `docs/` | contrats, décision d'architecture, schémas, captures, livrables, et ce guide |

## 3. Questions fréquentes et où trouver la réponse

| Question | Où regarder |
|---|---|
| Pourquoi le système refuse-t-il de répondre ? | `services/api/app/service.py` (les deux refus), `eval/calibrate_threshold.py` (le seuil) |
| Comment le texte est-il découpé ? | `services/ingestion-worker/worker/chunking.py` |
| Pourquoi une recherche hybride ? | `services/api/app/retrieval.py`, résultats `dense-*` dans `eval/results/` |
| Comment l'arabe est-il géré ? | `libs/ragcore/src/ragcore/text.py` (normalisation), `services/ui/src/lib/i18n.ts` (interface) |
| Comment les citations [1] sont-elles produites ? | `services/api/app/answer.py` (`build_prompt`, `extract_citations`) |
| Que se passe-t-il quand on supprime un document ? | `documents.py` (API) puis `pipeline.py` `remove` (worker) |
| Qui a accès à quoi ? | `services/api/app/auth.py`, `deploy/compose/config/api_keys.example.json` |
| Pourquoi rien ne sort de la machine ? | Ollama local, aucun CDN (`services/ui/src/main.tsx`), `docs/adr/0001-architecture.md` |
