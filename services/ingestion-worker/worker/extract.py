"""Text extraction for PDF, DOCX and TXT files.

PDF pages keep their page number so citations can point to the right page.
DOCX and TXT have no native pagination: they produce a single block with page=None.
"""

import io
import logging
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

import docx
import pymupdf

logger = logging.getLogger(__name__)

# Extensions des formats de documents pris en charge.
SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".txt"})


# Exception levée pour un format non pris en charge.
class UnsupportedFormatError(ValueError):
    pass


# Structure contenant le texte extrait et son numéro de page.
@dataclass(frozen=True)
class PageText:
    page: int | None
    text: str


# Récupère l'extension du fichier en minuscules.
def extension(filename: str) -> str:
    return PurePosixPath(filename).suffix.lower()


# Vérifie si le format du fichier est pris en charge.
def is_supported(filename: str) -> bool:
    return extension(filename) in SUPPORTED_EXTENSIONS


def clean_text(text: str) -> str:
    """Normalise whitespace while keeping paragraph breaks (useful for chunking)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # mots coupés en fin de ligne (PDF)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# Extrait le texte du PDF en conservant les numéros de page.
def _extract_pdf(data: bytes) -> list[PageText]:
    pages: list[PageText] = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for number, page in enumerate(doc, start=1):
            text = clean_text(page.get_text("text", sort=True))
            if text:
                pages.append(PageText(page=number, text=text))
        if doc.page_count and not pages:
            logger.warning("PDF has %d pages but no text layer (scanned?)", doc.page_count)
    return pages


# Extrait les paragraphes et les tableaux du document Word.
def _extract_docx(data: bytes) -> list[PageText]:
    document = docx.Document(io.BytesIO(data))
    blocks = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                blocks.append(" | ".join(cells))
    text = clean_text("\n\n".join(blocks))
    return [PageText(page=None, text=text)] if text else []


# Décode le fichier texte avec plusieurs encodages possibles.
def _extract_txt(data: bytes) -> list[PageText]:
    for encoding in ("utf-8-sig", "cp1256", "latin-1"):  # cp1256 = Windows arabe
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    text = clean_text(text)
    return [PageText(page=None, text=text)] if text else []


# Sélectionne la méthode d'extraction selon le format du fichier.
def extract(filename: str, data: bytes) -> list[PageText]:
    """Return the text of a document, page by page when the format has pages."""
    ext = extension(filename)
    if ext == ".pdf":
        return _extract_pdf(data)
    if ext == ".docx":
        return _extract_docx(data)
    if ext == ".txt":
        return _extract_txt(data)
    raise UnsupportedFormatError(f"Unsupported format: {ext or 'no extension'}")
