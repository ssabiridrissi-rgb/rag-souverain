"""Modèles de requête et de réponse de l'API (contrat 4.4).

Appelé par : `app.main` (validation des requêtes, format des réponses), `app.service`
et `app.answer`. Appelle : Pydantic.
Les classes ci-dessous sont commentées avec # et non avec des docstrings : FastAPI
recopie la docstring d'un modèle dans /openapi.json, et on ne veut pas changer ce schéma.
"""

from pydantic import BaseModel, Field

REFUSAL_MESSAGE = "Je ne trouve pas cette information dans les documents disponibles."


# Corps de la requête POST /ask. Pydantic la valide : si elle est invalide, FastAPI
# répond 422 tout seul. Exemple :
#   {"question": "Comment le paludisme se transmet-il à l'être humain ?",
#    "collections": ["sante"], "top_k": 5}
# question : entre 3 et 2000 caractères. collections : liste vide = toutes celles
# autorisées par la clé. top_k : nombre de passages donnés au LLM (1 à 20).
class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    collections: list[str] = Field(default_factory=list, description="Empty = all allowed collections")
    top_k: int = Field(default=5, ge=1, le=20)


# Une source citée dans la réponse. Exemple :
#   {"id": 1, "source": "OMS_paludisme_fr.txt", "page": null, "collection": "sante",
#    "excerpt": "Le paludisme est ...", "score": 0.82}
# id = le numéro [1] écrit dans la réponse ; score = similarité cosinus du passage.
class Citation(BaseModel):
    id: int = Field(description="Number used in the answer, e.g. [1]")
    source: str
    page: int | None
    collection: str
    excerpt: str
    score: float


# Réponse de POST /ask. answered=False pour un refus : la réponse contient alors le
# message de refus et la liste des citations est vide. latency_ms = temps total en ms.
class AskResponse(BaseModel):
    answered: bool
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    latency_ms: int


# Un document indexé, tel qu'il est affiché sur la page d'administration (GET /documents).
# La docstring anglaise est gardée telle quelle : elle apparaît dans /openapi.json.
class DocumentInfo(BaseModel):
    """One indexed document, as listed on the admin page."""

    source: str
    collection: str
    chunks: int
    language: str
    # Numéro de la dernière page vue (None pour un TXT ou un DOCX).
    pages: int | None
    ingested_at: str
