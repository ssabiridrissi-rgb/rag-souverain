"""Ingestion pipeline: one MinIO object -> chunks in Qdrant."""

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Le cœur du worker. Pour chaque événement MinIO :
#     - fichier ajouté   -> lire, extraire le texte, découper en chunks,
#                           calculer les vecteurs, enregistrer dans Qdrant ;
#     - fichier supprimé -> supprimer ses chunks de Qdrant.
#   Contient aussi le "rescan" lancé au démarrage du worker.
# ---------------------------------------------------------------------------

# logging : pour écrire des messages dans les logs.
import logging

# time : pour mesurer la durée d'indexation d'un fichier.
import time

# dataclass : crée automatiquement une petite classe de données.
from dataclasses import dataclass

# datetime / UTC : date et heure de l'indexation (en temps universel).
from datetime import UTC, datetime

# StrEnum : une liste fixe de valeurs possibles, qui se comportent comme du texte.
from enum import StrEnum

# PurePosixPath : pour extraire le nom du fichier d'une clé ("juridique/loi.pdf" -> "loi.pdf").
from pathlib import PurePosixPath

# Depuis la librairie commune ragcore :
#   ChunkPayload        : les métadonnées d'un chunk stockées dans Qdrant
#   collection_from_key : la collection = premier dossier de la clé
#   doc_id_from_key     : l'identifiant du document (empreinte SHA-256 de la clé)
#   encode_document     : le vecteur sparse (mots-clés, style BM25) d'un texte
from ragcore import ChunkPayload, collection_from_key, doc_id_from_key, encode_document

# Découpage des pages en chunks.
from worker.chunking import chunk_pages

# Interface des générateurs d'embeddings (vecteurs denses).
from worker.embeddings import Embedder

# Les événements MinIO (ajout / suppression).
from worker.events import Action, ObjectEvent

# Extraction du texte et vérification du format.
from worker.extract import extract, is_supported

# Écriture et suppression dans Qdrant.
from worker.indexer import QdrantIndexer

# Détection de la langue.
from worker.language import detect_language

# Interface du stockage des fichiers (MinIO).
from worker.storage import ObjectStore

# Logger propre à ce module (les messages afficheront "worker.pipeline").
logger = logging.getLogger(__name__)


# Les résultats possibles du traitement d'un fichier.
class Outcome(StrEnum):
    # Indexé avec succès.
    INDEXED = "indexed"
    # Supprimé de l'index.
    DELETED = "deleted"
    # Ignoré (mauvais chemin, format non pris en charge, fichier trop gros).
    SKIPPED = "skipped"
    # Aucun texte trouvé (ex. PDF scanné).
    EMPTY = "empty"


# Compte rendu du traitement d'un fichier (utilisé dans les logs et les tests).
@dataclass(frozen=True)
class Result:
    # Ce qui s'est passé.
    outcome: Outcome
    # La clé du fichier concerné.
    key: str
    # Le nombre de chunks indexés (0 par défaut).
    chunks: int = 0
    # L'explication quand le fichier est ignoré ou vide.
    reason: str = ""
    # La durée du traitement, en secondes.
    seconds: float = 0.0


