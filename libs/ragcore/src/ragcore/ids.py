"""Deterministic identifiers (contracts 4.1 and 4.3 in docs/contrats.md)."""

import hashlib
import re
import uuid

# Vérifie que le nom de la collection respecte le format autorisé.
_COLLECTION_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


def doc_id_from_key(object_key: str) -> str:
    """Return the document id: sha256 of the MinIO object key."""
    # Génère un identifiant déterministe à partir de la clé du document.
    return hashlib.sha256(object_key.encode("utf-8")).hexdigest()


def point_id(doc_id: str, chunk_index: int) -> str:
    """Return a stable Qdrant point id so re-indexing overwrites instead of duplicating."""
    # Garantit le même identifiant pour un document et un chunk identiques.
    # Évite ainsi les doublons lors de la réindexation.
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc_id}:{chunk_index}"))


def collection_from_key(object_key: str) -> str | None:
    """Return the collection (first path segment) or None if the key is not `<collection>/<file>`.

    Collection names are lowercase, start with a letter or digit and only contain
    letters, digits, `-` and `_`, so they can be used safely as access-control labels.
    """
    # Sépare le chemin du document en plusieurs segments.
    parts = object_key.strip("/").split("/")
    # Vérifie que le chemin contient une collection et un nom de fichier.
    if len(parts) < 2 or not parts[-1]:
        return None
    collection = parts[0]
    # Retourne la collection uniquement si son nom respecte le format défini.
    return collection if _COLLECTION_RE.match(collection) else None
