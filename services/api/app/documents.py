"""Gestion des documents pour la page d'administration : lister (Qdrant), déposer et supprimer (MinIO).

Appelé par : les routes /documents de `app.main`. Appelle : Qdrant (lecture) et MinIO (écriture).
Déposer ou supprimer ne touche QUE MinIO : c'est la notification du bucket qui fait
ensuite indexer ou retirer le document par le worker, exactement comme pour un dépôt manuel.
"""

import io
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import Protocol

from qdrant_client import QdrantClient

from app.models import DocumentInfo

SUPPORTED = {".pdf", ".docx", ".txt"}


class DocumentError(Exception):
    """Erreur sur un document avec son code HTTP (404, 413, 415 ou 422)."""

    def __init__(self, status: int, detail: str) -> None:
        """Garde le code HTTP et le message, que `app.main` transforme en réponse HTTP."""
        super().__init__(detail)
        self.status = status
        self.detail = detail


class ObjectStore(Protocol):
    """Ce que le service attend du stockage. Les tests utilisent un MemoryStore à la place de MinIO."""

    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def remove(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


class MinioObjectStore:
    """Écrit et supprime des fichiers dans le bucket MinIO "documents"."""

    def __init__(self, client, bucket: str) -> None:
        """Reçoit le client MinIO et le nom du bucket."""
        self.client = client
        self.bucket = bucket

    def put(self, key: str, data: bytes, content_type: str) -> None:
        """Dépose un fichier. Ex. : put("sante/OMS_paludisme_fr.txt", <octets>, "text/plain")."""
        # MinIO attend un flux et sa taille : BytesIO transforme les octets en flux.
        self.client.put_object(self.bucket, key, io.BytesIO(data), len(data), content_type=content_type)

    def remove(self, key: str) -> None:
        """Supprime un fichier du bucket."""
        self.client.remove_object(self.bucket, key)

    def exists(self, key: str) -> bool:
        """Dit si le fichier existe, en lisant ses métadonnées (sans le télécharger)."""
        try:
            self.client.stat_object(self.bucket, key)
            return True
        except Exception:  # noqa: BLE001 - minio raises S3Error when the object is missing
            return False


def safe_name(filename: str) -> str:
    """Vérifie et nettoie le nom d'un fichier envoyé. Renvoie le nom seul, sans dossier.

    Exemples :
    - "C:\\Users\\moi\\OMS_paludisme_fr.txt" -> "OMS_paludisme_fr.txt"
    - "../../etc/passwd.txt" -> "passwd.txt" (on ne peut pas sortir de la collection)
    - ".env" -> erreur 422 ; "virus.exe" -> erreur 415
    """
    # On remplace "\" par "/" (noms Windows) puis on garde seulement le dernier élément
    # du chemin : impossible de glisser un "../" pour écrire ailleurs.
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    if not name or name.startswith("."):
        raise DocumentError(422, "Invalid file name")
    if PurePosixPath(name).suffix.lower() not in SUPPORTED:
        raise DocumentError(415, "Only .pdf, .docx and .txt files are accepted")
    return name


class DocumentService:
    """Les trois actions de la page d'administration : lister, déposer, supprimer."""

    def __init__(self, qdrant: QdrantClient, collection: str, store: ObjectStore, max_bytes: int) -> None:
        """Reçoit le client Qdrant, la collection "chunks", le stockage et la taille max d'un fichier."""
        self.qdrant = qdrant
        self.collection = collection
        self.store = store
        self.max_bytes = max_bytes

    def list(self, collections: Iterable[str] | None) -> list[DocumentInfo]:
        """Liste les documents indexés, triés par collection puis par nom.

        Reçoit les collections autorisées (None = toutes). Il n'y a pas de table des
        documents : on la reconstruit en lisant les segments dans Qdrant et en les
        regroupant par fichier. Ex. : 52 segments de "sante/OMS_paludisme_fr.txt"
        -> un DocumentInfo avec chunks=52 et pages=None.
        """
        allowed = set(collections) if collections is not None else None
        docs: dict[str, dict] = {}
        offset = None
        # On lit tous les points par pages de 1000, sans les vecteurs (inutiles ici et lourds).
        while True:
            points, offset = self.qdrant.scroll(
                self.collection, limit=1000, offset=offset, with_vectors=False,
                with_payload=["object_key", "source", "collection", "page", "language", "ingested_at"],
            )  # fmt: skip
            for point in points:
                p = point.payload or {}
                if allowed is not None and p.get("collection") not in allowed:
                    continue
                # Premier segment d'un fichier : on crée sa fiche. Ensuite on compte les segments.
                d = docs.setdefault(p["object_key"], {"chunks": 0, "pages": None, **p})
                d["chunks"] += 1
                # Le nombre de pages = la plus grande page vue parmi ses segments.
                if p.get("page"):
                    d["pages"] = max(d["pages"] or 0, p["page"])
            if offset is None:
                break
        return sorted(
            (
                DocumentInfo(
                    source=d["source"],
                    collection=d["collection"],
                    chunks=d["chunks"],
                    language=d.get("language", "unknown"),
                    pages=d["pages"],
                    ingested_at=d["ingested_at"],
                )  # fmt: skip
                for d in docs.values()
            ),
            key=lambda doc: (doc.collection, doc.source),
        )

    def upload(self, collection: str, filename: str, data: bytes, content_type: str) -> str:
        """Dépose un fichier dans MinIO et renvoie sa clé (ex. "climat/rapport.pdf").

        L'indexation n'est pas faite ici : le worker la fera en recevant l'événement MinIO.
        Lève DocumentError 413 si le fichier dépasse la taille max (50 Mo par défaut).
        """
        name = safe_name(filename)
        if len(data) > self.max_bytes:
            raise DocumentError(413, f"File larger than {self.max_bytes // (1024 * 1024)} MB")
        key = f"{collection}/{name}"
        self.store.put(key, data, content_type or "application/octet-stream")
        return key

    def delete(self, collection: str, source: str) -> None:
        """Supprime un fichier de MinIO (le worker retirera ensuite ses segments). 404 s'il n'existe pas."""
        # safe_name ici aussi : le nom vient de l'URL, on ne lui fait pas confiance.
        key = f"{collection}/{safe_name(source)}"
        if not self.store.exists(key):
            raise DocumentError(404, "Document not found")
        self.store.remove(key)
