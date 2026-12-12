"""Le traitement de /ask : chercher, vérifier le seuil, générer, citer, ou refuser.

Appelé par : la route /ask de `app.main`. Appelle : `app.retrieval` (recherche),
`app.ollama` (embedding + LLM) et `app.answer` (prompt, refus, citations).
"""

import logging
import time

from app.answer import build_prompt, extract_citations, is_refusal, question_language, refusal
from app.models import AskResponse
from app.ollama import LanguageModels
from app.retrieval import Retriever

logger = logging.getLogger(__name__)


class AskService:
    """Répond à une question avec des citations, ou refuse (deux refus possibles)."""

    def __init__(self, retriever: Retriever, models: LanguageModels, score_threshold: float) -> None:
        """Reçoit le moteur de recherche, les modèles (Ollama) et le seuil de refus (0,55)."""
        self.retriever = retriever
        self.models = models
        self.score_threshold = score_threshold

    def ask(self, question: str, collections: list[str] | None, top_k: int) -> AskResponse:
        """Traite une question de bout en bout et renvoie la réponse de l'API.

        Reçoit la question, les collections autorisées (None = toutes) et top_k.
        Exemples :
        - "Comment le paludisme se transmet-il à l'être humain ?" -> réponse citée,
          ex. "... par la piqûre de moustiques anophèles femelles infectés [1]." ;
        - une question hors corpus -> refus "Je ne trouve pas cette information...".
        """
        started = time.perf_counter()
        # On répond (et on refuse) dans la langue de la question.
        lang = question_language(question)

        # Petite fonction interne : construit la réponse en calculant la latence à la fin.
        def done(answered: bool, answer: str, citations=None) -> AskResponse:
            """Construit l'AskResponse avec le temps écoulé depuis le début, en millisecondes."""
            ms = int((time.perf_counter() - started) * 1000)
            return AskResponse(answered=answered, answer=answer, citations=citations or [], latency_ms=ms)

        hits = self.retriever.search(question, self.models.embed(question), collections, top_k)
        # On juge sur le score dense (cosinus) et pas sur le score RRF : RRF ne dit que
        # le rang, pas si le passage est vraiment proche de la question.
        best = max((h.dense_score for h in hits), default=0.0)

        # Refus 1 : rien d'assez proche (meilleur score < 0,55) -> on n'appelle même pas le LLM.
        # C'est plus rapide, et le LLM ne peut pas inventer une réponse.
        if not hits or best < self.score_threshold:
            logger.info("Refused before generation (best dense score %.3f)", best)
            return done(False, refusal(lang))

        system, user = build_prompt(question, hits, lang)
        answer = self.models.chat(system, user)
        citations = extract_citations(answer, hits)

        # Refus 2 : le LLM dit que les extraits ne répondent pas, ou il ne cite rien
        # (une réponse sans source n'est pas fiable, on ne la montre pas).
        if is_refusal(answer, lang) or not citations:
            logger.info("Refused after generation (citations: %d)", len(citations))
            return done(False, refusal(lang))
        return done(True, answer, citations)
