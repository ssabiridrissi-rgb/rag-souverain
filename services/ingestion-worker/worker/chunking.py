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

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Découper le texte de chaque page en petits morceaux ("chunks").
#   Pourquoi ? Un modèle d'embedding et un LLM ne peuvent pas traiter un
#   document entier d'un coup, et la recherche est plus précise sur de petits
#   passages. Chaque chunk deviendra un point dans Qdrant.
#
#   Le "chevauchement" (overlap) : chaque chunk recommence par la fin du
#   chunk précédent, pour qu'une phrase coupée en deux reste trouvable.
# ---------------------------------------------------------------------------

# Module des expressions régulières (pour découper sur les fins de phrase).
import re

# dataclass : crée automatiquement une petite classe qui stocke des données.
from dataclasses import dataclass

# PageText : le texte d'une page, produit par extract.py (page + texte).
from worker.extract import PageText

# Séparateurs utilisés pour découper, du plus "naturel" au moins naturel :
#   1. "\n\n"  -> entre deux paragraphes
#   2. "\n"    -> entre deux lignes
#   3. regex    -> après une fin de phrase . ! ? (et ؟ ؛ = ponctuation arabe)
#                  suivie d'espaces ; (?<=...) garde la ponctuation dans la phrase
#   4. " "     -> entre deux mots
# On essaie d'abord le niveau 1 ; si un morceau reste trop long, on passe au suivant.
_SEPARATORS = ("\n\n", "\n", r"(?<=[.!?؟؛])\s+", " ")


# Un chunk = un morceau de texte prêt à être indexé.
# frozen=True : l'objet ne peut plus être modifié après sa création.
@dataclass(frozen=True)
class Chunk:
    # Le texte du chunk.
    text: str
    # Numéro de page (pour citer la source) ; None pour DOCX/TXT qui n'ont pas de pages.
    page: int | None
    # Position du chunk dans le document : 0, 1, 2... (sert à créer l'ID dans Qdrant).
    chunk_index: int


# Découpe récursivement le texte en morceaux d'au plus `size` caractères.
# `level` = quel séparateur de _SEPARATORS on utilise (0 = paragraphes).
# "Récursif" : si un morceau est encore trop long, la fonction s'appelle
# elle-même avec le séparateur suivant (level + 1).
def _split(text: str, size: int, level: int = 0) -> list[str]:
    """Recursively split text into pieces of at most `size` characters."""
    # Le texte est déjà assez court : rien à découper.
    if len(text) <= size:
        # On le renvoie tel quel, dans une liste.
        return [text]
    # Plus aucun séparateur disponible (un seul "mot" plus long que size, très rare) :
    if level >= len(_SEPARATORS):
        # on coupe brutalement tous les `size` caractères.
        return [text[i : i + size] for i in range(0, len(text), size)]
    # Le séparateur à utiliser pour ce niveau.
    sep = _SEPARATORS[level]
    # Si le séparateur commence par "(", c'est une regex (fin de phrase) -> re.split ;
    # sinon c'est un texte simple -> str.split. Résultat : la liste des morceaux.
    parts = re.split(sep, text) if sep.startswith("(") else text.split(sep)
    # Ce qu'on remettra entre deux morceaux recollés : un espace pour la regex
    # (les espaces ont été consommés par le découpage), sinon le séparateur lui-même.
    joiner = " " if sep.startswith("(") else sep
    # Liste des morceaux qui respectent tous la taille maximale.
    pieces: list[str] = []
    # Pour chaque morceau obtenu...
    for part in parts:
        # ...on ignore les morceaux vides ou faits seulement d'espaces.
        if part.strip():
            # Trop long -> on le redécoupe avec le séparateur suivant ; sinon on le garde.
            pieces.extend(_split(part, size, level + 1) if len(part) > size else [part])
    # Étape 2 : on recolle les petits morceaux voisins pour que chaque morceau
    # s'approche de `size` (sinon on aurait plein de chunks minuscules).
    # merged = résultat final.
    merged: list[str] = []
    # current = le morceau en cours de construction.
    current = ""
    # On parcourt les morceaux dans l'ordre.
    for piece in pieces:
        # On essaie d'ajouter ce morceau au morceau en cours (avec le joiner).
        candidate = f"{current}{joiner}{piece}" if current else piece
        # Si ça tient encore dans la taille maximale...
        if len(candidate) <= size:
            # ...on accepte l'ajout.
            current = candidate
        # Sinon (ça dépasserait la taille) :
        else:
            # s'il y a un morceau en cours...
            if current:
                # ...on le termine et on le range dans le résultat,
                merged.append(current)
            # puis on commence un nouveau morceau avec la pièce actuelle.
            current = piece
    # À la fin de la boucle, il reste peut-être un morceau en cours...
    if current:
        # ...on ne l'oublie pas.
        merged.append(current)
    # On renvoie la liste des morceaux recollés.
    return merged


