"""End-to-end pipeline tests with an in-memory Qdrant, a fake store and fake embeddings."""

# ---------------------------------------------------------------------------
# Tests de bout en bout du pipeline : un Qdrant en mémoire, un faux stockage
# et de faux embeddings. Aucun serveur n'est nécessaire.
# ---------------------------------------------------------------------------

# json : pour fabriquer des messages comme ceux de MinIO.
import json

# fakeredis : un faux Redis en mémoire.
import fakeredis

# httpx : pour fabriquer de fausses réponses HTTP.
import httpx

# pytest : le framework de tests.
import pytest

# respx : intercepte les requêtes HTTP de httpx (on simule Ollama sans le lancer).
import respx

# Classes Qdrant (pour faire une recherche dans un test).
from qdrant_client import models

# Depuis ragcore : noms des vecteurs, calcul du doc_id, vecteur sparse d'une question.
from ragcore import DENSE_VECTOR, SPARSE_VECTOR, doc_id_from_key, encode_query

# Faux stockage et fabrication de fichiers de test.
from tests.conftest import MemoryStore, make_docx, make_pdf

# Le vrai embedder Ollama et son erreur.
from worker.embeddings import EmbeddingError, OllamaEmbedder

# Les événements MinIO.
from worker.events import Action, ObjectEvent

# Le traitement d'un message Redis (dans main.py).
from worker.main import process_message

# Le pipeline (ce qu'on teste) et ses résultats possibles.
from worker.pipeline import IngestionPipeline, Outcome

# Clé du fichier utilisée dans la plupart des tests (collection "reglement").
KEY = "reglement/reglement_2026.pdf"


# Crée un pipeline de test (chunks de 300 caractères, chevauchement de 50).
def _pipeline(store, indexer, embedder) -> IngestionPipeline:
    # Pipeline branché sur les outils de test reçus.
    return IngestionPipeline(store, indexer, embedder, chunk_size=300, chunk_overlap=50)


# Fabrique un PDF de test de 2 pages (un article par page).
def _pdf() -> bytes:
    # Un PDF...
    return make_pdf(
        # ...avec ces pages :
        [
            # page 1 : l'inscription,
            "Article 1. Inscription. L'inscription administrative est obligatoire chaque année.",
            # page 2 : le rattrapage.
            "Article 7. Rattrapage. L'étudiant ajourné peut passer la session de rattrapage en juillet.",
            # Fin de la liste des pages.
        ]
        # Fin de make_pdf.
    )


# Test : indexer un PDF écrit dans Qdrant les bonnes métadonnées (celles du contrat).
def test_ingest_pdf_writes_contract_payload(indexer, embedder):
    # Faux stockage qui contient notre PDF.
    store = MemoryStore({KEY: _pdf()})
    # On indexe le fichier.
    result = _pipeline(store, indexer, embedder).ingest(KEY)

    # Le fichier est indexé...
    assert result.outcome is Outcome.INDEXED
    # ...en 2 chunks (une page courte = un chunk).
    assert result.chunks == 2
    # On relit tous les points de Qdrant, avec métadonnées et vecteurs.
    points, _ = indexer.client.scroll(indexer.collection, with_payload=True, with_vectors=True)
    # Les métadonnées du 2e chunk (tri par chunk_index).
    payload = sorted((p.payload for p in points), key=lambda p: p["chunk_index"])[1]
    # Collection = premier dossier de la clé.
    assert payload["collection"] == "reglement"
    # Source = nom du fichier.
    assert payload["source"] == "reglement_2026.pdf"
    # Le chemin complet dans MinIO.
    assert payload["object_key"] == KEY
    # L'identifiant calculé à partir de la clé.
    assert payload["doc_id"] == doc_id_from_key(KEY)
    # Le 2e chunk vient de la page 2.
    assert payload["page"] == 2
    # Langue détectée : français.
    assert payload["language"] == "fr"
    # Le texte est bien celui de la page 2.
    assert "rattrapage" in payload["text"]
    # Chaque point a bien les deux vecteurs : dense et sparse.
    assert set(points[0].vector) == {DENSE_VECTOR, SPARSE_VECTOR}


