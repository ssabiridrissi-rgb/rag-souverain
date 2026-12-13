"""Thin wrapper around MinIO so the pipeline can be tested with an in-memory store."""

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Accéder aux fichiers stockés dans MinIO (le stockage des documents).
#   On passe par une petite "interface" (ObjectStore) : le pipeline ne parle
#   pas directement à MinIO, ce qui permet de le tester avec un faux stockage
#   en mémoire, sans lancer de serveur MinIO.
# ---------------------------------------------------------------------------

# Iterator : type d'un objet qu'on parcourt élément par élément (avec un for).
from collections.abc import Iterator

# Protocol : permet de décrire une interface (les méthodes qu'un objet doit avoir).
from typing import Protocol

# Minio : le client officiel pour parler au serveur MinIO.
from minio import Minio


# Interface d'un stockage de fichiers : tout objet qui a ces 3 méthodes convient
# (MinioStore en vrai, ou un faux stockage en mémoire dans les tests).
class ObjectStore(Protocol):
    # Renvoie le contenu d'un fichier (en octets) à partir de sa clé (ex. "juridique/loi.pdf").
    # Le "..." signifie : pas de code ici, c'est seulement une description.
    def get(self, key: str) -> bytes: ...

    # Renvoie la taille du fichier en octets.
    def size(self, key: str) -> int: ...

    # Renvoie les clés de tous les fichiers du stockage, une par une.
    def list_keys(self) -> Iterator[str]: ...


# La vraie implémentation, qui parle au serveur MinIO.
class MinioStore:
    # client = connexion MinIO déjà créée ; bucket = le "conteneur" où sont rangés
    # les documents (ex. "documents").
    def __init__(self, client: Minio, bucket: str) -> None:
        # On garde le client MinIO.
        self.client = client
        # On garde le nom du bucket.
        self.bucket = bucket

    # Télécharge un fichier depuis MinIO et renvoie son contenu.
    def get(self, key: str) -> bytes:
        # Demande le fichier à MinIO (la réponse arrive comme un flux réseau).
        response = self.client.get_object(self.bucket, key)
        # On essaie de lire tout le contenu...
        try:
            # ...et on le renvoie.
            return response.read()
        # "finally" s'exécute toujours (succès ou erreur), même après le return :
        finally:
            # on ferme la réponse...
            response.close()
            # ...et on libère la connexion réseau pour qu'elle soit réutilisée.
            response.release_conn()

    # Renvoie la taille d'un fichier dans MinIO.
    def size(self, key: str) -> int:
        # stat_object lit les informations du fichier SANS le télécharger ;
        # si la taille est absente (None), "or 0" renvoie 0.
        return self.client.stat_object(self.bucket, key).size or 0

    # Parcourt tous les fichiers du bucket. "yield" renvoie les clés une par une
    # au lieu de construire une grosse liste en mémoire.
    def list_keys(self) -> Iterator[str]:
        # recursive=True : inclut aussi les fichiers rangés dans des sous-dossiers.
        for obj in self.client.list_objects(self.bucket, recursive=True):
            # On ignore les "dossiers" et les objets sans nom...
            if not obj.is_dir and obj.object_name:
                # ...et on renvoie la clé du fichier.
                yield obj.object_name

    # Vérification au démarrage du worker : le bucket existe-t-il ?
    def check(self) -> None:
        # Si le bucket n'existe pas...
        if not self.client.bucket_exists(self.bucket):
            # ...erreur : le script minio-init (qui crée le bucket) n'a sans doute pas tourné.
            raise RuntimeError(f"Bucket '{self.bucket}' does not exist (has minio-init run?)")
