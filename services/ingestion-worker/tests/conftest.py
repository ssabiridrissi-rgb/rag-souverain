# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   "conftest.py" est un fichier spécial de pytest : il contient les outils
#   partagés par tous les tests.
#     - de FAUX outils (embedder, stockage) pour tester sans Ollama ni MinIO ;
#     - des fonctions qui fabriquent de vrais PDF et DOCX en mémoire ;
#     - des "fixtures" : des objets préparés automatiquement pour chaque test.
# ---------------------------------------------------------------------------

# hashlib : calcul d'empreintes (SHA-256), utilisé pour fabriquer de faux vecteurs.
import hashlib

# io : fichier en mémoire (pour enregistrer un DOCX sans toucher au disque).
import io

# Iterator : type d'un objet qu'on parcourt élément par élément.
from collections.abc import Iterator

# docx : pour créer des fichiers Word de test.
import docx

# pymupdf : pour créer des PDF de test.
import pymupdf

# pytest : le framework de tests.
import pytest

# Client Qdrant ; avec ":memory:" il fonctionne entièrement en mémoire, sans serveur.
from qdrant_client import QdrantClient

# L'indexeur du worker, utilisé par la fixture "indexer".
from worker.indexer import QdrantIndexer

# Dimension des faux vecteurs : 8 suffit pour les tests (au lieu de 1024).
DIM = 8


# Faux embedder : remplace Ollama dans les tests.
class FakeEmbedder:
    """Deterministic pseudo-embeddings: same text -> same vector, no Ollama needed."""

    # Même attribut que le vrai embedder : la dimension des vecteurs.
    dim = DIM

    # Constructeur.
    def __init__(self) -> None:
        # Compte les appels à embed (pour vérifier, par exemple, qu'un fichier ignoré
        # n'a déclenché aucun calcul).
        self.calls = 0

    # Même méthode que le vrai embedder : une liste de textes -> un vecteur par texte.
    def embed(self, texts: list[str]) -> list[list[float]]:
        # On compte cet appel.
        self.calls += 1
        # Liste des vecteurs produits.
        out = []
        # Pour chaque texte...
        for text in texts:
            # ...on calcule son empreinte SHA-256 (toujours la même pour le même texte)...
            digest = hashlib.sha256(text.encode()).digest()
            # ...et on garde ses 8 premiers octets, ramenés entre 0.01 et 1.01.
            # (+0.01 évite un vecteur nul, qu'on ne peut pas comparer en cosinus.)
            out.append([b / 255 + 0.01 for b in digest[:DIM]])
        # Un vecteur par texte.
        return out


# Faux stockage en mémoire : remplace MinIO. Les fichiers sont rangés dans un
# dictionnaire {clé: contenu en octets}.
class MemoryStore:
    # Constructeur : reçoit éventuellement des fichiers de départ.
    def __init__(self, objects: dict[str, bytes] | None = None) -> None:
        # Copie du dictionnaire fourni (ou un dictionnaire vide).
        self.objects = dict(objects or {})

    # Renvoie le contenu d'un fichier.
    def get(self, key: str) -> bytes:
        # On le lit dans le dictionnaire.
        return self.objects[key]

    # Renvoie la taille d'un fichier.
    def size(self, key: str) -> int:
        # La taille = le nombre d'octets.
        return len(self.objects[key])

    # Renvoie les clés de tous les fichiers.
    def list_keys(self) -> Iterator[str]:
        # "yield from" renvoie les clés du dictionnaire une par une.
        yield from self.objects


# Fabrique un vrai PDF en mémoire : une page par texte de la liste.
def make_pdf(pages: list[str]) -> bytes:
    # Crée un PDF vide.
    doc = pymupdf.open()
    # Pour chaque texte...
    for text in pages:
        # ...on ajoute une page...
        page = doc.new_page()
        # ...et on y écrit le texte dans un rectangle (police de taille 11).
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=11)
    # Le PDF sous forme d'octets (comme un fichier lu depuis MinIO).
    data = doc.tobytes()
    # On ferme le document.
    doc.close()
    # On renvoie les octets du PDF.
    return data


# Fabrique un vrai fichier Word en mémoire : un paragraphe par texte.
def make_docx(paragraphs: list[str]) -> bytes:
    # Crée un document Word vide.
    document = docx.Document()
    # Pour chaque texte...
    for p in paragraphs:
        # ...on ajoute un paragraphe.
        document.add_paragraph(p)
    # Un "fichier" en mémoire.
    buffer = io.BytesIO()
    # On y enregistre le document.
    document.save(buffer)
    # On renvoie son contenu en octets.
    return buffer.getvalue()


# Fixture "indexer" : tout test qui a un paramètre nommé indexer reçoit un
# QdrantIndexer neuf, branché sur un Qdrant en mémoire (donc vide à chaque test).
@pytest.fixture
# Fonction qui prépare l'indexeur.
def indexer() -> QdrantIndexer:
    # Qdrant en mémoire, collection "chunks_test", vecteurs de dimension 8.
    idx = QdrantIndexer(QdrantClient(":memory:"), "chunks_test", DIM)
    # Crée la collection de test.
    idx.ensure_collection()
    # Le test reçoit cet indexeur.
    return idx


# Fixture "embedder" : un FakeEmbedder neuf pour chaque test.
@pytest.fixture
# Fonction qui prépare le faux embedder.
def embedder() -> FakeEmbedder:
    # Le test reçoit ce faux embedder.
    return FakeEmbedder()
