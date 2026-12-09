"""Prompt construction, refusal messages and citation extraction."""

import re

from app.models import Citation
from app.retrieval import Hit

_ARABIC = re.compile(r"[؀-ۿ]")
_CITE = re.compile(r"\[(\d{1,2})\]")
EXCERPT_CHARS = 320

REFUSALS = {
    "fr": "Je ne trouve pas cette information dans les documents disponibles.",
    "ar": "لا أجد هذه المعلومة في الوثائق المتاحة.",
    "en": "I cannot find this information in the available documents.",
}
LANGUAGE_NAMES = {"fr": "français", "ar": "arabe", "en": "anglais"}
_EN_HINT = re.compile(r"\b(what|how|why|when|which|who|is|are|does|do)\b", re.IGNORECASE)


def question_language(question: str) -> str:
    if _ARABIC.search(question):
        return "ar"
    return "en" if _EN_HINT.match(question.strip()) else "fr"


def refusal(lang: str) -> str:
    return REFUSALS.get(lang, REFUSALS["fr"])


SYSTEM_PROMPT = """Tu es un assistant documentaire. Règles strictes :
1. Réponds UNIQUEMENT à partir des extraits numérotés fournis. N'utilise aucune connaissance extérieure.
2. Après chaque phrase, cite le ou les extraits utilisés entre crochets, par exemple [1] ou [2][3].
3. Si les extraits ne permettent pas de répondre, réponds exactement et uniquement : {refusal}
4. Réponds en {language}, en 2 à 5 phrases."""


def build_prompt(question: str, hits: list[Hit], lang: str) -> tuple[str, str]:
    system = SYSTEM_PROMPT.format(refusal=refusal(lang), language=LANGUAGE_NAMES.get(lang, "français"))
    blocks = []
    for i, hit in enumerate(hits, start=1):
        page = hit.payload.get("page")
        where = f"{hit.payload.get('source', '?')}" + (f", page {page}" if page else "")
        blocks.append(f"[{i}] ({where})\n{hit.payload.get('text', '').strip()}")
    user = "Extraits :\n\n" + "\n\n".join(blocks) + f"\n\nQuestion : {question}"
    return system, user


def is_refusal(answer: str, lang: str) -> bool:
    text = answer.strip().rstrip(".").lower()
    return (
        not text
        or any(r.rstrip(".").lower() in text for r in REFUSALS.values())
        or (refusal(lang).rstrip(".").lower() in text)
    )


def extract_citations(answer: str, hits: list[Hit]) -> list[Citation]:
    """Citations actually used in the answer, in order of first appearance."""
    seen: list[int] = []
    for match in _CITE.finditer(answer):
        n = int(match.group(1))
        if 1 <= n <= len(hits) and n not in seen:
            seen.append(n)
    citations = []
    for n in seen:
        p = hits[n - 1].payload
        text = " ".join(str(p.get("text", "")).split())
        citations.append(
            Citation(
                id=n,
                source=p.get("source", "?"),
                page=p.get("page"),
                collection=p.get("collection", "?"),
                excerpt=text[:EXCERPT_CHARS] + ("…" if len(text) > EXCERPT_CHARS else ""),
                score=round(hits[n - 1].dense_score, 3),
            )
        )
    return citations