# Test : réindexer ne crée pas de doublons et remplace les anciens chunks.
def test_reingest_is_idempotent_and_replaces_old_chunks(indexer, embedder):
    # Faux stockage avec notre PDF de 2 pages.
    store = MemoryStore({KEY: _pdf()})
    # Le pipeline de test.
    pipeline = _pipeline(store, indexer, embedder)
    # On indexe le fichier...
    pipeline.ingest(KEY)
    # ...deux fois de suite...
    pipeline.ingest(KEY)
    # ...il y a toujours 2 chunks (pas 4).
    assert indexer.count_document(doc_id_from_key(KEY)) == 2

    # Le fichier est remplacé par une version d'une seule page...
    store.objects[KEY] = make_pdf(["Une seule page désormais."])
    # ...on le réindexe...
    pipeline.ingest(KEY)
    # ...il ne reste qu'1 chunk : les anciens ont bien été supprimés.
    assert indexer.count_document(doc_id_from_key(KEY)) == 1


# Test : un événement de suppression retire les chunks de Qdrant.
def test_remove_event_deletes_points(indexer, embedder):
    # Faux stockage avec notre PDF.
    store = MemoryStore({KEY: _pdf()})
    # Le pipeline de test.
    pipeline = _pipeline(store, indexer, embedder)
    # On indexe d'abord le fichier...
    pipeline.ingest(KEY)
    # ...puis on simule sa suppression dans MinIO.
    result = pipeline.handle(ObjectEvent(Action.REMOVED, "documents", KEY))
    # Résultat : supprimé...
    assert result.outcome is Outcome.DELETED
    # ...et il ne reste aucun chunk dans Qdrant.
    assert indexer.count_document(doc_id_from_key(KEY)) == 0


# Ce test est lancé 3 fois, une fois pour chaque clé invalide :
@pytest.mark.parametrize(
    # nom du paramètre reçu par le test,
    "key",
    # fichier sans dossier (pas de collection), collection en majuscules, image.
    ["racine.pdf", "Majuscule/doc.pdf", "reglement/image.png"],
    # Fin des paramètres.
)
# Test : les clés invalides sont ignorées.
def test_invalid_keys_are_skipped(indexer, embedder, key):
    # Faux stockage avec un fichier à cette clé.
    store = MemoryStore({key: b"data"})
    # Le fichier est ignoré...
    assert _pipeline(store, indexer, embedder).ingest(key).outcome is Outcome.SKIPPED
    # ...et l'embedder n'a jamais été appelé (aucun travail inutile).
    assert embedder.calls == 0


# Test : un fichier sans texte donne le résultat EMPTY.
def test_empty_document(indexer, embedder):
    # Clé d'un fichier texte...
    key = "reglement/vide.txt"
    # ...qui ne contient que des espaces et un retour à la ligne.
    store = MemoryStore({key: b"   \n  "})
    # Le résultat doit être EMPTY.
    assert _pipeline(store, indexer, embedder).ingest(key).outcome is Outcome.EMPTY


# Test : le rescan indexe les fichiers manquants et supprime les orphelins.
def test_rescan_indexes_missing_and_removes_orphans(indexer, embedder):
    # Deux fichiers dans le stockage : notre PDF et un DOCX.
    store = MemoryStore({KEY: _pdf(), "juridique/code.docx": make_docx(["Article premier du code."])})
    # Le pipeline de test.
    pipeline = _pipeline(store, indexer, embedder)
    # Seul le PDF est indexé.
    pipeline.ingest(KEY)
    # Puis le PDF disparaît du stockage.
    del store.objects[KEY]  # supprimé pendant que le worker était arrêté

    # On lance le rescan.
    results = pipeline.rescan()

    # Les résultats, triés.
    outcomes = sorted(r.outcome for r in results)
    # Une suppression (le PDF orphelin) et une indexation (le DOCX manquant).
    assert outcomes == [Outcome.DELETED, Outcome.INDEXED]
    # Le PDF n'a plus aucun chunk...
    assert indexer.count_document(doc_id_from_key(KEY)) == 0
    # ...et le DOCX a été indexé.
    assert indexer.count_document(doc_id_from_key("juridique/code.docx")) == 1


