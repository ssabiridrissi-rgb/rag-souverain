"""Configuration de l'API, lue dans les variables d'environnement (voir .env.example).

Appelé par : `app.main` (via `get_settings()`). Appelle : pydantic-settings, qui fait
correspondre chaque champ à la variable du même nom en majuscules (ex. SCORE_THRESHOLD).
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Tous les réglages de l'API, avec une valeur par défaut pour Docker Compose.

    Exemple : SCORE_THRESHOLD=0.55 et TOP_K=5 dans le .env donnent
    settings.score_threshold == 0.55 et settings.top_k == 5.
    """

    # .env partagé avec le worker : on ignore les variables qui ne concernent que lui.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    qdrant_url: str = "http://qdrant:6333"
    qdrant_collection: str = "chunks"

    ollama_url: str = "http://host.docker.internal:11434"
    # Doit être le même modèle que celui du worker, sinon les vecteurs ne sont pas comparables.
    embed_model: str = "bge-m3"
    llm_model: str = "qwen2.5:7b"
    # Température basse : on veut une réponse fidèle aux extraits, pas de la créativité.
    llm_temperature: float = 0.1
    ollama_timeout_s: float = 180.0

    top_k: int = Field(default=5, ge=1, le=20)
    # Nombre de candidats pris dans CHAQUE recherche (dense et BM25) avant la fusion RRF.
    prefetch_limit: int = Field(default=20, ge=1, le=100)
    # Seuil de refus : si le meilleur passage a une similarité cosinus < 0,55, on refuse
    # sans appeler le LLM. Valeur choisie par l'évaluation (eval/calibrate_threshold.py).
    score_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    # "dense" désactive BM25 : sert à l'évaluation pour mesurer ce qu'apporte l'hybride.
    retrieval_mode: Literal["hybrid", "dense"] = "hybrid"

    api_keys_file: str = "/config/api_keys.json"

    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "ragadmin"
    minio_secret_key: str = "change-me-please"
    minio_bucket: str = "documents"
    minio_secure: bool = False
    max_upload_mb: int = 50

    log_level: str = "INFO"


# lru_cache : on lit l'environnement une seule fois, puis on renvoie toujours le même objet.
@lru_cache
def get_settings() -> Settings:
    """Renvoie la configuration de l'API (créée au premier appel)."""
    return Settings()
