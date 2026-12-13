# ADR 0001 — Architecture du RAG souverain

- Statut : accepté
- Date : 2026-11-17
- Auteurs : Mohamed Bouhassoune et Saad Sabir Idrissi

## Contexte

Le sujet impose un assistant RAG **entièrement local** : les documents et les questions ne doivent
jamais quitter l'infrastructure de l'établissement. Il impose aussi MinIO pour le stockage,
un traitement automatique à l'arrivée d'un document, des embeddings multilingues (FR / AR / EN),
des citations, un refus explicite, un contrôle d'accès par collection, des services séparés,
un déploiement Docker Compose puis Kubernetes avec PV/PVC, et une CI/CD.

Contraintes matérielles : développement sur MacBook Pro M1 16 Go. Docker sur macOS n'a pas accès au GPU.

## Décisions

### 1. Base vectorielle : Qdrant (plutôt que pgvector)
- Recherche **hybride native** (vecteurs denses + vecteurs creux avec IDF calculé par le serveur,
  fusion RRF) : le sujet la mentionne comme amélioration attendue.
- Filtrage par payload indexé → le contrôle d'accès par collection est un simple filtre.
- Tableau de bord web intégré, utile pour le débogage et la démonstration.
- pgvector aurait demandé d'écrire la partie lexicale (tsvector) et la fusion à la main, sans réel
  gain ici puisqu'aucune donnée relationnelle n'est nécessaire.

### 2. Modèles servis par Ollama
- Un seul serveur pour l'embedding (`bge-m3`, multilingue, 1024 dimensions, bon en arabe)
  et la génération (`qwen2.5:7b`, bon niveau en français et correct en arabe).
- **En développement, Ollama tourne nativement sur le Mac** (accès au GPU Metal) et les conteneurs
  l'appellent via `host.docker.internal`. Conteneurisé sur Mac, il serait limité au CPU et trop lent.
- En Kubernetes, Ollama a son propre Deployment et un PVC pour les modèles ; un modèle plus petit
  est utilisé pour la démonstration. L'URL d'Ollama est toujours une variable de configuration.
- vLLM a été écarté : il cible les GPU NVIDIA, absents de notre matériel.

### 3. Déclenchement de l'ingestion : notifications MinIO → Redis → worker
- MinIO pousse chaque événement `put` / `delete` dans une liste Redis (`minio_events`).
- Le worker consomme avec `BLPOP` : pas d'attente active, les événements survivent à un redémarrage
  du worker (Redis en mode AOF), et plusieurs workers pourraient consommer la même file.
- Alternative écartée : webhook HTTP de MinIO vers le worker — un événement est perdu si le worker
  est indisponible au moment de l'envoi.
- Filet de sécurité : au démarrage, le worker compare le bucket et l'index (*rescan*).

### 4. Recherche lexicale : encodeur BM25 maison (`libs/ragcore`)
- La partie « fréquence du terme » de BM25 est calculée à l'indexation et stockée comme vecteur creux ;
  Qdrant applique l'IDF (`modifier=IDF`) et la maintient à jour.
- Avantage : aucun modèle à télécharger (souveraineté totale), tokenisation maîtrisée pour l'arabe
  (suppression des diacritiques, unification des variantes d'alef, *ta marbuta*).
- Le code est dans une bibliothèque partagée pour garantir que l'indexation et la requête
  tokenisent exactement de la même façon.

### 5. Découpage en caractères, sans traverser les pages
- Taille et chevauchement paramétrables (1000 / 150 par défaut), coupe sur la frontière la plus
  naturelle (paragraphe, ligne, phrase, mot).
- Un segment appartient toujours à une seule page → la citation de page est exacte.
- Ces paramètres font partie des variables étudiées dans l'évaluation.

### 6. Identifiants déterministes
- `doc_id = sha256(clé objet)` et `point_id = uuid5(doc_id:index)` : ré-indexer un document
  écrase ses points au lieu de les dupliquer ; le ré-upload supprime d'abord les anciens segments.

### 7. Monorepo, un dossier par service, contrats écrits
- Un seul dépôt, `docs/contrats.md` décrit les contrats ; la répartition par dossier rend la contribution
  de chacun lisible dans l'historique Git (critère de notation individuelle).

## Conséquences et risques

- **MinIO** a cessé de publier ses images Docker communautaires fin 2025 : la version est épinglée
  (avril 2025). Alternative si besoin : une image construite depuis les sources, ou un stockage
  compatible S3 (SeaweedFS, Garage) — le worker n'utilise que l'API S3 standard.
- Le seuil de refus (`SCORE_THRESHOLD`) a été calibré pendant l'évaluation : 0,55. La taille des segments est passée de 1 000 à 500 caractères au vu des expériences (`eval/results/summary.md`).
- Les PDF scannés (sans couche texte) ne sont pas indexés : ils sont détectés et signalés.
  Ajouter un OCR local (Tesseract) est une perspective.
- Changer de modèle d'embedding impose de recréer la collection : le worker le détecte au démarrage.
