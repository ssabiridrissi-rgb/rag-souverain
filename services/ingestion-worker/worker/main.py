"""Worker entry point: connect, rescan the bucket, then consume MinIO events from Redis."""

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Point d'entrée du worker (le Dockerfile le lance avec "python -m worker.main").
#     1. lit la configuration ;
#     2. se connecte à Redis, MinIO, Qdrant et Ollama, en attendant qu'ils
#        soient prêts ;
#     3. fait un rescan (rattrape ce qui a changé pendant l'arrêt) ;
#     4. boucle : attend un événement dans Redis, puis le traite ;
#     5. s'arrête proprement sur demande (docker stop, Ctrl+C).
# ---------------------------------------------------------------------------

# logging : pour écrire des messages dans les logs.
import logging

# signal : pour réagir aux demandes d'arrêt (Ctrl+C, docker stop).
import signal

# sys : utilisé ici pour envoyer les logs sur la sortie standard.
import sys

# time : pour attendre entre deux tentatives de connexion.
import time

# Callable : le type "fonction".
from collections.abc import Callable

# Path : pour manipuler le fichier heartbeat.
from pathlib import Path

# TypeVar : type générique (retry renvoie le même type que la fonction qu'on lui donne).
from typing import TypeVar

# Client Redis (la file d'attente des événements).
import redis

# Client MinIO (le stockage des fichiers).
from minio import Minio

# Client Qdrant (la base vectorielle).
from qdrant_client import QdrantClient

# Les réglages du worker.
from worker.config import Settings, get_settings

# Le calcul des embeddings avec Ollama.
from worker.embeddings import OllamaEmbedder

# La lecture des notifications MinIO.
from worker.events import parse_message

# L'écriture dans Qdrant.
from worker.indexer import QdrantIndexer

# Le pipeline d'ingestion.
from worker.pipeline import IngestionPipeline

# L'accès aux fichiers dans MinIO.
from worker.storage import MinioStore

# Logger nommé "worker".
logger = logging.getLogger("worker")
# Temps maximum (en secondes) d'attente d'un événement dans Redis avant de
# refaire un tour de boucle.
BLPOP_TIMEOUT_S = 5
# Type générique utilisé par la fonction retry.
T = TypeVar("T")

# Drapeau global : True tant que le worker doit tourner ; passe à False
# quand on demande l'arrêt.
_running = True


# Appelée automatiquement quand le worker reçoit un signal d'arrêt (SIGTERM ou SIGINT).
def _stop(signum: int, _frame: object) -> None:
    # "global" : on modifie la variable du module, pas une variable locale.
    global _running
    # Le worker termine l'événement en cours puis s'arrête (pas de coupure en plein milieu).
    logger.info("Received signal %d, finishing current event then stopping", signum)
    # La boucle de run() s'arrêtera au prochain tour.
    _running = False


# Appelle func jusqu'à ce qu'elle réussisse (30 essais, 2 s d'attente par défaut).
# Utile car les conteneurs démarrent dans n'importe quel ordre : le worker peut
# démarrer avant Redis ou Qdrant.
def retry(name: str, func: Callable[[], T], attempts: int = 30, delay_s: float = 2.0) -> T:
    """Wait for a dependency to be ready (containers start in any order)."""
    # Les essais sont numérotés de 1 à attempts.
    for attempt in range(1, attempts + 1):
        # On essaie...
        try:
            # ...d'appeler la fonction (ex. un ping à Redis)...
            result = func()
            # ...ça marche : on le note dans les logs...
            logger.info("%s: OK", name)
            # ...et on renvoie le résultat.
            return result
        # N'importe quelle erreur veut dire "pas encore prêt".
        # ("noqa: BLE001" dit à l'outil de vérification que ce "except" large est voulu.)
        except Exception as exc:  # noqa: BLE001 - any failure means "not ready yet"
            # On note l'essai raté (numéro / total) et l'erreur...
            logger.warning("%s not ready (%d/%d): %s", name, attempt, attempts, exc)
            # ...et on attend avant de réessayer.
            time.sleep(delay_s)
    # Toujours pas prêt après tous les essais : on arrête le worker avec un message.
    raise SystemExit(f"{name} unavailable after {attempts} attempts")


# Signe de vie : met à jour la date du fichier heartbeat (vérifiée par le HEALTHCHECK Docker).
def heartbeat(path: str) -> None:
    # touch : crée le fichier s'il n'existe pas, sinon met à jour sa date de modification.
    Path(path).touch()


