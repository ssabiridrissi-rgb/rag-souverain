"""Ingestion worker: MinIO events -> extraction -> chunking -> embeddings -> Qdrant."""
# ^ Docstring du package : résume le chemin complet d'un document dans le worker.

# Ce fichier fait du dossier "worker" un package Python (on peut écrire
# "from worker import ..." / "from worker.indexer import QdrantIndexer").
# Il ne contient pas de code : seulement cette description.
#
# Chemin d'un document dans le worker, étape par étape :
#   1. MinIO      : un fichier est déposé ou supprimé -> un événement arrive.
#   2. extract    : extract.py lit le fichier (PDF, DOCX, TXT) et en sort le texte.
#   3. chunking   : chunking.py découpe le texte en petits morceaux (chunks).
#   4. language   : language.py détecte la langue de chaque chunk.
#   5. embeddings : embeddings.py transforme chaque chunk en vecteur dense (via Ollama).
#   6. Qdrant     : indexer.py enregistre les vecteurs et métadonnées dans Qdrant.
