import pytest

from app.answer import extract_citations, is_refusal, question_language, refusal
from app.auth import AuthError
from app.retrieval import Retriever, rrf_merge


def test_rrf_rewards_passages_found_by_both_searches():
    scores = rrf_merge([["a", "b", "c"], ["c", "a"]])
    assert max(scores, key=scores.get) == "a"
    assert scores["c"] > scores["b"]


def test_retrieval_filters_by_collection(retriever):
    hits = retriever.search("session de rattrapage", [1.0, 0.0, 0.0], ["sante"], top_k=5)
    assert hits and all(h.payload["collection"] == "sante" for h in hits)


def test_retrieval_puts_the_right_passage_first(retriever):
    hits = retriever.search("Quand a lieu le rattrapage ?", [1.0, 0.0, 0.0], None, top_k=3)
    assert hits[0].payload["source"] == "reglement.pdf"
    assert hits[0].dense_score > 0.99


def test_bm25_alone_finds_arabic_free_keyword(retriever):
    # far-away dense vector: only the BM25 search can bring the passage back
    hits = retriever.search("moustiques Anopheles", [0.0, 0.0, -1.0], None, top_k=3)
    assert any(h.payload["source"] == "oms_paludisme.pdf" for h in hits)


def test_dense_mode_ignores_bm25(qdrant):
    dense_only = Retriever(qdrant, "chunks_test", prefetch_limit=10, mode="dense")
    hybrid = Retriever(qdrant, "chunks_test", prefetch_limit=10, mode="hybrid")
    rattrapage_vector = [1.0, 0.0, 0.0]
    # BM25 matches "Anopheles" and lifts the malaria passage; dense alone follows the vector
    assert (
        hybrid.search("moustiques Anopheles", rattrapage_vector, None, 1)[0].payload["source"]
        == "oms_paludisme.pdf"
    )
    assert (
        dense_only.search("moustiques Anopheles", rattrapage_vector, None, 1)[0].payload["source"]
        == "reglement.pdf"
    )


def test_auth_rules(keys):
    assert keys.resolve("admin", []).collections is None
    assert keys.resolve("admin", ["climat"]).collections == ["climat"]
    assert keys.resolve("student", []).collections == ["reglement"]
    assert keys.resolve("student", ["reglement", "sante"]).collections == ["reglement"]
    with pytest.raises(AuthError) as e401:
        keys.resolve("nope", [])
    assert e401.value.status == 401
    with pytest.raises(AuthError) as e403:
        keys.resolve("student", ["sante"])
    assert e403.value.status == 403


def test_question_language():
    assert question_language("كيف تنتقل الملاريا؟") == "ar"
    assert question_language("What is malaria?") == "en"
    assert question_language("Comment se transmet le paludisme ?") == "fr"


def test_refusal_detection():
    assert is_refusal(refusal("fr"), "fr")
    assert is_refusal("", "fr")
    assert not is_refusal("Le rattrapage a lieu en juillet [1].", "fr")


def test_citations_keep_only_valid_numbers(retriever):
    hits = retriever.search("rattrapage", [1.0, 0.0, 0.0], None, top_k=2)
    cites = extract_citations("Réponse [1]. Encore [1][2]. Faux [9].", hits)
    assert [c.id for c in cites] == [1, 2]
    assert cites[0].source == hits[0].payload["source"]
