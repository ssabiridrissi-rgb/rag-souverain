"""API de questions : /ask (réponse citée ou refus), /documents (administration), /health.

Lancé par : uvicorn (`uvicorn app.main:app`, voir le Dockerfile). Appelé par : l'interface
web (services/ui), eval/run_eval.py (/ask) et scripts/load_corpus.py (/documents).
Appelle : `app.service` (questions), `app.documents` (documents) et `app.auth` (clés d'API).
Les routes sont commentées avec # et non avec des docstrings : FastAPI recopie la
docstring d'une route dans /docs et /openapi.json, et on ne veut pas changer ce schéma.
"""

import logging
import sys
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile, status
from minio import Minio
from qdrant_client import QdrantClient

from app.auth import Access, AuthError, KeyStore
from app.config import Settings, get_settings
from app.documents import DocumentError, DocumentService, MinioObjectStore
from app.models import AskRequest, AskResponse, DocumentInfo
from app.ollama import OllamaClient, OllamaError
from app.retrieval import Retriever
from app.service import AskService
from ragcore import collection_from_key

logger = logging.getLogger("api")


def build_services(settings: Settings) -> dict:
    """Crée tous les objets dont les routes ont besoin, une seule fois au démarrage.

    Reçoit la configuration, renvoie un dict : "keys", "ask", "documents", "ollama", "qdrant".
    Les tests remplacent ce dict par des faux objets (voir tests/conftest.py).
    """
    qdrant = QdrantClient(url=settings.qdrant_url, timeout=30)
    models = OllamaClient(
        settings.ollama_url, settings.embed_model, settings.llm_model,
        temperature=settings.llm_temperature, timeout_s=settings.ollama_timeout_s,
    )  # fmt: skip
    minio = Minio(
        settings.minio_endpoint, access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key, secure=settings.minio_secure,
    )  # fmt: skip
    return {
        "keys": KeyStore.from_file(settings.api_keys_file),
        "ask": AskService(
            Retriever(qdrant, settings.qdrant_collection, settings.prefetch_limit, settings.retrieval_mode),
            models,
            settings.score_threshold,
        ),  # fmt: skip
        "documents": DocumentService(
            qdrant,
            settings.qdrant_collection,
            MinioObjectStore(minio, settings.minio_bucket),
            settings.max_upload_mb * 1024 * 1024,
        ),  # fmt: skip
        "ollama": models,
        "qdrant": qdrant,
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Code lancé au démarrage de l'API (avant le `yield`) : logs et création des services."""
    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper(), stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")  # fmt: skip
    # Si un test a déjà mis ses faux services, on ne les écrase pas.
    if not getattr(app.state, "services", None):
        app.state.services = build_services(settings)
    yield


app = FastAPI(
    title="Souverain — API",
    version="1.0.0",
    description="Questions sur le corpus avec citations des sources, ou refus. Tout tourne en local.",
    lifespan=lifespan,
)


def services(request: Request) -> dict:
    """Dépendance FastAPI : donne aux routes le dict des services créé au démarrage."""
    return request.app.state.services


# Raccourcis de type : `svc: Services` injecte les services, `x_api_key: ApiKey` lit
# l'en-tête HTTP "X-API-Key" de la requête.
Services = Annotated[dict, Depends(services)]
ApiKey = Annotated[str | None, Header(alias="X-API-Key")]


def authorize(svc: dict, api_key: str | None, requested: list[str]) -> Access:
    """Vérifie la clé et renvoie les collections autorisées, ou répond 401 / 403.

    Transforme l'AuthError du module auth en HTTPException, que FastAPI renvoie au client.
    """
    try:
        return svc["keys"].resolve(api_key, requested)
    except AuthError as exc:
        raise HTTPException(exc.status, exc.detail) from exc


# GET /health : état de l'API et de ses dépendances, sans clé.
# Exemple de réponse : {"status": "ok", "qdrant": true, "ollama": true}.
# Utilisé par le HEALTHCHECK du Dockerfile et la sonde de Kubernetes (deploy/k8s/base/apps.yaml).
@app.get("/health")
def health(svc: Services) -> dict:
    try:
        svc["qdrant"].get_collections()
        qdrant_ok = True
    except Exception:  # noqa: BLE001 - health must never crash
        qdrant_ok = False
    return {"status": "ok", "qdrant": qdrant_ok, "ollama": svc["ollama"].ping()}


# POST /ask : la route principale. Vérifie la clé, puis passe la question à AskService.
# Exemple : {"question": "Comment le paludisme se transmet-il à l'être humain ?",
#            "collections": ["sante"]} avec l'en-tête X-API-Key.
# Si Ollama est arrêté, on répond 503 (service indisponible) au lieu d'une erreur 500.
@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, svc: Services, x_api_key: ApiKey = None) -> AskResponse:
    access = authorize(svc, x_api_key, request.collections)
    try:
        return svc["ask"].ask(request.question, access.collections, request.top_k)
    except OllamaError as exc:
        logger.error("%s", exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Local model unavailable (is Ollama running?)"
        ) from exc


# GET /documents : liste des documents indexés que la clé a le droit de voir.
# On passe [] comme collections demandées : la clé obtient toutes ses collections autorisées.
@app.get("/documents", response_model=list[DocumentInfo])
def list_documents(svc: Services, x_api_key: ApiKey = None) -> list[DocumentInfo]:
    access = authorize(svc, x_api_key, [])
    return svc["documents"].list(access.collections)


# POST /documents : dépôt d'un fichier (formulaire multipart avec "file" et "collection").
# Répond 201 tout de suite : l'indexation se fait ensuite, en arrière-plan, par le worker.
# Exemple : file=OMS_paludisme_fr.txt, collection=sante -> {"object_key": "sante/OMS_paludisme_fr.txt", ...}.
@app.post("/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(
    svc: Services,
    file: Annotated[UploadFile, File()],
    collection: Annotated[str, Form()],
    x_api_key: ApiKey = None,
) -> dict:
    # On réutilise la règle de ragcore : si "<collection>/x" ne redonne pas la même
    # collection, c'est que le nom est invalide (majuscules, espaces...).
    if collection_from_key(f"{collection}/x") != collection:
        raise HTTPException(422, "Invalid collection name (lowercase letters, digits, - and _)")
    authorize(svc, x_api_key, [collection])
    try:
        key = svc["documents"].upload(
            collection, file.filename or "", await file.read(), file.content_type or ""
        )
    except DocumentError as exc:
        raise HTTPException(exc.status, exc.detail) from exc
    return {"object_key": key, "status": "uploaded, indexing in progress"}


# DELETE /documents/{collection}/{source} : supprime un fichier de MinIO.
# Ex. : DELETE /documents/sante/OMS_paludisme_fr.txt. Répond 204 (succès, sans contenu)
# ou 404. Le worker retire ensuite les segments de Qdrant.
@app.delete("/documents/{collection}/{source}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(collection: str, source: str, svc: Services, x_api_key: ApiKey = None) -> None:
    authorize(svc, x_api_key, [collection])
    try:
        svc["documents"].delete(collection, source)
    except DocumentError as exc:
        raise HTTPException(exc.status, exc.detail) from exc
