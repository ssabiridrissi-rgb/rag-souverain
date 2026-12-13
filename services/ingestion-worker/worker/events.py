"""Parse MinIO bucket notifications pushed to Redis.

With ``MINIO_NOTIFY_REDIS_FORMAT=access`` MinIO RPUSHes one JSON entry per event:

    [{"Event": [<S3 event record>], "EventTime": "2026-11-17T10:00:00Z"}]

Each S3 record looks like the AWS format (eventName, s3.bucket.name, s3.object.key).
Object keys are URL-encoded in the record.
"""

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Quand un fichier est ajouté ou supprimé dans MinIO, MinIO envoie une
#   notification (un texte JSON) dans une liste Redis. Ce module lit ce JSON
#   et le transforme en objets simples "ObjectEvent" :
#   quelle action (ajout / suppression), dans quel bucket, sur quel fichier.
# ---------------------------------------------------------------------------

# json : pour lire le texte JSON des notifications.
import json

# logging : pour écrire des messages dans les logs.
import logging

# dataclass : crée automatiquement une petite classe de données.
from dataclasses import dataclass

# StrEnum : une liste fixe de valeurs possibles, qui se comportent comme du texte.
from enum import StrEnum

# Any : "n'importe quel type" (le JSON reçu peut avoir plusieurs formes).
from typing import Any

# unquote_plus : décode un texte encodé pour les URL
# (ex. "mon+rapport%20final.pdf" -> "mon rapport final.pdf").
from urllib.parse import unquote_plus

# Logger propre à ce module (les messages afficheront "worker.events").
logger = logging.getLogger(__name__)


# Les deux actions qui intéressent le worker.
class Action(StrEnum):
    # Un fichier a été ajouté (ou remplacé).
    CREATED = "created"
    # Un fichier a été supprimé.
    REMOVED = "removed"


# Un événement simplifié. frozen=True : l'objet ne peut plus être modifié.
@dataclass(frozen=True)
class ObjectEvent:
    # Ce qui s'est passé (CREATED ou REMOVED).
    action: Action
    # Le bucket concerné.
    bucket: str
    # Le chemin du fichier dans le bucket (ex. "juridique/loi.pdf"), déjà décodé.
    key: str


# Extrait les "records" S3 (un record = un événement) du JSON reçu.
# Selon la configuration, MinIO peut envoyer plusieurs formes : une liste,
# un dict avec "Event" ou "Records", ou directement un record. On les accepte toutes.
def _records(entry: Any) -> list[dict]:
    """Extract S3 records from any of the shapes MinIO may produce."""
    # C'est une liste : on traite chaque élément (la fonction s'appelle elle-même)
    if isinstance(entry, list):
        # et on rassemble tous les records trouvés dans une seule liste.
        return [rec for item in entry for rec in _records(item)]
    # Ni une liste ni un dict (texte, nombre...)...
    if not isinstance(entry, dict):
        # ...donc rien à extraire.
        return []
    # On cherche une clé "Event" (format MinIO) ou "Records" (format AWS)...
    for field in ("Event", "Records"):
        # ...qui contient une liste...
        if isinstance(entry.get(field), list):
            # ...et on renvoie ses éléments qui sont des dict (les records).
            return [r for r in entry[field] if isinstance(r, dict)]
    # Le dict est lui-même un record (il a un nom d'événement)...
    if "eventName" in entry:
        # ...on le renvoie seul dans une liste.
        return [entry]
    # Forme inconnue : aucun record.
    return []


# Transforme un record S3 en ObjectEvent, ou renvoie None s'il faut l'ignorer.
def _to_event(record: dict) -> ObjectEvent | None:
    # Nom de l'événement, ex. "s3:ObjectCreated:Put" (texte vide s'il manque).
    name = record.get("eventName", "")
    # Un événement de création (envoi simple, copie, envoi en plusieurs parties...)...
    if name.startswith("s3:ObjectCreated:"):
        # ...correspond à l'action CREATED.
        action = Action.CREATED
    # Un événement de suppression...
    elif name.startswith("s3:ObjectRemoved:"):
        # ...correspond à l'action REMOVED.
        action = Action.REMOVED
    # Tout autre événement (lecture du fichier, etc.)...
    else:
        # ...ne nous intéresse pas : on l'ignore.
        return None
    # La partie "s3" du record (un dict vide si elle est absente).
    s3 = record.get("s3", {})
    # Le nom du bucket (None s'il est absent).
    bucket = s3.get("bucket", {}).get("name")
    # La clé du fichier, encore encodée façon URL (None si absente).
    key = s3.get("object", {}).get("key")
    # S'il manque le bucket ou la clé...
    if not bucket or not key:
        # ...l'événement est inutilisable : on l'ignore.
        return None
    # Sinon on renvoie l'événement complet, avec la clé décodée.
    return ObjectEvent(action=action, bucket=bucket, key=unquote_plus(key))


# Fonction principale du module : transforme UN message lu dans Redis
# en une liste de 0, 1 ou plusieurs événements.
def parse_message(raw: str | bytes) -> list[ObjectEvent]:
    """Turn one Redis list entry into zero or more object events."""
    # On essaie de lire le JSON...
    try:
        # ...texte JSON -> objets Python (listes, dicts...).
        data = json.loads(raw)
    # Si le message est illisible (pas du JSON, mauvais type, mauvais encodage)...
    except (json.JSONDecodeError, TypeError, UnicodeDecodeError):
        # ...on le signale dans les logs...
        logger.warning("Ignoring non-JSON event message")
        # ...et on l'ignore, sans faire planter le worker.
        return []
    # Pour chaque record : on le convertit en événement et on garde seulement
    # ceux qui ne sont pas None. ":=" (opérateur "morse") range le résultat
    # dans ev pour pouvoir le tester puis le garder.
    events = [ev for rec in _records(data) if (ev := _to_event(rec)) is not None]
    # Aucun événement utile dans ce message...
    if not events:
        # ...simple message de debug (pas grave : ex. une notification de lecture).
        logger.debug("No object event in message")
    # On renvoie la liste des événements.
    return events
