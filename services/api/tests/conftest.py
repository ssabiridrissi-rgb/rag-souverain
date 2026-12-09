import pytest
from qdrant_client import QdrantClient, models

from app.auth import KeyStore
from app.documents import DocumentService
from app.retrieval import Retriever
from app.service import AskService
from ragcore import DENSE_VECTOR, SPARSE_VECTOR, encode_document, point_id

COLLECTION = "chunks_test"

# Tiny 3-d "embedding space": each axis is a topic.
TOPICS = {"rattrapage": [1.0, 0.0, 0.0], "paludisme": [0.0, 1.0, 0.0], "climat": [0.0, 0.0, 1.0]}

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
    for word, vec in TOPICS.items():
        if word in text.lower():
            return vec
    return [0.577, 0.577, 0.577]  # equally far from everything


class FakeModels:
    def __init__(self, answer: str = "") -> None:
        self.answer = answer
        self.chat_calls = 0

    def embed(self, text: str) -> list[float]:
        return vector_for(text)

    def chat(self, system: str, user: str) -> str:
        self.chat_calls += 1
        return self.answer

    def ping(self) -> bool:
        return True


@pytest.fixture
def qdrant() -> QdrantClient:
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
    return Retriever(qdrant, COLLECTION, prefetch_limit=10)


@pytest.fixture
def keys() -> KeyStore:
    return KeyStore(
        {
            "admin": {"name": "admin", "collections": ["*"]},
            "student": {"name": "etudiant", "collections": ["reglement"]},
        }
    )


class MemoryStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key, data, content_type):
        self.objects[key] = data

    def remove(self, key):
        del self.objects[key]

    def exists(self, key):
        return key in self.objects


@pytest.fixture
def make_services(qdrant, retriever, keys):
    def _make(answer: str = "", threshold: float = 0.5):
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
