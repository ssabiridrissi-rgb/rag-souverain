# Worker d'ingestion

Rôle : à chaque dépôt ou suppression dans MinIO, mettre à jour l'index Qdrant.

```
Redis (minio_events) ─► parse ─► MinIO get ─► extraction ─► découpage ─► embeddings (Ollama bge-m3)
                                                                       └► BM25 sparse (ragcore)
                                                                                    └► Qdrant upsert
```

## Fonctionnement

| Étape | Module | Détail |
|-------|--------|--------|
| Événements | `worker/events.py` | Lit le format `access` de MinIO (clés URL-décodées), put → indexer, delete → supprimer |
| Extraction | `worker/extract.py` | PDF page par page (PyMuPDF), DOCX (paragraphes + tableaux), TXT (UTF-8, CP1256, Latin-1) |
| Découpage | `worker/chunking.py` | Taille/chevauchement en caractères, coupe sur paragraphe → ligne → phrase → mot, jamais à cheval sur 2 pages |
| Langue | `worker/language.py` | Détection fr / ar / en sans modèle externe |
| Embeddings | `worker/embeddings.py` | `POST /api/embed` d'Ollama par lots, vérifie la dimension |
| Indexation | `worker/indexer.py` | Vecteurs `dense` + `bm25` (IDF calculé par Qdrant), IDs déterministes |
| Orchestration | `worker/pipeline.py` | Ré-upload = suppression puis ré-indexation ; rescan au démarrage |
| Boucle | `worker/main.py` | Attente des dépendances, `BLPOP`, heartbeat, arrêt propre sur SIGTERM |

Robustesse :
- un document en erreur n'arrête pas le worker : l'événement est recopié dans `minio_events:failed` ;
- au démarrage, le **rescan** indexe ce qui a été déposé pendant que le worker était arrêté
  et supprime de l'index les documents qui ne sont plus dans le bucket ;
- clés invalides (pas de dossier de collection, majuscules), formats non supportés et fichiers trop gros
  sont ignorés avec un log explicite ;
- PDF scannés sans couche texte : détectés et signalés (OCR = piste d'amélioration).

## Lancer les tests

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

Les tests n'ont besoin d'aucun service : Qdrant tourne en mémoire, Redis est simulé (fakeredis),
Ollama est simulé (respx) et les embeddings sont factices mais déterministes.

## Rejouer les événements en échec

```bash
docker compose exec redis redis-cli LRANGE minio_events:failed 0 -1
# après correction (ex. Ollama relancé) :
while [ -n "$(docker compose exec -T redis redis-cli RPOPLPUSH minio_events:failed minio_events)" ]; do :; done
```

Ou simplement redémarrer le worker : le rescan rattrape les documents non indexés.
