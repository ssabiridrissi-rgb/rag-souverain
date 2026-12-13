# Tests de extract.py, chunking.py et language.py (aucun serveur nécessaire).

# pytest : le framework de tests.
import pytest

# Fonctions qui fabriquent des PDF et DOCX de test.
from tests.conftest import make_docx, make_pdf

# Découpage en chunks (ce qu'on teste).
from worker.chunking import chunk_pages, chunk_text

# Extraction du texte (ce qu'on teste).
from worker.extract import PageText, UnsupportedFormatError, clean_text, extract, is_supported

# Détection de la langue (ce qu'on teste).
from worker.language import detect_language


# Test : un PDF garde ses numéros de page, et les pages vides sont ignorées.
def test_pdf_keeps_page_numbers():
    # PDF de 3 pages, dont la 2e est vide.
    data = make_pdf(["Page une : inscription administrative.", "", "Page trois : examens."])
    # On extrait le texte.
    pages = extract("doc.pdf", data)
    # Seules les pages 1 et 3 restent.
    assert [p.page for p in pages] == [1, 3]  # page 2 vide ignorée
    # Le texte de la page 3 est bien lu.
    assert "examens" in pages[1].text


# Test : un DOCX donne un seul bloc, sans numéro de page.
def test_docx_has_no_page():
    # On extrait le texte d'un DOCX de 2 paragraphes.
    pages = extract("doc.docx", make_docx(["Premier paragraphe.", "Second paragraphe."]))
    # Un seul bloc...
    assert len(pages) == 1
    # ...sans numéro de page...
    assert pages[0].page is None
    # ...qui contient tout le texte.
    assert "Second paragraphe." in pages[0].text


# Test : un fichier texte en arabe (UTF-8) est bien décodé.
def test_txt_utf8_and_arabic():
    # Texte arabe transformé en octets UTF-8, comme un vrai fichier.
    pages = extract("loi.txt", "المادة الأولى: يحدد هذا القانون".encode())
    # Le texte décodé commence bien par le premier mot arabe.
    assert pages[0].text.startswith("المادة")


# Test : vérification des formats acceptés.
def test_unsupported_format():
    # Une image n'est pas acceptée.
    assert not is_supported("image.png")
    # Un PDF en majuscules est accepté (l'extension est mise en minuscules).
    assert is_supported("A/B/Doc.PDF")
    # extract doit lever UnsupportedFormatError...
    with pytest.raises(UnsupportedFormatError):
        # ...quand on lui donne une image.
        extract("image.png", b"x")


# Test : le nettoyage recolle les mots coupés, réduit les espaces et les lignes vides.
def test_clean_text_joins_hyphenated_words():
    # "inscrip-" + retour à la ligne + "tion" -> "inscription" ; plusieurs espaces -> un seul ;
    # 4 retours à la ligne -> 2.
    assert clean_text("inscrip-\ntion   pédagogique\n\n\n\nfin") == "inscription pédagogique\n\nfin"


# Test : les chunks respectent la taille maximum et se chevauchent.
def test_chunks_respect_size_and_overlap():
    # 60 phrases numérotées.
    sentences = [f"Phrase numéro {i} du règlement intérieur de l'université." for i in range(60)]
    # Réunies en un seul long texte.
    text = " ".join(sentences)
    # Découpage : 300 caractères maximum, 60 de chevauchement.
    chunks = chunk_text(text, size=300, overlap=60)
    # Le texte a bien été découpé en plusieurs chunks...
    assert len(chunks) > 5
    # ...qui font tous au plus 300 caractères.
    assert all(len(c) <= 300 for c in chunks)
    # chevauchement : le début de chaque chunk reprend la fin du précédent
    # Pour chaque paire de chunks voisins (précédent, suivant)...
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        # ...les 20 premiers caractères du suivant se trouvent dans le précédent.
        assert nxt[:20] in prev


# Test : on coupe de préférence entre deux paragraphes.
def test_chunks_prefer_paragraph_boundaries():
    # Deux "articles" d'environ 200 caractères, séparés par une ligne vide.
    text = "Article 1. " + "a " * 100 + "\n\nArticle 2. " + "b " * 100
    # Taille 260 : les deux articles ensemble ne tiennent pas dans un chunk.
    chunks = chunk_text(text, size=260, overlap=0)
    # Le 1er chunk commence par l'article 1...
    assert chunks[0].startswith("Article 1.")
    # ...et le 2e par l'article 2 : la coupure est bien entre les paragraphes.
    assert chunks[1].startswith("Article 2.")


# Test : un chunk ne mélange jamais deux pages, et la numérotation est continue.
def test_chunk_pages_never_cross_pages():
    # Page 1 remplie de "alpha", page 2 remplie de "beta".
    pages = [PageText(1, "alpha " * 100), PageText(2, "beta " * 100)]
    # Découpage : 200 caractères maximum, 30 de chevauchement.
    chunks = chunk_pages(pages, size=200, overlap=30)
    # Tous les chunks avec "alpha" viennent de la page 1...
    assert {c.page for c in chunks if "alpha" in c.text} == {1}
    # ...tous ceux avec "beta" viennent de la page 2...
    assert {c.page for c in chunks if "beta" in c.text} == {2}
    # ...et les numéros des chunks sont 0, 1, 2... sans trou.
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


# Test : détection de la langue.
def test_language_detection():
    # Phrase française -> "fr".
    assert detect_language("Le présent règlement fixe les conditions d'inscription des étudiants.") == "fr"
    # Phrase anglaise -> "en".
    assert detect_language("This regulation sets the conditions for the enrolment of students.") == "en"
    # Phrase arabe -> "ar".
    assert detect_language("يحدد هذا النظام شروط تسجيل الطلبة في الجامعة") == "ar"
    # Pas assez de lettres -> "unknown".
    assert detect_language("123") == "unknown"
