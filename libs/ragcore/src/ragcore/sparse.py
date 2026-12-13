"""Sparse BM25 encoder for Qdrant hybrid search (no model download, fully local).

How it works
------------
BM25 score = sum over query terms of  IDF(term) * TF_part(term, doc).

* The **TF part** depends only on the document, so we compute it at indexing time
  and store it as the sparse vector value:
      tf * (k1 + 1) / (tf + k1 * (1 - b + b * doc_len / avg_len))
* The **IDF part** depends on the whole corpus. Qdrant computes it for us when the
  sparse vector is declared with ``modifier=IDF`` (and keeps it up to date as
  documents are added or removed).
* At query time each distinct term gets weight 1.0, so the dot product computed by
  Qdrant is exactly the BM25 score.

Terms are mapped to integer indices with a stable hash (crc32), so the index and
the query agree without sharing a vocabulary file.
"""

import zlib
from collections import Counter
from dataclasses import dataclass, field

from ragcore.text import tokenize

# Paramètres contrôlant le calcul de la fréquence des termes avec BM25.
K1 = 1.2
B = 0.75
# Average chunk length in tokens. A constant is good enough for chunks of
# similar size and avoids having to maintain corpus statistics.
# Longueur moyenne estimée des fragments en nombre de tokens.
AVG_LEN = 150.0


# Structure représentant un vecteur sparse avec ses indices et ses poids.
@dataclass(frozen=True)
class SparseVector:
    indices: list[int] = field(default_factory=list)
    values: list[float] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.indices


# Convertit un terme en indice numérique stable grâce au hash CRC32.
def term_index(term: str) -> int:
    """Stable 31-bit index for a term (Qdrant sparse indices are uint32)."""
    return zlib.crc32(term.encode("utf-8")) & 0x7FFFFFFF


# Trie les indices et organise les poids dans un vecteur sparse.
def _merge(weights: dict[int, float]) -> SparseVector:
    items = sorted(weights.items())
    return SparseVector(indices=[i for i, _ in items], values=[v for _, v in items])


# Calcule les poids BM25 des termes d'un fragment destiné à l'indexation.
def encode_document(text: str, k1: float = K1, b: float = B, avg_len: float = AVG_LEN) -> SparseVector:
    """Encode a chunk for indexing (BM25 term-frequency part)."""
    tokens = tokenize(text)
    if not tokens:
        return SparseVector()
    doc_len = len(tokens)
    norm = k1 * (1 - b + b * doc_len / avg_len)
    weights: dict[int, float] = {}
    for term, tf in Counter(tokens).items():
        idx = term_index(term)
        # crc32 collisions are rare; if they happen, summing is the safe behaviour
        weights[idx] = weights.get(idx, 0.0) + tf * (k1 + 1) / (tf + norm)
    return _merge(weights)


# Encode la requête avec un poids de 1 pour chaque terme distinct.
def encode_query(text: str) -> SparseVector:
    """Encode a user question: weight 1.0 per distinct term."""
    weights = {term_index(term): 1.0 for term in set(tokenize(text))}
    return _merge(weights)
