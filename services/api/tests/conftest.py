"""Outils communs aux tests de l'API : un petit Qdrant en mémoire, de faux modèles, de fausses clés.

Chargé automatiquement par pytest. Les tests n'ont besoin ni d'Ollama, ni de MinIO,
ni d'un vrai Qdrant : tout tourne en mémoire, avec 3 passages seulement.
"""

import pytest
from qdrant_client import QdrantClient, models

from app.auth import KeyStore
from app.documents import DocumentService
from app.retrieval import Retriever
from app.service import AskService
from ragcore import DENSE_VECTOR, SPARSE_VECTOR, encode_document, point_id

COLLECTION = "chunks_test"

# Mini "espace d'embeddings" en 3 dimensions : chaque axe est un sujet.
# Un texte qui parle de paludisme a le vecteur [0, 1, 0], etc.
TOPICS = {"rattrapage": [1.0, 0.0, 0.0], "paludisme": [0.0, 1.0, 0.0], "climat": [0.0, 0.0, 1.0]}

# Les 3 passages indexés : (collection, fichier, page, texte, sujet).
PASSAGES = [
    (
        "reglement",
        "reglement.pdf",
        7,
        "La session de rattrapage a lieu en juillet pour les étudiants ajournés.",
        "rattrapage",
    ),
    (
        "sante",
        "oms_paludisme.pdf",
        1,
        "Le paludisme est transmis par la piqûre de moustiques Anopheles infectés.",
        "paludisme",
    ),
    (
        "climat",
        "giec_rid.pdf",
        5,
        "La température mondiale a augmenté d'environ 1,1 °C depuis 1850-1900.",
        "climat",
    ),
]


def vector_for(text: str) -> list[float]:
    """Faux embedding : le vecteur du premier sujet trouvé dans le texte.

    Ex. : "Quand a lieu le rattrapage ?" -> [1, 0, 0]. Sans sujet connu, on renvoie
    un vecteur à égale distance des trois sujets (similarité ≈ 0,58 avec chacun).
    """
    for word, vec in TOPICS.items():
        if word in text.lower():
            return vec
    return [0.577, 0.577, 0.577]  # equally far from everything


class FakeModels:
    """Remplace Ollama : embedding calculé par vector_for, réponse du LLM fixée par le test."""

    def __init__(self, answer: str = "") -> None:
        """Reçoit la réponse que le faux LLM renverra. Compte aussi les appels au LLM."""
        self.answer = answer
        self.chat_calls = 0

    def embed(self, text: str) -> list[float]:
        """Renvoie le faux vecteur du texte."""
        return vector_for(text)

    def chat(self, system: str, user: str) -> str:
        """Renvoie toujours la réponse fixée, et compte l'appel."""
        self.chat_calls += 1
        return self.answer

    def ping(self) -> bool:
        """Faux Ollama toujours disponible."""
        return True


@pytest.fixture
def qdrant() -> QdrantClient:
    """Fixture : une collection Qdrant en mémoire, au même format que la vraie, avec les 3 passages."""
    client = QdrantClient(":memory:")
    client.create_collection(
        COLLECTION,
        vectors_config={DENSE_VECTOR: models.VectorParams(size=3, distance=models.Distance.COSINE)},
        sparse_vectors_config={SPARSE_VECTOR: models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    points = []
    for i, (collection, source, page, text, topic) in enumerate(PASSAGES):
        sparse = encode_document(text)
        points.append(
            models.PointStruct(
                id=point_id(f"doc-{i}", 0),
                vector={
                    DENSE_VECTOR: TOPICS[topic],
                    SPARSE_VECTOR: models.SparseVector(indices=sparse.indices, values=sparse.values),
                },
                payload={
                    "doc_id": f"doc-{i}",
                    "collection": collection,
                    "source": source,
                    "object_key": f"{collection}/{source}",
                    "page": page,
                    "chunk_index": 0,
                    "text": text,
                    "language": "fr",
                    "ingested_at": "2026-12-01T10:00:00Z",
                },
            )
        )
    client.upsert(COLLECTION, points)
    return client


@pytest.fixture
def retriever(qdrant) -> Retriever:
    """Fixture : un Retriever hybride branché sur le Qdrant de test."""
    return Retriever(qdrant, COLLECTION, prefetch_limit=10)


@pytest.fixture
def keys() -> KeyStore:
    """Fixture : deux clés, "admin" (tout) et "student" (seulement la collection reglement)."""
    return KeyStore(
        {
            "admin": {"name": "admin", "collections": ["*"]},
            "student": {"name": "etudiant", "collections": ["reglement"]},
        }
    )


class MemoryStore:
    """Faux MinIO pour les dépôts et suppressions : un simple dictionnaire."""

    def __init__(self) -> None:
        """Démarre avec un stockage vide."""
        self.objects: dict[str, bytes] = {}

    def put(self, key, data, content_type):
        """Enregistre un fichier."""
        self.objects[key] = data

    def remove(self, key):
        """Supprime un fichier."""
        del self.objects[key]

    def exists(self, key):
        """Dit si un fichier existe."""
        return key in self.objects


@pytest.fixture
def make_services(qdrant, retriever, keys):
    """Fixture "usine" : chaque test fabrique ses services avec la réponse et le seuil qu'il veut.

    Ex. : make_services("Réponse [1].", threshold=0.9). Renvoie le même dict que
    build_services dans app.main, plus "_store" pour inspecter les fichiers déposés.
    """

    def _make(answer: str = "", threshold: float = 0.5):
        """Construit le dict des services avec de faux modèles et un faux stockage."""
        fake = FakeModels(answer)
        store = MemoryStore()
        return {
            "keys": keys,
            "ask": AskService(retriever, fake, threshold),
            "documents": DocumentService(qdrant, COLLECTION, store, 1024 * 1024),
            "ollama": fake,
            "qdrant": qdrant,
            "_store": store,
        }

    return _make