# Crée toutes les connexions et le pipeline. Renvoie (client Redis, pipeline).
def build(settings: Settings) -> tuple[redis.Redis, IngestionPipeline]:
    # Client Redis. Le délai réseau (socket_timeout) doit être plus long que
    # l'attente BLPOP (5 s) : sinon une file vide provoquerait une erreur
    # TimeoutError au lieu de renvoyer simplement None.
    redis_client = redis.Redis.from_url(
        # Délai réseau = 5 + 10 = 15 s ; health_check_interval=30 : vérifie la connexion toutes les 30 s.
        settings.redis_url,
        socket_timeout=BLPOP_TIMEOUT_S + 10,
        health_check_interval=30,
        # Fin de la création du client Redis.
    )
    # Attend que Redis réponde au "ping".
    retry("Redis", redis_client.ping)

    # Client MinIO, avec :
    minio_client = Minio(
        # l'adresse du serveur,
        settings.minio_endpoint,
        # l'identifiant,
        access_key=settings.minio_access_key,
        # le mot de passe,
        secret_key=settings.minio_secret_key,
        # et HTTPS ou non.
        secure=settings.minio_secure,
        # Fin de la création du client MinIO.
    )
    # On l'enveloppe dans MinioStore (l'interface utilisée par le pipeline).
    store = MinioStore(minio_client, settings.minio_bucket)
    # Attend que MinIO réponde et que le bucket existe.
    retry("MinIO", store.check)

    # Client Qdrant (30 secondes maximum par requête).
    qdrant = QdrantClient(url=settings.qdrant_url, timeout=30)
    # Indexeur pour notre collection, avec la dimension de vecteurs attendue.
    indexer = QdrantIndexer(qdrant, settings.qdrant_collection, settings.embed_dim)
    # Attend Qdrant, puis crée la collection si elle n'existe pas.
    retry("Qdrant", indexer.ensure_collection)

    # Client Ollama pour les embeddings, avec :
    embedder = OllamaEmbedder(
        # l'adresse d'Ollama,
        settings.ollama_url,
        # le nom du modèle,
        settings.embed_model,
        # la dimension attendue des vecteurs,
        settings.embed_dim,
        # le nombre de textes par requête,
        batch_size=settings.embed_batch_size,
        # et le délai maximum d'une requête.
        timeout_s=settings.ollama_timeout_s,
        # Fin de la création de l'embedder.
    )
    # Ollama est plus lent à démarrer (chargement du modèle) : on lui laisse
    # jusqu'à 60 essais x 5 s = 5 minutes.
    retry("Ollama", embedder.check, attempts=60, delay_s=5.0)

    # Le pipeline, qui reçoit tous les outils :
    pipeline = IngestionPipeline(
        # le stockage MinIO,
        store,
        # l'indexeur Qdrant,
        indexer,
        # l'embedder Ollama,
        embedder,
        # la taille des chunks,
        chunk_size=settings.chunk_size,
        # le chevauchement,
        chunk_overlap=settings.chunk_overlap,
        # et la taille maximum d'un fichier, convertie de Mo en octets.
        max_file_bytes=settings.max_file_mb * 1024 * 1024,
        # Fin de la création du pipeline.
    )
    # On renvoie le client Redis et le pipeline, prêts à l'emploi.
    return redis_client, pipeline


# Traite UN message lu dans Redis (un message peut contenir plusieurs événements).
def process_message(
    # raw = le message brut ; pipeline ; client Redis ; failed_key = la liste des échecs.
    raw: bytes,
    pipeline: IngestionPipeline,
    redis_client: redis.Redis,
    failed_key: str,
    # La fonction ne renvoie rien.
) -> None:
    # Pour chaque événement contenu dans le message...
    for event in parse_message(raw):
        # ...on essaie...
        try:
            # ...de le traiter (indexation ou suppression).
            pipeline.handle(event)
        # Si ça plante : un seul mauvais document ne doit pas arrêter tout le worker.
        except Exception:  # noqa: BLE001 - one bad document must not kill the worker
            # On enregistre l'erreur avec sa trace complète...
            logger.exception("Failed to process %s %s", event.action, event.key)
            # ...et on range le message dans la liste des échecs (pour le retraiter plus tard).
            redis_client.rpush(failed_key, raw)


# Fonction principale du worker.
def run() -> None:
    # Lit la configuration.
    settings = get_settings()
    # Configure les logs :
    logging.basicConfig(
        # niveau de détail (INFO par défaut),
        level=settings.log_level.upper(),
        # format : date, niveau, nom du logger, message,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        # affichés sur la sortie standard (visibles avec "docker logs").
        stream=sys.stdout,
        # Fin de la configuration des logs.
    )
    # SIGTERM (envoyé par docker stop ou Kubernetes) -> on appelle _stop.
    signal.signal(signal.SIGTERM, _stop)
    # SIGINT (Ctrl+C) -> on appelle aussi _stop.
    signal.signal(signal.SIGINT, _stop)

    # Crée les connexions et le pipeline (attend que tous les services soient prêts).
    redis_client, pipeline = build(settings)
    # Rattrape ce qui a changé pendant que le worker était arrêté.
    pipeline.rescan()
    # Le worker est prêt à recevoir des événements.
    logger.info("Listening for events on Redis list '%s'", settings.redis_events_key)

    # Boucle principale : tourne jusqu'à la demande d'arrêt.
    while _running:
        # Signe de vie à chaque tour de boucle.
        heartbeat(settings.heartbeat_file)
        # BLPOP : attend (5 s maximum) qu'un message arrive dans la liste Redis,
        # puis le retire de la liste et le renvoie.
        item = redis_client.blpop([settings.redis_events_key], timeout=BLPOP_TIMEOUT_S)
        # Rien reçu pendant 5 secondes...
        if item is None:
            # ...on refait un tour (ce qui permet de vérifier _running et de mettre à jour le heartbeat).
            continue
        # blpop renvoie (nom de la liste, message) : on garde seulement le message.
        _, raw = item
        # On traite le message.
        process_message(raw, pipeline, redis_client, settings.failed_events_key)
    # Sortie de la boucle : le worker s'est arrêté proprement.
    logger.info("Worker stopped")


# Ce bloc s'exécute seulement quand on lance ce fichier directement
# (python -m worker.main), pas quand on l'importe (par exemple dans les tests).
if __name__ == "__main__":
    # Démarre le worker.
    run()