# Test : la recherche par mots-clés (vecteurs sparse) retrouve le bon passage.
def test_sparse_vectors_find_the_right_chunk(indexer, embedder):
    # Faux stockage avec notre PDF.
    store = MemoryStore({KEY: _pdf()})
    # On indexe le PDF.
    _pipeline(store, indexer, embedder).ingest(KEY)
    # Le vecteur sparse de la question.
    query = encode_query("Quand a lieu la session de rattrapage ?")
    # Recherche dans Qdrant :
    hits = indexer.client.query_points(
        # dans la collection de test,
        indexer.collection,
        # avec le vecteur de la question,
        query=models.SparseVector(indices=query.indices, values=query.values),
        # en utilisant le vecteur sparse,
        using=SPARSE_VECTOR,
        # en gardant le meilleur résultat,
        limit=1,
        # avec ses métadonnées.
        with_payload=True,
        # La liste des résultats.
    ).points
    # Le meilleur résultat est la page 2, celle qui parle du rattrapage.
    assert hits[0].payload["page"] == 2


# Test : si le traitement échoue, le message est rangé dans la liste des échecs
# de Redis ("dead letter list").
def test_failed_event_goes_to_dead_letter_list(indexer):
    # Embedder volontairement cassé : il simule une panne d'Ollama.
    class BrokenEmbedder:
        # Même dimension que les autres tests.
        dim = 8

        # Lève toujours une erreur.
        def embed(self, texts):
            # "Ollama est en panne".
            raise EmbeddingError("Ollama down")

    # Faux Redis en mémoire.
    redis_client = fakeredis.FakeRedis()
    # Faux stockage avec notre PDF.
    store = MemoryStore({KEY: _pdf()})
    # Pipeline avec l'embedder cassé.
    pipeline = _pipeline(store, indexer, BrokenEmbedder())
    # Fausse notification MinIO pour notre fichier : bucket et clé...
    s3 = {"bucket": {"name": "documents"}, "object": {"key": KEY}}
    # ...dans un événement de création...
    record = {"eventName": "s3:ObjectCreated:Put", "s3": s3}
    # ...transformé en message brut, comme lu dans Redis.
    raw = json.dumps([{"Event": [record]}]).encode()

    # On traite le message (l'indexation va échouer).
    process_message(raw, pipeline, redis_client, "minio_events:failed")

    # Le message se retrouve bien dans la liste des échecs.
    assert redis_client.lrange("minio_events:failed", 0, -1) == [raw]


# Active l'interception des requêtes HTTP pour ce test.
@respx.mock
# Test : OllamaEmbedder envoie les textes par lots et vérifie la dimension.
def test_ollama_embedder_batches_and_checks_dimension():
    # Faux Ollama : il répond à POST /api/embed...
    route = respx.post("http://ollama:11434/api/embed").mock(
        # ...avec une réponse calculée pour chaque requête :
        side_effect=lambda req: httpx.Response(
            # un vecteur [0.1, 0.2, 0.3] par texte reçu.
            200,
            json={"embeddings": [[0.1, 0.2, 0.3]] * len(json.loads(req.content)["input"])},
            # Fin de la réponse.
        )
        # Fin du faux Ollama.
    )
    # Embedder qui attend des vecteurs de dimension 3, avec des lots de 2 textes.
    embedder = OllamaEmbedder("http://ollama:11434", "bge-m3", dim=3, batch_size=2)
    # 3 textes...
    vectors = embedder.embed(["a", "b", "c"])
    # ...donnent 3 vecteurs...
    assert len(vectors) == 3
    # ...en 2 requêtes : un lot de 2 textes, puis un lot de 1.
    assert route.call_count == 2  # 2 + 1

    # Embedder qui attend 1024 dimensions, alors que le faux Ollama en renvoie 3...
    bad = OllamaEmbedder("http://ollama:11434", "bge-m3", dim=1024)
    # ...il doit lever une erreur dont le message parle de "dimension".
    with pytest.raises(EmbeddingError, match="dimension"):
        # L'appel qui doit échouer.
        bad.embed(["a"])


# Active l'interception des requêtes HTTP pour ce test.
@respx.mock
# Test : check() signale un modèle qui n'est pas installé dans Ollama.
def test_ollama_check_reports_missing_model():
    # Faux Ollama : la liste des modèles installés ne contient que qwen2.5...
    respx.get("http://ollama:11434/api/tags").mock(
        # ...(réponse fixe).
        return_value=httpx.Response(200, json={"models": [{"name": "qwen2.5:7b"}]})
        # Fin du faux Ollama.
    )
    # check() doit lever une erreur qui donne la commande pour installer bge-m3.
    with pytest.raises(EmbeddingError, match="ollama pull bge-m3"):
        # L'appel qui doit échouer.
        OllamaEmbedder("http://ollama:11434", "bge-m3", dim=1024).check()
