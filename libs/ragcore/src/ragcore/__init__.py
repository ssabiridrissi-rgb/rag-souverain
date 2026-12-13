"""Shared contracts between the ingestion worker and the query API.

Anything that both sides must compute identically lives here:
document / point identifiers, the Qdrant payload schema, collection
names derived from object keys, text normalisation and the sparse
BM25 encoder used for hybrid search.
"""

from ragcore.ids import collection_from_key, doc_id_from_key, point_id
from ragcore.schema import DENSE_VECTOR, SPARSE_VECTOR, ChunkPayload
from ragcore.sparse import SparseVector, encode_document, encode_query
from ragcore.text import normalize, tokenize

__all__ = [
    "DENSE_VECTOR",
    "SPARSE_VECTOR",
    "ChunkPayload",
    "SparseVector",
    "collection_from_key",
    "doc_id_from_key",
    "encode_document",
    "encode_query",
    "normalize",
    "point_id",
    "tokenize",
]
