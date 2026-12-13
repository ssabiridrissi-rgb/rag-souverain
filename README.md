# RAG Souverain
<div align="center">

### Private Documents · Intelligent Retrieval · Local AI

![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python) ![BGE-M3](https://img.shields.io/badge/Embeddings-BGE--M3-green) ![Qdrant](https://img.shields.io/badge/Vector_DB-Qdrant-red) ![Ollama](https://img.shields.io/badge/LLM-Ollama-black) ![MinIO](https://img.shields.io/badge/Storage-MinIO-orange) ![Kubernetes](https://img.shields.io/badge/Deploy-Kubernetes-326CE5?logo=kubernetes)

**Assistant RAG multilingue, 100 % local, pour la recherche documentaire privée en français et en arabe.**

</div>

---

Projet 5 « Concevoir le système RAG » — Cloud & IA, Pr. Mohammed Ameksa, Université Mundiapolis.
Réalisé par **Saad Sabir Idrissi** et **Mohamed Bouhassoune**.

## Présentation

RAG Souverain répond à des questions en **français ou en arabe** à partir d'un corpus de documents. Il **cite ses
sources** (fichier et page) et **refuse de répondre** quand l'information n'est pas dans le corpus. Rien ne quitte
l'infrastructure : stockage, embeddings, recherche et génération tournent en local.

![Interface](docs/img/ui-reponse.png)

## Résultats

Évaluation sur 60 questions (25 posées en français et en arabe, 10 hors corpus), configuration retenue :
recherche hybride, segments de 500 caractères, seuil de refus 0,55.

| Répond (corpus) | Bonne source | Source FR / AR | Fidélité (juge local) | Refus corrects | Latence médiane |
|---|---|---|---|---|---|
| 98 % | 96 % | 100 % / 92 % | 88 % | 100 % | ~12 s |

La recherche hybride (dense + BM25) fait passer le taux de bonne source des questions arabes de **60 %** à **92 %**.
Détail des expériences : [`eval/README.md`](eval/README.md) et [`eval/results/summary.md`](eval/results/summary.md).

## Architecture

```mermaid
flowchart TD
 A["Documents PDF / DOCX / TXT"] --> B["MinIO - stockage"]
 B -- "événement" --> R["Redis - file"]
 R --> C["Ingestion worker"]
 C --> D["Extraction page par page"]
 D --> G["Découpage (500 caractères)"]
 G --> H["Embeddings bge-m3"]
 G --> I["Vecteur BM25"]
 H --> J["Qdrant"]
 I --> J
 K["Question (interface)"] --> API["API /ask"]
 API --> L["Recherche hybride + fusion RRF"]
 J --> L
 L --> M{"Score ≥ 0,55 ?"}
 M -- "non" --> X["Refus"]
 M -- "oui" --> O["Ollama - qwen2.5"]
 O --> P["Réponse citée [1] [2]"]
```

| Service | Rôle | Code |
|---------|------|------|
| MinIO | stockage des documents (un dossier = une collection) | `deploy/compose` |
| Redis | file des événements MinIO (dépôt, suppression) | `deploy/compose` |
| ingestion-worker | extraction page par page, découpage, embeddings, indexation | `services/ingestion-worker` |
| Qdrant | base vectorielle : vecteur dense + vecteur BM25 par passage | — |
| Ollama | `bge-m3` (embeddings) et `qwen2.5` (génération), en local | — |
| API | `/ask` : recherche hybride, refus, réponse citée ; `/documents` ; clés d'accès | `services/api` |
| Interface | chat avec sources, globe 3D des passages, gestion du corpus, français / arabe | `services/ui` |

Le code commun au worker et à l'API (identifiants, schéma des passages, encodeur BM25, normalisation de l'arabe)
est dans `libs/ragcore`. Les contrats entre services sont décrits dans [`docs/contrats.md`](docs/contrats.md),
les choix techniques dans [`docs/adr/0001-architecture.md`](docs/adr/0001-architecture.md).

## Démarrer

