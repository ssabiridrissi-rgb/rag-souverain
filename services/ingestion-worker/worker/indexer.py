"""Qdrant collection management and point upserts (contract 4.3)."""
# ^ Docstring du module : courte description de ce que fait le fichier.

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   C'est la dernière étape du worker d'ingestion. Une fois qu'un document a
#   été extrait, découpé en chunks et transformé en vecteurs (embeddings),
#   ce module les ENREGISTRE dans Qdrant (la base de données vectorielle).
#
#   Chaque chunk devient un "point" Qdrant composé de :
#     - un identifiant stable (calculé à partir de doc_id + numéro du chunk),
#     - un vecteur dense  (embedding sémantique : sens du texte),
#     - un vecteur sparse (style BM25 : mots-clés exacts),
#     - un payload        (métadonnées : texte, doc_id, page, langue, etc.).
#
#   Avoir les deux types de vecteurs permet la recherche "hybride"
#   (sémantique + mots-clés) au moment de répondre aux questions.
# ---------------------------------------------------------------------------

# Module standard de Python pour écrire des messages de log (infos, erreurs...).
import logging

# QdrantClient : le client pour parler au serveur Qdrant.
# models       : les classes qui décrivent les objets Qdrant (vecteurs, filtres, points...).
from qdrant_client import QdrantClient, models

# Éléments partagés venant de la librairie interne "ragcore" :
#   DENSE_VECTOR / SPARSE_VECTOR : noms des deux vecteurs dans la collection
#   ChunkPayload                 : schéma des métadonnées d'un chunk
#   SparseVector                 : représentation d'un vecteur sparse (indices + valeurs)
#   point_id                     : fonction qui génère l'ID unique d'un point
from ragcore import DENSE_VECTOR, SPARSE_VECTOR, ChunkPayload, SparseVector, point_id

# Logger propre à ce module (les messages afficheront "worker.indexer").
logger = logging.getLogger(__name__)

# Nombre maximal de points envoyés à Qdrant par lot.
# On n'envoie pas tout d'un coup : un gros document peut produire des centaines
# de chunks, et une requête trop grosse peut être lente ou refusée.
UPSERT_BATCH = 64


