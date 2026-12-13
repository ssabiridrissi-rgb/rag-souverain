# RAG Souverain
<div align="center">
### Private Documents · Intelligent Retrieval · Local AI

![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python) ![BGE-M3](https://img.shields.io/badge/Embeddings-BGE--M3-green) ![Qdrant](https://img.shields.io/badge/Vector_DB-Qdrant-red) ![Ollama](https://img.shields.io/badge/LLM-Ollama-black) ![MinIO](https://img.shields.io/badge/Storage-MinIO-orange)

**Plateforme RAG multilingue pour la recherche documentaire privée en français et en arabe.**
</div>

---

## Présentation

RAG Souverain est un projet de recherche documentaire intelligente basé sur l'architecture Retrieval-Augmented Generation (RAG). Il vise à permettre aux utilisateurs d'interroger leurs documents PDF, de retrouver les passages pertinents et de générer des réponses contextualisées grâce à des modèles de langage locaux.

Le projet privilégie une architecture modulaire et une infrastructure maîtrisée pour le traitement, le stockage et la recherche documentaire.

## Objectifs

- Traiter des documents PDF en français et en arabe.
- Automatiser l'extraction et la préparation des textes.
- Découper les documents en passages exploitables.
- Générer des embeddings multilingues avec BGE-M3.
- Combiner recherche sémantique et recherche lexicale BM25.
- Construire une chaîne RAG avec génération locale.
- Maîtriser le stockage et le traitement des données.

## Fonctionnalités

| Fonctionnalité | Description |
|---|---|
| Extraction PDF | Extraction du contenu documentaire |
| Normalisation | Préparation des textes français et arabes |
| Chunking | Découpage en passages |
| Détection de langue | Identification de la langue des passages |
| Embeddings | Vectorisation avec BGE-M3 |
| Dense Retrieval | Recherche sémantique |
| Sparse Retrieval | Recherche lexicale BM25 |
| Hybrid Retrieval | Combinaison des deux recherches |
| Qdrant | Indexation et recherche vectorielle |
| MinIO | Stockage des documents |
| Ollama | Exécution locale du modèle de langage |

## Architecture globale

```mermaid
flowchart TD
 A["Documents PDF"] --> B["MinIO - Object Storage"]
 B --> C["Ingestion Worker"]
 C --> D["Extraction PDF"]
 D --> E["Normalisation FR / AR"]
 E --> F["Détection de langue"]
 F --> G["Chunking"]
 G --> H["Embeddings BGE-M3"]
 G --> I["Représentation BM25"]
 H --> J["Qdrant"]
 I --> J
 K["Question utilisateur"] --> L["Recherche hybride"]
 J --> L
 L --> M["Passages pertinents"]
 M --> N["Construction du contexte"]
 N --> O["Ollama - LLM local"]
 O --> P["Réponse contextualisée"]
```

## Pipeline documentaire

### 1. Ingestion et préparation

```mermaid
flowchart LR
 A["PDF"] --> B["Stockage"] --> C["Extraction"] --> D["Nettoyage"] --> E["Détection de langue"] --> F["Chunking"] --> G["Embeddings"] --> H["Indexation"]
```

| Étape | Rôle |
|---|---|
| 01 | Récupération du document |
| 02 | Extraction du texte |
| 03 | Nettoyage et normalisation |
| 04 | Détection linguistique |
| 05 | Découpage en chunks |
| 06 | Génération des embeddings |
| 07 | Préparation de l'indexation |

### 2. Recherche et génération

```mermaid
flowchart TD
 A["Question"] --> B["Préparation de la requête"]
 B --> C["Dense Search"]
 B --> D["BM25 Search"]
 C --> E["Fusion des résultats"]
 D --> E
 E --> F["Passages pertinents"]
 F --> G["Contexte RAG"]
 G --> H["LLM local via Ollama"]
 H --> I["Réponse"]
```

- **Dense Retrieval :** recherche par similarité sémantique.
- **Sparse Retrieval :** recherche lexicale avec BM25.
- **Hybrid Retrieval :** combinaison des deux approches.

## Stack technique

| Technologie | Utilisation |
|---|---|
| Python | Développement des composants |
| BGE-M3 | Embeddings multilingues |
| Qdrant | Base vectorielle |
| BM25 | Recherche lexicale |
| Ollama | Exécution locale des modèles |
| MinIO | Stockage objet |
| HTTPX | Communication HTTP |
| Docker | Conteneurisation |
| Git / GitHub | Versionnement |

## Structure du dépôt

```text
rag-souverain/
├── corpus/
├── libs/
│   └── ragcore/
│       ├── src/ragcore/
│       │   ├── ids.py
│       │   ├── schema.py
│       │   ├── sparse.py
│       │   └── text.py
│       └── pyproject.toml
├── services/
│   └── ingestion-worker/
│       └── worker/
│           ├── extract.py
│           ├── chunking.py
│           ├── language.py
│           ├── embeddings.py
│           ├── indexer.py
│           ├── storage.py
│           ├── pipeline.py
│           ├── config.py
│           ├── events.py
│           └── main.py
└── README.md
```

## Installation

### Prérequis

- Python 3.11 ou version compatible avec les dépendances.
- Git.
- Docker et Docker Compose.
- Qdrant, MinIO et Ollama selon la configuration du projet.

### Cloner le dépôt

```bash
git clone https://github.com/ssabiridrissi-rgb/rag-souverain.git
cd rag-souverain
```

### Créer un environnement virtuel

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### Dépendances

Installer les dépendances à partir des fichiers de configuration présents dans les différents composants. Les commandes exactes dépendent de la configuration du dépôt.

## Configuration

| Paramètre indicatif | Rôle |
|---|---|
| OLLAMA_BASE_URL | Adresse du serveur Ollama |
| EMBED_MODEL | Modèle d'embedding |
| EMBED_DIM | Dimension des vecteurs |
| QDRANT_URL | Adresse de Qdrant |
| QDRANT_COLLECTION | Nom de la collection |
| MINIO_ENDPOINT | Adresse du stockage MinIO |
| MINIO_BUCKET | Bucket documentaire |

Les noms doivent être confirmés dans les fichiers de configuration réels. Ne jamais publier de mots de passe, clés ou fichiers contenant des secrets.

## Évaluation

Le dossier [`eval/`](./eval/) contient le jeu de 60 questions, les scripts de calibration et d'évaluation,
ainsi que les résultats des expériences. Les scripts utilisent la pile Docker locale et la clé API
configurée pour le développement.

```bash
python3 eval/calibrate_threshold.py
python3 eval/run_eval.py --key dev-admin-key --label hybride-1000
```

L'évaluation mesure le taux de réponse, le rappel des bonnes sources, la fidélité jugée par le LLM local,
les refus corrects et la latence. Voir [`eval/README.md`](./eval/README.md) pour le protocole détaillé
et les commandes des expériences.

## Sécurité et confidentialité

- Exécution locale des modèles avec Ollama.
- Stockage documentaire contrôlé.
- Gestion des secrets par variables d'environnement.
- Contrôle des accès aux services.
- Séparation des documents sources et des données transformées.

La confidentialité dépend également de la configuration réseau, des permissions et de l'infrastructure utilisée.

## Équipe

| Pôle | Responsabilités |
|---|---|
| Data Engineering | Extraction, préparation, normalisation, chunking, embeddings et indexation |
| Backend Engineering | Services applicatifs et intégration |
| DevOps Engineering | Infrastructure, conteneurisation et déploiement |

## Roadmap

- [x] Préparation initiale du dépôt et du corpus documentaire
- [x] Schémas et fonctions de base du RAG Core
- [x] Normalisation des textes et BM25
- [x] Extraction PDF et chunking
- [x] Détection linguistique et composants embeddings
- [ ] Finalisation et validation de l'indexation Qdrant
- [ ] Finalisation et validation du stockage documentaire
- [ ] Intégration complète du pipeline
- [ ] Tests et évaluation

## Licence

Licence à définir.

---

<div align="center">
**RAG SOUVERAIN**
*Private Documents. Intelligent Retrieval. Local AI.*
</div>