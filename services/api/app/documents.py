"""Document management for the admin page: list (from Qdrant), upload and delete (in MinIO).

Uploading or deleting only touches MinIO: the bucket notification then makes the
ingestion worker index or remove the document, exactly as for a manual upload.
"""

import io
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import Protocol

from qdrant_client import QdrantClient

from app.models import DocumentInfo

SUPPORTED = {".pdf", ".docx", ".txt"}


class DocumentError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def remove(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


class MinioObjectStore:
    def __init__(self, client, bucket: str) -> None:
        self.client = client
        self.bucket = bucket

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(self.bucket, key, io.BytesIO(data), len(data), content_type=content_type)

    def remove(self, key: str) -> None:
        self.client.remove_object(self.bucket, key)

    def exists(self, key: str) -> bool:
        try:
            self.client.stat_object(self.bucket, key)
            return True
        except Exception:  # noqa: BLE001 - minio raises S3Error when the object is missing
            return False


def safe_name(filename: str) -> str:
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    if not name or name.startswith("."):
        raise DocumentError(422, "Invalid file name")
    if PurePosixPath(name).suffix.lower() not in SUPPORTED:
        raise DocumentError(415, "Only .pdf, .docx and .txt files are accepted")
    return name


class DocumentService:
    def __init__(self, qdrant: QdrantClient, collection: str, store: ObjectStore, max_bytes: int) -> None:
        self.qdrant = qdrant
        self.collection = collection
        self.store = store
        self.max_bytes = max_bytes

    def list(self, collections: Iterable[str] | None) -> list[DocumentInfo]:
        allowed = set(collections) if collections is not None else None
        docs: dict[str, dict] = {}
        offset = None
        while True:
            points, offset = self.qdrant.scroll(
                self.collection, limit=1000, offset=offset, with_vectors=False,
                with_payload=["object_key", "source", "collection", "page", "language", "ingested_at"],
            )  # fmt: skip
            for point in points:
                p = point.payload or {}
                if allowed is not None and p.get("collection") not in allowed:
                    continue
                d = docs.setdefault(p["object_key"], {"chunks": 0, "pages": None, **p})
                d["chunks"] += 1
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
        name = safe_name(filename)
        if len(data) > self.max_bytes:
            raise DocumentError(413, f"File larger than {self.max_bytes // (1024 * 1024)} MB")
        key = f"{collection}/{name}"
        self.store.put(key, data, content_type or "application/octet-stream")
        return key

    def delete(self, collection: str, source: str) -> None:
        key = f"{collection}/{safe_name(source)}"
        if not self.store.exists(key):
            raise DocumentError(404, "Document not found")
        self.store.remove(key)