# Classe qui regroupe toutes les opérations du worker sur UNE collection Qdrant.
class QdrantIndexer:
    # Constructeur : appelé quand on fait QdrantIndexer(client, "nom", 1024).
    #   client     : connexion déjà ouverte vers le serveur Qdrant
    #   collection : nom de la collection (≈ "table") où ranger les chunks
    #   dense_dim  : taille des vecteurs denses (dépend du modèle d'embedding)
    def __init__(self, client: QdrantClient, collection: str, dense_dim: int) -> None:
        # On garde le client pour pouvoir l'utiliser dans les autres méthodes.
        self.client = client
        # On garde le nom de la collection visée.
        self.collection = collection
        # On garde la dimension attendue des vecteurs denses.
        self.dense_dim = dense_dim

    # Crée la collection et les index nécessaires s'ils n'existent pas.
    # "Idempotent" = on peut l'appeler plusieurs fois sans danger : si tout
    # existe déjà, rien n'est cassé ni dupliqué. Appelée au démarrage du worker.
    def ensure_collection(self) -> None:
        """Create the collection and payload indexes if they do not exist (idempotent)."""
        # Cas 1 : on demande à Qdrant si la collection existe ; si NON -> on la crée.
        if not self.client.collection_exists(self.collection):
            # Message dans les logs pour savoir qu'une création a lieu.
            logger.info("Creating Qdrant collection '%s'", self.collection)
            # Demande à Qdrant de créer la collection.
            self.client.create_collection(
                # Nom de la collection à créer.
                collection_name=self.collection,
                # Configuration du vecteur dense (un seul vecteur nommé DENSE_VECTOR).
                vectors_config={
                    # size = dimension du modèle ; COSINE = similarité cosinus
                    # (mesure à quel point deux textes ont le même sens).
                    DENSE_VECTOR: models.VectorParams(size=self.dense_dim, distance=models.Distance.COSINE)
                    # Fin de la configuration du vecteur dense.
                },
                # Configuration du vecteur sparse (mots-clés).
                sparse_vectors_config={
                    # Modificateur IDF : Qdrant donne plus de poids aux mots rares
                    # qu'aux mots fréquents -> comportement proche de BM25.
                    SPARSE_VECTOR: models.SparseVectorParams(modifier=models.Modifier.IDF)
                    # Fin de la configuration du vecteur sparse.
                },
                # Fin de l'appel create_collection.
            )
        # Cas 2 : la collection existe déjà.
        else:
            # On vérifie qu'elle est compatible avec le modèle d'embedding actuel.
            self._check_dimension()
        # Pour chacun des deux champs du payload "collection" et "doc_id"...
        for field in ("collection", "doc_id"):
            # ...on crée un index : ça rend rapides les filtres sur ce champ
            # (supprimer/compter les chunks d'un document, filtrer par collection).
            # Si l'index existe déjà, Qdrant ne fait rien de plus.
            self.client.create_payload_index(
                # Collection concernée.
                collection_name=self.collection,
                # Champ du payload à indexer ("collection" puis "doc_id").
                field_name=field,
                # KEYWORD = index pour une recherche par valeur exacte (texte).
                field_schema=models.PayloadSchemaType.KEYWORD,
                # Fin de l'appel create_payload_index.
            )

    # Vérifie que la dimension des vecteurs correspond au modèle utilisé.
    # Si on change de modèle d'embedding (ex. 384 -> 1024 dimensions), les
    # anciens vecteurs ne sont plus comparables aux nouveaux : on arrête tout
    # avec une erreur claire plutôt que d'indexer des données incohérentes.
    def _check_dimension(self) -> None:
        # Lit la configuration actuelle de la collection dans Qdrant.
        info = self.client.get_collection(self.collection)
        # Récupère la partie "configuration des vecteurs denses".
        vectors = info.config.params.vectors
        # Si les vecteurs sont nommés (un dict), on lit la taille du vecteur dense ;
        # sinon on ne peut pas vérifier et on met None.
        current = vectors[DENSE_VECTOR].size if isinstance(vectors, dict) else None
        # Taille connue ET différente de celle attendue -> problème.
        if current is not None and current != self.dense_dim:
            # On lève une erreur qui bloque le démarrage du worker.
            raise RuntimeError(
                # Message : nom de la collection, taille trouvée, taille attendue.
                f"Collection '{self.collection}' has dense size {current}, expected {self.dense_dim}. "
                # Suite du message : explique qu'il faut recréer la collection.
                "Changing the embedding model requires re-creating the collection."
                # Fin du RuntimeError.
            )

    # Supprime de Qdrant tous les chunks associés à un document.
    # Utilisé quand un fichier est supprimé de MinIO, ou avant de réindexer un
    # fichier modifié (pour ne pas garder d'anciens chunks en trop).
    def delete_document(self, doc_id: str) -> None:
        # Demande de suppression à Qdrant.
        self.client.delete(
            # Collection concernée.
            collection_name=self.collection,
            # On supprime tous les points dont le payload a ce doc_id.
            points_selector=models.FilterSelector(filter=_doc_filter(doc_id)),
            # wait=True : on attend que Qdrant ait vraiment fini avant de continuer.
            wait=True,
            # Fin de l'appel delete.
        )

    # Insère ou met à jour les chunks avec leurs vecteurs et métadonnées.
    # "Upsert" = UPDATE + INSERT : si un point avec le même ID existe, il est
    # remplacé ; sinon il est créé.
    def upsert_chunks(
        # L'objet QdrantIndexer lui-même.
        self,
        # Liste des métadonnées, une par chunk.
        payloads: list[ChunkPayload],
        # Liste des vecteurs denses, un par chunk (chaque vecteur = liste de nombres).
        dense: list[list[float]],
        # Liste des vecteurs sparse, un par chunk.
        sparse: list[SparseVector],
        # Les 3 listes ont la même longueur : l'élément n°i correspond au même chunk.
        # La fonction ne renvoie rien (None).
    ) -> None:
        # Liste vide qui va recevoir les points Qdrant prêts à être envoyés.
        points = []
        # On parcourt les 3 listes en parallèle (chunk par chunk).
        # strict=True : erreur si les listes n'ont pas la même taille (évite un décalage).
        for payload, dense_vec, sparse_vec in zip(payloads, dense, sparse, strict=True):
            # Le vecteur dense est toujours présent : on démarre le dict avec lui.
            vector: dict = {DENSE_VECTOR: dense_vec}
            # Le vecteur sparse n'est ajouté que s'il n'est pas vide
            # (un chunk sans mot utile peut donner un vecteur sparse vide).
            if not sparse_vec.is_empty():
                # On le convertit au format attendu par Qdrant et on l'ajoute.
                vector[SPARSE_VECTOR] = models.SparseVector(
                    # indices = numéros des mots ; values = poids de ces mots.
                    indices=sparse_vec.indices,
                    values=sparse_vec.values,
                    # Fin de la création du SparseVector.
                )
            # On ajoute le point complet à la liste.
            points.append(
                # Un point Qdrant = id + vecteurs + payload.
                models.PointStruct(
                    # ID déterministe : même document + même numéro de chunk = même ID.
                    # Réindexer un fichier remplace donc ses points sans doublons.
                    id=point_id(payload.doc_id, payload.chunk_index),
                    # Les vecteurs (dense, et sparse s'il existe).
                    vector=vector,
                    # Les métadonnées converties en dict JSON simple pour Qdrant.
                    payload=payload.model_dump(mode="json"),
                    # Fin du PointStruct.
                )
                # Fin du append.
            )
        # On envoie les points par lots de UPSERT_BATCH (64).
        # Ex. 150 points -> start = 0, 64, 128 -> lots [0:64], [64:128], [128:150].
        for start in range(0, len(points), UPSERT_BATCH):
            # Envoi d'un lot à Qdrant.
            self.client.upsert(
                # Collection cible ; points[start : start + 64] = le lot courant ;
                # wait=True = on attend la confirmation de Qdrant.
                collection_name=self.collection,
                points=points[start : start + UPSERT_BATCH],
                wait=True,
                # Fin de l'appel upsert.
            )

    # Retourne le nombre de chunks indexés pour un document.
    def count_document(self, doc_id: str) -> int:
        # Compte les points ayant ce doc_id ; exact=True = comptage précis
        # (pas une estimation) ; .count = le nombre lui-même.
        return self.client.count(self.collection, count_filter=_doc_filter(doc_id), exact=True).count

    # Parcourt l'index pour récupérer les identifiants des documents présents.
    # Au démarrage, le worker compare cette liste aux fichiers présents dans
    # MinIO pour retrouver ce qui manque ou ce qui doit être supprimé.
    def indexed_doc_ids(self) -> set[str]:
        """All doc_ids currently in the index (used by the startup rescan)."""
        # Ensemble (set) vide : évite les doublons, car un document a plusieurs
        # chunks mais on ne veut son doc_id qu'une seule fois.
        doc_ids: set[str] = set()
        # Position de la "page" suivante ; None = commencer au début.
        offset = None
        # Boucle infinie : on lit page par page jusqu'à la fin.
        while True:
            # "scroll" lit un paquet de points et renvoie (points, offset_suivant).
            points, offset = self.client.scroll(
                # Collection à parcourir.
                collection_name=self.collection,
                # 1000 points par page (pour ne pas tout charger en mémoire).
                limit=1000,
                # Où reprendre la lecture (None la première fois).
                offset=offset,
                # On ne lit que le champ doc_id du payload (plus léger).
                with_payload=["doc_id"],
                # On ne récupère pas les vecteurs (inutiles ici, et lourds).
                with_vectors=False,
                # Fin de l'appel scroll.
            )
            # Ajoute au set le doc_id de chaque point (si le point a un payload).
            doc_ids.update(p.payload["doc_id"] for p in points if p.payload)
            # Qdrant renvoie offset=None quand il n'y a plus de pages...
            if offset is None:
                # ...donc on a tout lu : on renvoie la liste des doc_id.
                return doc_ids


# Construit un filtre Qdrant ciblant un document par son identifiant.
# Équivalent SQL : WHERE doc_id = '<doc_id>'. Réutilisé par delete_document
# et count_document. Le "_" au début du nom = fonction interne à ce fichier.
def _doc_filter(doc_id: str) -> models.Filter:
    # must = condition obligatoire : le champ "doc_id" doit valoir exactement doc_id.
    return models.Filter(must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))])
