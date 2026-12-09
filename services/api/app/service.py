"""The /ask pipeline: retrieve, check the threshold, generate, cite — or refuse."""

import logging
import time

from app.answer import build_prompt, extract_citations, is_refusal, question_language, refusal
from app.models import AskResponse
from app.ollama import LanguageModels
from app.retrieval import Retriever

logger = logging.getLogger(__name__)


class AskService:
    def __init__(self, retriever: Retriever, models: LanguageModels, score_threshold: float) -> None:
        self.retriever = retriever
        self.models = models
        self.score_threshold = score_threshold

    def ask(self, question: str, collections: list[str] | None, top_k: int) -> AskResponse:
        started = time.perf_counter()
        lang = question_language(question)

        def done(answered: bool, answer: str, citations=None) -> AskResponse:
            ms = int((time.perf_counter() - started) * 1000)
            return AskResponse(answered=answered, answer=answer, citations=citations or [], latency_ms=ms)

        hits = self.retriever.search(question, self.models.embed(question), collections, top_k)
        best = max((h.dense_score for h in hits), default=0.0)

        # Refusal 1: nothing close enough -> do not even call the LLM.
        if not hits or best < self.score_threshold:
            logger.info("Refused before generation (best dense score %.3f)", best)
            return done(False, refusal(lang))

        system, user = build_prompt(question, hits, lang)
        answer = self.models.chat(system, user)
        citations = extract_citations(answer, hits)

        # Refusal 2: the LLM says the passages do not answer, or cites nothing (ungrounded answer).
        if is_refusal(answer, lang) or not citations:
            logger.info("Refused after generation (citations: %d)", len(citations))
            return done(False, refusal(lang))
        return done(True, answer, citations)
