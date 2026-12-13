"""Worker configuration, read from environment variables (see .env.example)."""

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Regrouper tous les réglages du worker au même endroit.
#   Chaque réglage peut être changé avec une variable d'environnement du même
#   nom en MAJUSCULES (ex. minio_bucket <- MINIO_BUCKET) ou dans le fichier .env.
#   Les valeurs écrites ici sont les valeurs par défaut (prévues pour Docker Compose).
# ---------------------------------------------------------------------------

# lru_cache : garde en mémoire le résultat d'une fonction pour ne pas le recalculer.
from functools import lru_cache
from pathlib import Path

# Field : ajoute des règles à un réglage (ex. une valeur minimum) ;
# model_validator : vérification qui porte sur plusieurs réglages à la fois.
from pydantic import Field, model_validator

# BaseSettings : classe qui remplit ses champs avec les variables d'environnement ;
# SettingsConfigDict : les options de cette classe.
from pydantic_settings import BaseSettings, SettingsConfigDict


# Tous les réglages du worker. pydantic vérifie aussi les types : par exemple
# EMBED_DIM=abc provoque une erreur claire dès le démarrage.
class Settings(BaseSettings):
    # Lit aussi le fichier .env s'il existe ; extra="ignore" : les variables
    # qui ne correspondent à aucun réglage sont ignorées (pas d'erreur).
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- MinIO (stockage des fichiers) ---
    # Adresse du serveur MinIO (hôte:port).
    minio_endpoint: str = "minio:9000"
    # Identifiant de connexion à MinIO.
    minio_access_key: str = "ragadmin"
    # Mot de passe MinIO (la valeur par défaut doit être changée en vrai déploiement).
    minio_secret_key: str = "change-me-please"
    # Nom du bucket où sont rangés les documents.
    minio_bucket: str = "documents"
    # True = connexion HTTPS ; False = HTTP (suffisant en local).
    minio_secure: bool = False

    # --- Redis (file d'attente des événements) ---
    # Adresse de Redis (le "/0" = base de données n°0).
    redis_url: str = "redis://redis:6379/0"
    # Nom de la liste Redis où MinIO dépose ses notifications.
    redis_events_key: str = "minio_events"

    # --- Qdrant (base vectorielle) ---
    # Adresse de Qdrant.
    qdrant_url: str = "http://qdrant:6333"
    # Nom de la collection Qdrant où sont stockés les chunks.
    qdrant_collection: str = "chunks"

    # --- Ollama (calcul des embeddings) ---
    # Adresse d'Ollama ; "host.docker.internal" = la machine hôte vue depuis un conteneur Docker.
    ollama_url: str = "http://host.docker.internal:11434"
    # Nom du modèle d'embedding.
    embed_model: str = "bge-m3"
    # Dimension des vecteurs de ce modèle (1024 pour bge-m3) : doit correspondre au modèle.
    embed_dim: int = 1024
    # Nombre de textes envoyés à Ollama par requête ; ge=1 = "au moins 1".
    embed_batch_size: int = Field(default=16, ge=1)
    # Temps d'attente maximum d'une requête Ollama, en secondes.
    ollama_timeout_s: float = 120.0

    # --- Découpage en chunks ---
    # Taille maximum d'un chunk, en caractères (au moins 100).
    chunk_size: int = Field(default=500, ge=100)
    # Chevauchement entre deux chunks qui se suivent, en caractères (au moins 0).
    chunk_overlap: int = Field(default=75, ge=0)

    # --- Divers ---
    # Taille maximum d'un fichier, en Mo : les fichiers plus gros sont ignorés.
    max_file_mb: int = 50
    # Fichier "battement de cœur" : le worker le touche à chaque tour de boucle.
    # Le HEALTHCHECK du Dockerfile considère le worker en panne s'il n'a pas été
    # touché depuis plus de 60 secondes.
    # Rangé dans le dossier personnel de l'utilisateur du conteneur (pas dans /tmp, accessible à tous).
    heartbeat_file: str = str(Path.home() / ".worker-heartbeat")
    # Niveau de détail des logs (DEBUG, INFO, WARNING, ERROR).
    log_level: str = "INFO"

    # Vérification lancée après la lecture de tous les réglages.
    @model_validator(mode="after")
    # Le chevauchement doit être plus petit que la taille d'un chunk, sinon
    # le découpage n'aurait pas de sens.
    def _overlap_smaller_than_size(self) -> "Settings":
        # Si ce n'est pas le cas...
        if self.chunk_overlap >= self.chunk_size:
            # ...le worker refuse de démarrer, avec un message clair.
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        # Tout est bon : on renvoie les réglages.
        return self

    # @property : s'utilise comme un champ (settings.failed_events_key), sans parenthèses.
    @property
    # Nom de la liste Redis où l'on range les événements qui ont échoué
    # (pour pouvoir les retraiter plus tard).
    def failed_events_key(self) -> str:
        # Ex. "minio_events" -> "minio_events:failed".
        return f"{self.redis_events_key}:failed"


# Le résultat est calculé une seule fois, puis réutilisé à chaque appel.
@lru_cache
# Renvoie les réglages du worker (toujours le même objet).
def get_settings() -> Settings:
    # Crée l'objet : lit les variables d'environnement et le fichier .env.
    return Settings()
