from ragcore import (
    collection_from_key,
    doc_id_from_key,
    encode_document,
    encode_query,
    normalize,
    point_id,
    tokenize,
)
from ragcore.sparse import term_index


def test_doc_id_is_stable_sha256():
    a = doc_id_from_key("reglement/reglement_2026.pdf")
    assert a == doc_id_from_key("reglement/reglement_2026.pdf")
    assert len(a) == 64
    assert a != doc_id_from_key("reglement/autre.pdf")


def test_point_id_is_deterministic_uuid():
    doc = doc_id_from_key("a/b.pdf")
    first, second = point_id(doc, 3), point_id(doc, 3)
    assert first == second
    assert point_id(doc, 3) != point_id(doc, 4)


def test_collection_from_key():
    assert collection_from_key("reglement/reglement_2026.pdf") == "reglement"
    assert collection_from_key("juridique/sous/dossier/code.pdf") == "juridique"
    assert collection_from_key("fichier_a_la_racine.pdf") is None
    assert collection_from_key("Reglement/x.pdf") is None  # majuscules refusées
    assert collection_from_key("reglement/") is None


def test_normalize_french_accents():
    assert normalize("Étudiant RÉINSCRIPTION à l'école") == "etudiant reinscription a l'ecole"


def test_normalize_arabic_diacritics_and_letters():
    # "الطَّالِبُ" avec tashkeel -> sans tashkeel ; alef hamza unifié
    assert normalize("الطَّالِبُ") == "الطالب"
    assert normalize("أستاذ") == normalize("استاذ")
    assert normalize("جامعة") == "جامعه"


def test_tokenize_removes_stopwords_keeps_article_numbers():
    tokens = tokenize("L'article 12 du règlement des examens")
    assert "article" in tokens
    assert "12" in tokens
    assert "reglement" in tokens
    assert "du" not in tokens and "des" not in tokens


def test_sparse_query_matches_document_terms():
    doc = encode_document("La procédure de rattrapage des examens est décrite ici.")
    query = encode_query("Quelle est la procedure de RATTRAPAGE ?")
    shared = set(doc.indices) & set(query.indices)
    assert term_index("rattrapage") in shared
    assert term_index("procedure") in shared
    assert all(v == 1.0 for v in query.values)


def test_sparse_tf_saturates():
    once = encode_document("absence")
    many = encode_document("absence " * 10)
    idx = term_index("absence")
    w1 = once.values[once.indices.index(idx)]
    w10 = many.values[many.indices.index(idx)]
    assert w10 > w1
    assert w10 < 2.2 + 1e-9  # borne k1 + 1


def test_sparse_empty_text():
    assert encode_document("   ").is_empty()
    assert encode_query("le la les").is_empty()


def test_arabic_normalization_can_be_turned_off(monkeypatch):
    assert normalize("إِنَّ") == normalize("ان")
    monkeypatch.setenv("ARABIC_NORMALIZE", "0")
    assert normalize("إِنَّ") != normalize("ان")
