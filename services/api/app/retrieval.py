"""Recherche hybride dans Qdrant : recherche dense + recherche BM25, fusionnées par RRF.

Appelé par : `app.service` (méthode `search`, pour chaque question). Appelle : Qdrant
(deux requêtes `query_points`) et `ragcore.encode_query` pour la partie BM25.

Les deux recherches sont filtrées sur les collections autorisées par la clé. La fusion
est faite ici (et pas dans Qdrant) pour deux raisons : on garde la similarité dense de
chaque passage, qui sert au seuil de refus, et la méthode reste facile à lire et à
modifier pour l'évaluation.
"""

from dataclasses import dataclass
from typing import Literal

from qdrant_client import QdrantClient, models

from ragcore import DENSE_VECTOR, SPARSE_VECTOR, encode_query

# Constante classique de RRF (valeur de l'article d'origine) : elle évite que la 1re
# place d'une seule liste écrase tout le reste.
RRF_K = 60
RetrievalMode = Literal["hybrid", "dense"]


@dataclass(frozen=True)
class Hit:
    """Un passage trouvé : son id Qdrant, son payload, son score dense et son score RRF."""

    id: str
    payload: dict
    dense_score: float  # similarité cosinus, 0 si le passage n'a été trouvé que par BM25
    rrf_score: float


def rrf_merge(rankings: list[list[str]], k: int = RRF_K) -> dict[str, float]:
    """Fusion RRF (Reciprocal Rank Fusion) de plusieurs classements.

    Chaque liste ajoute 1 / (k + rang) aux passages qu'elle contient. Reçoit les
    classements (listes d'ids), renvoie un score par id.
    Exemple avec k=60 : un passage 1er dans les deux listes obtient 1/61 + 1/61 ≈ 0,033 ;
    un passage 1er dans une seule liste obtient 1/61 ≈ 0,016.
    On n'utilise que les rangs, pas les scores : on peut donc mélanger un cosinus et un
    score BM25, qui ne sont pas sur la même échelle.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, point_id in enumerate(ranking, start=1):
            scores[point_id] = scores.get(point_id, 0.0) + 1.0 / (k + rank)
    return scores


class Retriever:
    """Fait la recherche hybride dans la collection Qdrant "chunks"."""

    def __init__(
        self,
        client: QdrantClient,
        collection: str,
        prefetch_limit: int = 20,
        mode: RetrievalMode = "hybrid",
    ) -> None:
        """Reçoit le client Qdrant, la collection, le nombre de candidats par recherche (20) et le mode."""
        self.client = client
        self.collection = collection
        self.prefetch_limit = prefetch_limit
        self.mode = mode  # "dense" saute BM25 : sert à l'évaluation pour mesurer ce qu'apporte l'hybride

    def search(
        self, question: str, dense_vector: list[float], collections: list[str] | None, top_k: int
    ) -> list[Hit]:
        """Renvoie les `top_k` meilleurs passages pour une question.

        Reçoit la question (pour BM25), son vecteur bge-m3 (pour la recherche dense), les
        collections autorisées (None = toutes) et top_k (5 par défaut).
        Exemple : "Comment le paludisme se transmet-il à l'être humain ?" avec ["sante"]
        -> 5 passages de la collection "sante", le meilleur venant de OMS_paludisme_fr.txt.
        """
        flt = _collection_filter(collections)
        # 1) Recherche dense : les passages dont le SENS est proche de la question.
        dense = self.client.query_points(
            self.collection, query=dense_vector, using=DENSE_VECTOR, query_filter=flt,
            limit=self.prefetch_limit, with_payload=True,
        ).points  # fmt: skip
        # 2) Recherche BM25 : les passages qui contiennent les MÊMES MOTS que la question.
        sparse_query = encode_query(question)
        sparse = []
        # Pas de BM25 en mode "dense", ni si la question n'a que des mots vides.
        if self.mode == "hybrid" and not sparse_query.is_empty():
            sparse = self.client.query_points(
                self.collection,
                query=models.SparseVector(indices=sparse_query.indices, values=sparse_query.values),
                using=SPARSE_VECTOR, query_filter=flt, limit=self.prefetch_limit, with_payload=True,
            ).points  # fmt: skip

        # 3) Fusion : on garde le payload de chaque passage et son score dense (pour le seuil),
        # puis on classe tout par score RRF.
        payloads = {str(p.id): p.payload or {} for p in [*dense, *sparse]}
        dense_scores = {str(p.id): float(p.score) for p in dense}
        fused = rrf_merge([[str(p.id) for p in dense], [str(p.id) for p in sparse]])
        best = sorted(fused, key=fused.get, reverse=True)[:top_k]
        return [Hit(pid, payloads[pid], dense_scores.get(pid, 0.0), fused[pid]) for pid in best]


def _collection_filter(collections: list[str] | None) -> models.Filter | None:
    """Construit le filtre Qdrant "collection fait partie de la liste", ou None pour ne rien filtrer.

    Exemple : ["climat"] -> seuls les passages de la collection "climat" sont cherchés.
    """
    if collections is None:
        return None
    return models.Filter(
        must=[models.FieldCondition(key="collection", match=models.MatchAny(any=collections))]
    )
