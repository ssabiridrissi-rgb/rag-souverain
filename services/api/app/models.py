"""Request / response models of the /ask endpoint (contract 4.4 in docs/contrats.md)."""

from pydantic import BaseModel, Field

REFUSAL_MESSAGE = "Je ne trouve pas cette information dans les documents disponibles."


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    collections: list[str] = Field(default_factory=list, description="Empty = all allowed collections")
    top_k: int = Field(default=5, ge=1, le=20)


class Citation(BaseModel):
    id: int = Field(description="Number used in the answer, e.g. [1]")
    source: str
    page: int | None
    collection: str
    excerpt: str
    score: float


class AskResponse(BaseModel):
    answered: bool
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    latency_ms: int


class DocumentInfo(BaseModel):
    """One indexed document, as listed on the admin page."""

    source: str
    collection: str
    chunks: int
    language: str
    pages: int | None
    ingested_at: str