# Récupère la fin du chunk précédent (environ `overlap` caractères) pour
# créer le chevauchement. On commence au début d'un mot pour ne pas
# garder un mot coupé en deux.
def _overlap_tail(text: str, overlap: int) -> str:
    """Last `overlap` characters of text, starting at a word boundary."""
    # Cas particuliers : pas de chevauchement demandé, ou texte plus court que l'overlap.
    if overlap <= 0 or len(text) <= overlap:
        # overlap > 0 (texte court) -> on reprend tout le texte ; overlap <= 0 -> rien.
        return text if overlap > 0 else ""
    # Les `overlap` derniers caractères du texte.
    tail = text[-overlap:]
    # Position du premier espace dans cette fin (-1 s'il n'y en a pas).
    space = tail.find(" ")
    # S'il y a un espace (et pas tout à la fin), on démarre juste après lui
    # (= au début d'un mot entier) ; sinon on garde la fin telle quelle.
    return tail[space + 1 :] if 0 <= space < len(tail) - 1 else tail


# Découpe UN texte en chunks d'au plus `size` caractères, chacun commençant
# par ~`overlap` caractères repris de la fin du chunk précédent.
# Exemple : size=1000, overlap=150 -> corps de ~850 + 150 de chevauchement.
def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Split one text into chunks of at most `size` chars with ~`overlap` chars of overlap."""
    # On enlève les espaces et retours à la ligne au début et à la fin.
    text = text.strip()
    # Texte vide...
    if not text:
        # ...donc aucun chunk.
        return []
    # Taille du "corps" de chaque chunk : on réserve la place du chevauchement
    # pour que corps + chevauchement ne dépasse pas size (minimum 1).
    body_size = max(size - overlap, 1)
    # On découpe le texte en corps de chunks.
    bodies = _split(text, body_size)
    # Liste des chunks finaux.
    chunks: list[str] = []
    # Le corps du chunk précédent (vide au départ).
    previous = ""
    # Pour chaque corps de chunk...
    for body in bodies:
        # ...on enlève les espaces au début et à la fin.
        body = body.strip()
        # S'il est vide...
        if not body:
            # ...on passe au suivant.
            continue
        # La fin du chunk précédent à recopier (rien pour le tout premier chunk).
        tail = _overlap_tail(previous, overlap) if previous else ""
        # Le chunk = fin du précédent + espace + corps actuel.
        chunk = f"{tail} {body}".strip() if tail else body
        # Sécurité : si le chunk dépasse quand même size (à cause de l'espace ajouté),
        # on le coupe à size caractères avant de l'ajouter.
        chunks.append(chunk[:size] if len(chunk) > size else chunk)
        # Ce corps servira de "précédent" pour le chunk suivant.
        previous = body
    # On renvoie tous les chunks du texte.
    return chunks


# Découpe chaque page séparément (un chunk ne traverse jamais deux pages,
# donc chaque chunk a une seule page à citer) et numérote les chunks
# du document entier : 0, 1, 2... sans recommencer à chaque page.
def chunk_pages(pages: list[PageText], size: int, overlap: int) -> list[Chunk]:
    """Chunk every page and number chunks across the whole document."""
    # Liste de tous les chunks du document.
    chunks: list[Chunk] = []
    # Pour chaque page du document...
    for page in pages:
        # ...pour chaque chunk de texte de cette page...
        for text in chunk_text(page.text, size, overlap):
            # ...on crée un Chunk avec son texte, sa page et son numéro.
            # len(chunks) = nombre de chunks déjà créés = numéro du nouveau chunk.
            chunks.append(Chunk(text=text, page=page.page, chunk_index=len(chunks)))
    # On renvoie la liste complète.
    return chunks
