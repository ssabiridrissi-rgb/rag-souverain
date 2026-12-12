# Docker Compose (développement)

```bash
cp ../../.env.example .env                                  # puis changer MINIO_SECRET_KEY
cp config/api_keys.example.json config/api_keys.json        # clés API locales (non versionnées)
docker compose up -d --build
docker compose ps
```

Services : `minio` (9000/9001), `redis` (6379), `qdrant` (6333), `ingestion-worker`, `api` (8000), `ui` (3000).

Le premier build prend 5 à 10 minutes : MinIO ne publiant plus d'images Docker, `minio/Dockerfile` compile le
serveur et le client `mc` depuis leurs sources officielles. Les lancements suivants utilisent le cache.
`minio-init` est un job ponctuel : il crée le bucket `documents` et branche les événements vers Redis,
puis s'arrête (statut `exited (0)` normal).

Ollama tourne sur la machine hôte : `ollama serve` (ou l'app), joignable via `host.docker.internal:11434`.

Vérifications utiles :

```bash
docker compose logs minio-init                       # doit lister la règle d'événement
docker compose exec redis redis-cli LLEN minio_events
curl -s localhost:6333/collections | python3 -m json.tool
curl -s localhost:8000/health
```

Repartir de zéro (⚠️ supprime les données) : `docker compose down -v`
