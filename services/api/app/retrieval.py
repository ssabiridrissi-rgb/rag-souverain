"""Hybrid retrieval in Qdrant: dense search + BM25 search, merged with Reciprocal Rank Fusion.

Both searches are filtered on the collections the API key allows. The fusion is done here
(not in Qdrant) so the dense similarity of each passage stays available for the refusal
threshold, and so the method is easy to read and to change for the evaluation.
"""

from dataclasses import dataclass
from typing import Literal

from qdrant_client import QdrantClient, models

from ragcore import DENSE_VECTOR, SPARSE_VECTOR, encode_query

RRF_K = 60
RetrievalMode = Literal["hybrid", "dense"]


@dataclass(frozen=True)
class Hit:
    id: str
    payload: dict
    dense_score: float  # cosine similarity, 0 if the passage was only found by BM25
    rrf_score: float


def rrf_merge(rankings: list[list[str]], k: int = RRF_K) -> dict[str, float]:
    """Reciprocal Rank Fusion: each list adds 1 / (k + rank) to the passages it contains."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, point_id in enumerate(ranking, start=1):
            scores[point_id] = scores.get(point_id, 0.0) + 1.0 / (k + rank)
    return scores


class Retriever:
    def __init__(
        self,
        client: QdrantClient,
        collection: str,
        prefetch_limit: int = 20,
        mode: RetrievalMode = "hybrid",
    ) -> None:
        self.client = client
        self.collection = collection
        self.prefetch_limit = prefetch_limit
        self.mode = mode  # "dense" skips BM25: used by the evaluation to measure what hybrid adds

    def search(
        self, question: str, dense_vector: list[float], collections: list[str] | None, top_k: int
    ) -> list[Hit]:
        flt = _collection_filter(collections)
        dense = self.client.query_points(
            self.collection, query=dense_vector, using=DENSE_VECTOR, query_filter=flt,
            limit=self.prefetch_limit, with_payload=True,
        ).points  # fmt: skip
        sparse_query = encode_query(question)
        sparse = []
        if self.mode == "hybrid" and not sparse_query.is_empty():
            sparse = self.client.query_points(
                self.collection,
                query=models.SparseVector(indices=sparse_query.indices, values=sparse_query.values),
                using=SPARSE_VECTOR, query_filter=flt, limit=self.prefetch_limit, with_payload=True,
            ).points  # fmt: skip

        payloads = {str(p.id): p.payload or {} for p in [*dense, *sparse]}
        dense_scores = {str(p.id): float(p.score) for p in dense}
        fused = rrf_merge([[str(p.id) for p in dense], [str(p.id) for p in sparse]])
        best = sorted(fused, key=fused.get, reverse=True)[:top_k]
        return [Hit(pid, payloads[pid], dense_scores.get(pid, 0.0), fused[pid]) for pid in best]


def _collection_filter(collections: list[str] | None) -> models.Filter | None:
    if collections is None:
        return None
    return models.Filter(
        must=[models.FieldCondition(key="collection", match=models.MatchAny(any=collections))]
    )