# Enchaîne toutes les étapes de l'ingestion. Ses outils (stockage, indexeur,
# embedder) lui sont donnés de l'extérieur : dans les tests, on peut lui
# donner des faux outils, sans MinIO, Qdrant ni Ollama.
class IngestionPipeline:
    # Constructeur : on garde les outils et les réglages.
    def __init__(
        # L'objet lui-même.
        self,
        # Où lire les fichiers (MinIO, ou un faux stockage en test).
        store: ObjectStore,
        # Où écrire les chunks (Qdrant).
        indexer: QdrantIndexer,
        # Ce qui calcule les vecteurs denses (Ollama).
        embedder: Embedder,
        # Taille maximum d'un chunk, en caractères.
        chunk_size: int,
        # Chevauchement entre deux chunks, en caractères.
        chunk_overlap: int,
        # Taille maximum d'un fichier : 50 Mo par défaut (50 x 1024 x 1024 octets).
        max_file_bytes: int = 50 * 1024 * 1024,
        # Le constructeur ne renvoie rien.
    ) -> None:
        # On garde le stockage.
        self.store = store
        # On garde l'indexeur Qdrant.
        self.indexer = indexer
        # On garde l'embedder.
        self.embedder = embedder
        # On garde la taille des chunks.
        self.chunk_size = chunk_size
        # On garde le chevauchement.
        self.chunk_overlap = chunk_overlap
        # On garde la taille maximum d'un fichier.
        self.max_file_bytes = max_file_bytes

    # Point d'entrée pour un événement : choisit entre suppression et indexation.
    def handle(self, event: ObjectEvent) -> Result:
        # Le fichier a été supprimé de MinIO...
        if event.action is Action.REMOVED:
            # ...on retire ses chunks de l'index.
            return self.remove(event.key)
        # Sinon (fichier ajouté ou remplacé), on l'indexe.
        return self.ingest(event.key)

    # Supprime de Qdrant tous les chunks du fichier qui a cette clé.
    def remove(self, key: str) -> Result:
        # La clé est convertie en doc_id, puis tous les chunks de ce document sont supprimés.
        self.indexer.delete_document(doc_id_from_key(key))
        # Trace dans les logs (extra = informations structurées en plus du message).
        logger.info("Removed document from index", extra={"key": key})
        # Compte rendu : document supprimé.
        return Result(Outcome.DELETED, key)

    # Indexe un fichier : de sa clé MinIO jusqu'aux points dans Qdrant.
    def ingest(self, key: str) -> Result:
        # Heure de départ, pour mesurer la durée totale.
        started = time.perf_counter()
        # Collection = premier dossier de la clé ("juridique/loi.pdf" -> "juridique").
        collection = collection_from_key(key)
        # Clé mal formée (pas de dossier, ou nom de collection invalide)...
        if collection is None:
            # ...le fichier est ignoré, avec la raison.
            return self._skip(key, "key must be <collection>/<file>, collection in lowercase")
        # Format non pris en charge...
        if not is_supported(key):
            # ...le fichier est ignoré.
            return self._skip(key, "unsupported format (expected .pdf, .docx, .txt)")
        # Fichier trop gros (on lit seulement sa taille, sans le télécharger)...
        if self.store.size(key) > self.max_file_bytes:
            # ...ignoré, avec la limite en Mo dans le message ("//" = division entière).
            return self._skip(key, f"file larger than {self.max_file_bytes // (1024 * 1024)} MB")

        # Identifiant stable du document, calculé à partir de la clé.
        doc_id = doc_id_from_key(key)
        # Nom du fichier seul (affiché comme source dans les réponses).
        source = PurePosixPath(key).name
        # Télécharge le fichier depuis MinIO et extrait son texte, page par page.
        pages = extract(source, self.store.get(key))
        # Découpe les pages en chunks.
        chunks = chunk_pages(pages, self.chunk_size, self.chunk_overlap)

        # Fichier envoyé à nouveau : on repart toujours de zéro pour ce document,
        # en supprimant d'abord ses anciens chunks.
        self.indexer.delete_document(doc_id)
        # Aucun chunk (aucun texte n'a pu être extrait)...
        if not chunks:
            # ...on le signale dans les logs...
            logger.warning("No text extracted", extra={"key": key})
            # ...et on renvoie le résultat "vide" (sûrement un PDF scanné).
            return Result(Outcome.EMPTY, key, reason="no extractable text (scanned PDF?)")

        # La liste des textes des chunks.
        texts = [c.text for c in chunks]
        # Vecteurs denses (le sens) : un par chunk, calculés par Ollama.
        dense = self.embedder.embed(texts)
        # Vecteurs sparse (les mots-clés, style BM25) : un par chunk.
        sparse = [encode_document(t) for t in texts]
        # Langue détectée sur les 5 premiers chunks ; elle est ensuite utilisée pour
        # tout le document.
        language = detect_language(" ".join(texts[:5]))
        # Date et heure de l'indexation (la même pour tous les chunks).
        now = datetime.now(UTC)
        # Les métadonnées de chaque chunk (stockées avec les vecteurs dans Qdrant) :
        payloads = [
            # un ChunkPayload contient...
            ChunkPayload(
                # l'identifiant du document,
                doc_id=doc_id,
                # la collection (le dossier),
                collection=collection,
                # le nom du fichier,
                source=source,
                # le chemin complet du fichier dans MinIO,
                object_key=key,
                # la page (None pour DOCX et TXT),
                page=c.page,
                # la position du chunk dans le document,
                chunk_index=c.chunk_index,
                # le texte du chunk (renvoyé dans les citations),
                text=c.text,
                # la langue du document,
                language=language,
                # et la date d'indexation.
                ingested_at=now,
                # Fin du ChunkPayload.
            )
            # On en crée un pour chaque chunk.
            for c in chunks
            # Fin de la liste des métadonnées.
        ]
        # Enregistre tout dans Qdrant : métadonnées + vecteurs denses + vecteurs sparse.
        self.indexer.upsert_chunks(payloads, dense, sparse)
        # Durée totale du traitement, arrondie à 2 décimales.
        seconds = round(time.perf_counter() - started, 2)
        # Log de succès : fichier, nombre de chunks, durée et langue.
        # ("# fmt: skip" à la fin : demande au formateur de code de ne pas réorganiser
        # cette instruction.)
        logger.info(
            "Indexed %s: %d chunks in %.2fs (%s)", key, len(chunks), seconds, language,
            extra={"key": key, "chunks": len(chunks)},
        )  # fmt: skip
        # Compte rendu : document indexé, avec le nombre de chunks et la durée.
        return Result(Outcome.INDEXED, key, chunks=len(chunks), seconds=seconds)

    # Lancé au démarrage du worker : indexe les fichiers ajoutés pendant que le
    # worker était arrêté, et supprime de l'index les documents dont le fichier
    # n'existe plus dans MinIO (les "orphelins").
    def rescan(self) -> list[Result]:
        """Index objects missed while the worker was down and drop orphans from the index."""
        # Les doc_id déjà présents dans Qdrant.
        indexed = self.indexer.indexed_doc_ids()
        # Les clés de tous les fichiers présents dans MinIO.
        keys = list(self.store.list_keys())
        # Les doc_id correspondant à ces fichiers.
        present = {doc_id_from_key(k) for k in keys}
        # Le compte rendu de chaque action effectuée.
        results: list[Result] = []
        # Pour chaque fichier présent dans MinIO...
        for key in keys:
            # ...s'il est déjà indexé...
            if doc_id_from_key(key) in indexed:
                # ...il n'y a rien à faire.
                continue
            # Sinon on essaie de l'indexer...
            try:
                # ...et on garde le compte rendu.
                results.append(self.ingest(key))
            # Si ça échoue, on continue avec les autres documents.
            # ("noqa: BLE001" dit à l'outil de vérification que ce "except" large est voulu.)
            except Exception:  # noqa: BLE001 - keep scanning the other documents
                # On enregistre l'erreur avec sa trace complète.
                logger.exception("Rescan failed for %s", key)
        # indexed - present = les doc_id présents dans Qdrant mais plus dans MinIO...
        for orphan in indexed - present:
            # ...on supprime leurs chunks...
            self.indexer.delete_document(orphan)
            # ...et on le note dans le compte rendu.
            results.append(Result(Outcome.DELETED, orphan, reason="object no longer in bucket"))
        # Bilan du rescan dans les logs : nombre de fichiers vus et d'actions faites.
        logger.info("Rescan done: %d objects, %d actions", len(keys), len(results))
        # On renvoie tous les comptes rendus.
        return results

    # Petite fonction utilitaire : écrit un avertissement et renvoie un résultat "ignoré".
    def _skip(self, key: str, reason: str) -> Result:
        # Avertissement dans les logs, avec la raison.
        logger.warning("Skipping %s: %s", key, reason)
        # Compte rendu : fichier ignoré.
        return Result(Outcome.SKIPPED, key, reason=reason)
