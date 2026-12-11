"""Split page texts into overlapping chunks.

Design choices (to discuss in the report):
* Sizes are in **characters** (CHUNK_SIZE, CHUNK_OVERLAP): simple, model-agnostic,
  and works the same for French, Arabic and English.
* Chunks never cross a page boundary, so every chunk has one exact page to cite.
* We cut on the most natural boundary available: paragraph, then line, then
  sentence, then word. A hard cut only happens for a single "word" longer than
  CHUNK_SIZE (very rare).
* The overlap is taken from the end of the previous chunk and snapped to a word
  boundary, so a sentence split across two chunks stays retrievable from both.
"""

import re
from dataclasses import dataclass

from worker.extract import PageText

# Séparateurs utilisés pour découper le texte par ordre de priorité.
_SEPARATORS = ("\n\n", "\n", r"(?<=[.!?؟؛])\s+", " ")


# Structure représentant un fragment de texte avec sa page et son index.
@dataclass(frozen=True)
class Chunk:
    text: str
    page: int | None
    chunk_index: int


# Découpe récursivement le texte en fragments respectant la taille maximale.
def _split(text: str, size: int, level: int = 0) -> list[str]:
    """Recursively split text into pieces of at most `size` characters."""
    if len(text) <= size:
        return [text]
    if level >= len(_SEPARATORS):
        return [text[i : i + size] for i in range(0, len(text), size)]
    sep = _SEPARATORS[level]
    parts = re.split(sep, text) if sep.startswith("(") else text.split(sep)
    joiner = " " if sep.startswith("(") else sep
    pieces: list[str] = []
    for part in parts:
        if part.strip():
            pieces.extend(_split(part, size, level + 1) if len(part) > size else [part])
    # re-join small consecutive parts so that pieces get close to `size`
    merged: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current}{joiner}{piece}" if current else piece
        if len(candidate) <= size:
            current = candidate
        else:
            if current:
                merged.append(current)
            current = piece
    if current:
        merged.append(current)
    return merged


# Récupère la fin du fragment précédent pour créer un chevauchement.
def _overlap_tail(text: str, overlap: int) -> str:
    """Last `overlap` characters of text, starting at a word boundary."""
    if overlap <= 0 or len(text) <= overlap:
        return text if overlap > 0 else ""
    tail = text[-overlap:]
    space = tail.find(" ")
    return tail[space + 1 :] if 0 <= space < len(tail) - 1 else tail


# Découpe un texte en fragments avec un chevauchement contrôlé.
def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Split one text into chunks of at most `size` chars with ~`overlap` chars of overlap."""
    text = text.strip()
    if not text:
        return []
    body_size = max(size - overlap, 1)
    bodies = _split(text, body_size)
    chunks: list[str] = []
    previous = ""
    for body in bodies:
        body = body.strip()
        if not body:
            continue
        tail = _overlap_tail(previous, overlap) if previous else ""
        chunk = f"{tail} {body}".strip() if tail else body
        chunks.append(chunk[:size] if len(chunk) > size else chunk)
        previous = body
    return chunks


# Découpe chaque page séparément et numérote les fragments du document.
def chunk_pages(pages: list[PageText], size: int, overlap: int) -> list[Chunk]:
    """Chunk every page and number chunks across the whole document."""
    chunks: list[Chunk] = []
    for page in pages:
        for text in chunk_text(page.text, size, overlap):
            chunks.append(Chunk(text=text, page=page.page, chunk_index=len(chunks)))
    return chunks
