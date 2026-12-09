"""Schéma des métadonnées associées aux fragments stockés dans Qdrant."""

from datetime import datetime

from pydantic import BaseModel, Field

# Identifiant du vecteur dense utilisé pour la recherche sémantique.
DENSE_VECTOR = "dense"
# Identifiant du vecteur sparse utilisé pour la recherche BM25.
SPARSE_VECTOR = "bm25"


# Définit les métadonnées associées à chaque fragment stocké dans Qdrant.
class ChunkPayload(BaseModel):
    """Payload stored with every chunk. The API reads exactly these fields."""

    # Identifiant stable du document d'origine.
    doc_id: str
    # Collection à laquelle appartient le document.
    collection: str
    source: str = Field(description="File name shown in citations")
    # Clé du fichier dans le stockage MinIO.
    object_key: str
    page: int | None = Field(default=None, description="1-based page, None for DOCX/TXT")
    # Position du fragment dans le document.
    chunk_index: int
    text: str
    language: str = Field(description="fr, ar, en or unknown")
    ingested_at: datetime


