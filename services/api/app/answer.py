"""Construction du prompt, messages de refus et extraction des citations.

Appelé par : `app.service`. Appelle : seulement `re`, plus les types Citation et Hit.
C'est ici qu'on dit au LLM de répondre uniquement avec les extraits et de les citer.
"""

import re

from app.models import Citation
from app.retrieval import Hit

# N'importe quelle lettre arabe (bloc Unicode "Arabic").
_ARABIC = re.compile(r"[؀-ۿ]")
# Une citation dans la réponse : [1], [2]... (un ou deux chiffres entre crochets).
_CITE = re.compile(r"\[(\d{1,2})\]")
# Longueur max de l'extrait montré sous la réponse : assez pour vérifier, sans tout afficher.
EXCERPT_CHARS = 320

# Le même refus dans les trois langues : on refuse dans la langue de la question.
REFUSALS = {
    "fr": "Je ne trouve pas cette information dans les documents disponibles.",
    "ar": "لا أجد هذه المعلومة في الوثائق المتاحة.",
    "en": "I cannot find this information in the available documents.",
}
LANGUAGE_NAMES = {"fr": "français", "ar": "arabe", "en": "anglais"}
# Une question anglaise commence presque toujours par un de ces mots (What is...?).
_EN_HINT = re.compile(r"\b(what|how|why|when|which|who|is|are|does|do)\b", re.IGNORECASE)


def question_language(question: str) -> str:
    """Devine la langue de la question : "ar", "en" ou "fr" (par défaut).

    Exemples : "كيف تنتقل الملاريا؟" -> "ar" ; "What is malaria?" -> "en" ;
    "Comment le paludisme se transmet-il à l'être humain ?" -> "fr".
    """
    # Une seule lettre arabe suffit : nos questions ne mélangent pas l'arabe et le latin.
    if _ARABIC.search(question):
        return "ar"
    # match (et pas search) : on regarde seulement le PREMIER mot de la question.
    return "en" if _EN_HINT.match(question.strip()) else "fr"


def refusal(lang: str) -> str:
    """Renvoie le message de refus dans la langue donnée (le français si la langue est inconnue)."""
    return REFUSALS.get(lang, REFUSALS["fr"])


# Les règles données au LLM. {refusal} et {language} sont remplis par build_prompt.
# La règle 3 lui donne la phrase EXACTE de refus, pour qu'on puisse la reconnaître ensuite.
SYSTEM_PROMPT = """Tu es un assistant documentaire. Règles strictes :
1. Réponds UNIQUEMENT à partir des extraits numérotés fournis. N'utilise aucune connaissance extérieure.
2. Après chaque phrase, cite le ou les extraits utilisés entre crochets, par exemple [1] ou [2][3].
3. Si les extraits ne permettent pas de répondre, réponds exactement et uniquement : {refusal}
4. Réponds en {language}, en 2 à 5 phrases."""


def build_prompt(question: str, hits: list[Hit], lang: str) -> tuple[str, str]:
    """Construit les deux messages envoyés au LLM : (système, utilisateur).

    Le message utilisateur contient les extraits numérotés, puis la question. Exemple :
        Extraits :

        [1] (OMS_paludisme_fr.txt)
        Le paludisme est une maladie potentiellement mortelle...

        Question : Comment le paludisme se transmet-il à l'être humain ?
    Le numéro [1] est celui que le LLM doit recopier pour citer sa source.
    """
    system = SYSTEM_PROMPT.format(refusal=refusal(lang), language=LANGUAGE_NAMES.get(lang, "français"))
    blocks = []
    for i, hit in enumerate(hits, start=1):
        page = hit.payload.get("page")
        # La page n'est ajoutée que si elle existe (PDF) : un TXT n'a pas de page.
        where = f"{hit.payload.get('source', '?')}" + (f", page {page}" if page else "")
        blocks.append(f"[{i}] ({where})\n{hit.payload.get('text', '').strip()}")
    user = "Extraits :\n\n" + "\n\n".join(blocks) + f"\n\nQuestion : {question}"
    return system, user


def is_refusal(answer: str, lang: str) -> bool:
    """Dit si la réponse du LLM est un refus (ou est vide).

    On cherche la phrase de refus DANS la réponse (pas une égalité exacte) : le LLM
    ajoute parfois quelques mots autour. On teste les trois langues, au cas où il ne
    répondrait pas dans la langue demandée.
    """
    # On enlève le point final et les majuscules pour comparer plus souplement.
    text = answer.strip().rstrip(".").lower()
    return (
        not text
        or any(r.rstrip(".").lower() in text for r in REFUSALS.values())
        or (refusal(lang).rstrip(".").lower() in text)
    )


def extract_citations(answer: str, hits: list[Hit]) -> list[Citation]:
    """Renvoie les citations vraiment utilisées dans la réponse, dans l'ordre où elles apparaissent.

    Exemple avec 2 passages : "Réponse [1]. Encore [1][2]. Faux [9]." -> citations [1, 2].
    [1] n'est compté qu'une fois, et [9] est ignoré car il n'y a pas de 9e passage
    (le LLM a inventé ce numéro).
    """
    seen: list[int] = []
    for match in _CITE.finditer(answer):
        n = int(match.group(1))
        if 1 <= n <= len(hits) and n not in seen:
            seen.append(n)
    citations = []
    for n in seen:
        # Les numéros commencent à 1 dans le prompt, mais les listes Python commencent à 0.
        p = hits[n - 1].payload
        # split() puis join : remplace tous les sauts de ligne et espaces multiples par une espace.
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