Prérequis : Docker Desktop (6 Go de RAM), [Ollama](https://ollama.com) installé sur la machine, Python 3.

```bash
ollama pull bge-m3 && ollama pull qwen2.5:7b

cp .env.example deploy/compose/.env
cp deploy/compose/config/api_keys.example.json deploy/compose/config/api_keys.json
cd deploy/compose && docker compose up -d --build
docker compose ps        # tous les services "running" / "healthy", minio-init "exited (0)"
```

Le premier build prend 5 à 10 minutes : MinIO ne publiant plus d'images Docker, on compile le serveur depuis ses
sources officielles (`deploy/compose/minio/Dockerfile`).

| Adresse | Service |
|---------|---------|
| http://localhost:3000 | **Interface** (clé par défaut : `dev-admin-key`) |
| http://localhost:8000/docs | API (Swagger) |
| http://localhost:9001 | Console MinIO |
| http://localhost:6333/dashboard | Tableau de bord Qdrant |

## Charger le corpus

24 documents officiels, chacun en français et en arabe : le **GIEC** (collection `climat` : résumé du groupe 1 de
l'AR6 et rapport spécial 1,5 °C) et 8 fiches de l'**OMS** (collection `sante`). Détail : [`corpus/README.md`](corpus/README.md).

```bash
python3 scripts/load_corpus.py --key dev-admin-key     # envoie corpus/<collection>/* à l'API
docker compose -f deploy/compose/docker-compose.yml logs -f ingestion-worker
```

On peut aussi déposer un fichier depuis la page **Corpus** de l'interface.

## Poser une question

```bash
curl -s localhost:8000/ask -H 'X-API-Key: dev-admin-key' -H 'Content-Type: application/json' \
  -d '{"question": "Comment se transmet le paludisme ?"}' | python3 -m json.tool
```

Réponse : `answered`, le texte avec ses marqueurs `[1]`, les `citations` (fichier, page, extrait, score) et
`latency_ms`. Hors corpus : `answered: false` et « Je ne trouve pas cette information… ».
La clé `dev-public-key` ne voit que la collection `climat`.

## Évaluer

```bash
python3 eval/calibrate_threshold.py                                          # choisir SCORE_THRESHOLD
python3 eval/run_eval.py --key dev-admin-key --label reference-500 --judge   # une configuration
bash eval/run_experiments.sh                                                 # toutes les expériences
```

## Déployer sur Kubernetes

Manifests Minikube (Deployments, Services, 4 volumes persistants, Ingress) et application Argo CD :
[`deploy/k8s/README.md`](deploy/k8s/README.md).

```bash
minikube start --cpus 4 --memory 10g --disk-size 40g
sh deploy/k8s/minikube-images.sh                 # construit nos images et les charge dans Minikube
kubectl create namespace rag-souverain && sh deploy/k8s/secrets.example.sh
kubectl apply -k deploy/k8s
```

## Tests et intégration continue

| Partie | Commande | Tests |
|--------|----------|-------|
| `libs/ragcore` | `pip install -e . pytest && pytest` | 10 |
| `services/ingestion-worker` | `pip install -r requirements-dev.txt && pytest` | 25 |
| `services/api` | `pip install -r requirements-dev.txt && pytest` | 20 |
| `services/ui` | `npm ci && npm test` | 11 |

GitHub Actions lance le lint (`ruff`), les tests et la validation du Compose à chaque pull request, puis publie
les 4 images Docker (worker, API, interface, MinIO) sur GHCR depuis `main`. SonarQube Cloud analyse la qualité
et la sécurité de chaque pull request.

## Structure du dépôt

```text
rag-souverain/
├── libs/ragcore/              contrats partagés : identifiants, schéma, BM25, normalisation FR/AR
├── services/
│   ├── ingestion-worker/      ingestion : extraction, découpage, embeddings, indexation
│   ├── api/                   interrogation : /ask, /documents, clés d'accès
│   └── ui/                    interface React + three.js
├── deploy/
│   ├── compose/               Docker Compose (développement) + image MinIO
│   └── k8s/                   Kubernetes + Argo CD
├── corpus/                    24 documents (GIEC, OMS), français et arabe
├── scripts/                   chargement du corpus
├── eval/                      60 questions, scripts d'évaluation, résultats
└── docs/                      contrats, décision d'architecture, schémas, livrables
```

Le rôle de chaque dossier, fichier et fonction est détaillé dans [`docs/guide-du-code.md`](docs/guide-du-code.md).

## Équipe

| Membre | Pôle | Responsabilités |
|---|---|---|
| Saad Sabir Idrissi | Data Engineering | Extraction, normalisation FR/AR, découpage, embeddings, BM25, indexation Qdrant, corpus |
| Mohamed Bouhassoune | Backend & DevOps | API RAG (recherche hybride, refus, citations), interface, évaluation, Docker Compose, Kubernetes, CI/CD |

## Livrables

| Document | Contenu |
|----------|---------|
| [Cahier du projet](docs/livrables/cahier-du-projet.md) | problème, corpus, architecture, choix techniques, évaluation |
| [Rapport](docs/livrables/) | introduction, méthodologie, état de l'art, résultats et discussion, conclusion |
| [Présentation](docs/livrables/) | slides de la soutenance |

---

<div align="center">

**RAG SOUVERAIN** — *Private Documents. Intelligent Retrieval. Local AI.*

</div>
