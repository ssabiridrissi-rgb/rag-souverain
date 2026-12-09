"""Query API: /ask (cited answers or refusal), /documents (admin), /health."""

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
    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper(), stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")  # fmt: skip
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
    return request.app.state.services


Services = Annotated[dict, Depends(services)]
ApiKey = Annotated[str | None, Header(alias="X-API-Key")]


def authorize(svc: dict, api_key: str | None, requested: list[str]) -> Access:
    try:
        return svc["keys"].resolve(api_key, requested)
    except AuthError as exc:
        raise HTTPException(exc.status, exc.detail) from exc


@app.get("/health")
def health(svc: Services) -> dict:
    try:
        svc["qdrant"].get_collections()
        qdrant_ok = True
    except Exception:  # noqa: BLE001 - health must never crash
        qdrant_ok = False
    return {"status": "ok", "qdrant": qdrant_ok, "ollama": svc["ollama"].ping()}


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


@app.get("/documents", response_model=list[DocumentInfo])
def list_documents(svc: Services, x_api_key: ApiKey = None) -> list[DocumentInfo]:
    access = authorize(svc, x_api_key, [])
    return svc["documents"].list(access.collections)


@app.post("/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(
    svc: Services,
    file: Annotated[UploadFile, File()],
    collection: Annotated[str, Form()],
    x_api_key: ApiKey = None,
) -> dict:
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


@app.delete("/documents/{collection}/{source}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(collection: str, source: str, svc: Services, x_api_key: ApiKey = None) -> None:
    authorize(svc, x_api_key, [collection])
    try:
        svc["documents"].delete(collection, source)
    except DocumentError as exc:
        raise HTTPException(exc.status, exc.detail) from exc
