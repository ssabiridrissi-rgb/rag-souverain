"""Text extraction for PDF, DOCX and TXT files.

PDF pages keep their page number so citations can point to the right page.
DOCX and TXT have no native pagination: they produce a single block with page=None.
"""

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Première étape du worker : lire un fichier (PDF, DOCX ou TXT) reçu sous
#   forme d'octets (bytes) et en sortir du texte propre, page par page.
#   Ce texte sera ensuite découpé en chunks par chunking.py.
# ---------------------------------------------------------------------------

# io : permet de traiter des octets en mémoire comme un fichier (pour python-docx).
import io

# logging : pour écrire des messages d'avertissement dans les logs.
import logging

# re : expressions régulières, utilisées pour nettoyer le texte.
import re

# dataclass : crée automatiquement une petite classe de données.
from dataclasses import dataclass

# PurePosixPath : manipule un nom de fichier (ici pour lire son extension).
from pathlib import PurePosixPath

# docx (librairie python-docx) : lit les fichiers Word .docx.
import docx

# pymupdf : lit les fichiers PDF et en extrait le texte.
import pymupdf

# Logger propre à ce module (les messages afficheront "worker.extract").
logger = logging.getLogger(__name__)

# Extensions des formats pris en charge.
# frozenset = ensemble non modifiable ; tester "x in ..." y est très rapide.
SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".txt"})


# Erreur levée quand on reçoit un format non pris en charge (ex. .xlsx).
# Elle hérite de ValueError, donc un "except ValueError" l'attrape aussi.
class UnsupportedFormatError(ValueError):
    # Aucun code en plus : la classe sert seulement à nommer ce type d'erreur.
    pass


# Le texte d'une page. frozen=True : l'objet ne peut plus être modifié.
@dataclass(frozen=True)
class PageText:
    # Numéro de page (1, 2, 3...) pour les PDF ; None pour DOCX et TXT.
    page: int | None
    # Le texte nettoyé de la page.
    text: str


# Renvoie l'extension du fichier en minuscules.
# Ex. "docs/Rapport.PDF" -> ".pdf" ; pas d'extension -> "".
def extension(filename: str) -> str:
    # .suffix = la partie après le dernier point ; .lower() = en minuscules.
    return PurePosixPath(filename).suffix.lower()


# Renvoie True si le format du fichier est pris en charge, sinon False.
def is_supported(filename: str) -> bool:
    # On regarde simplement si l'extension est dans la liste autorisée.
    return extension(filename) in SUPPORTED_EXTENSIONS


# Nettoie les espaces du texte tout en gardant les sauts de paragraphe
# (chunking.py s'en sert pour couper aux endroits naturels).
def clean_text(text: str) -> str:
    """Normalise whitespace while keeping paragraph breaks (useful for chunking)."""
    # Met toutes les fins de ligne au format "\n" (Windows "\r\n" et ancien Mac "\r"),
    # puis remplace l'espace insécable (invisible, fréquent dans les PDF) par un espace normal.
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    # Recolle les mots coupés par un tiret en fin de ligne : "docu-\nment" -> "document".
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # mots coupés en fin de ligne (PDF)
    # Remplace plusieurs espaces/tabulations à la suite par un seul espace.
    text = re.sub(r"[ \t]+", " ", text)
    # Enlève les espaces juste avant et juste après chaque retour à la ligne.
    # (ligne par ligne plutôt qu'avec une regex " *\n *", plus lente sur les longs textes)
    text = "\n".join(line.strip(" ") for line in text.split("\n"))
    # 3 retours à la ligne ou plus -> 2 (= un seul saut de paragraphe).
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Enlève les espaces au début et à la fin, puis renvoie le texte propre.
    return text.strip()


# Extrait le texte d'un PDF page par page, en gardant les numéros de page
# (pour que les réponses puissent citer la bonne page).
def _extract_pdf(data: bytes) -> list[PageText]:
    # Liste des pages qui contiennent du texte.
    pages: list[PageText] = []
    # Ouvre le PDF directement depuis les octets en mémoire (pas besoin de fichier
    # sur le disque) ; "with" garantit qu'il sera bien fermé à la fin.
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        # Parcourt les pages ; enumerate(..., start=1) donne leur numéro à partir de 1.
        for number, page in enumerate(doc, start=1):
            # Lit le texte de la page ; sort=True le remet dans l'ordre de lecture
            # (de haut en bas, de gauche à droite) ; puis on le nettoie.
            text = clean_text(page.get_text("text", sort=True))
            # On ne garde que les pages qui ont du texte (pas les pages vides)...
            if text:
                # ...avec leur numéro de page.
                pages.append(PageText(page=number, text=text))
        # Le PDF a des pages mais aucune ne contient de texte : c'est sûrement
        # un document scanné (des images). Sans OCR, on ne peut rien lire.
        if doc.page_count and not pages:
            # On le signale dans les logs pour comprendre pourquoi rien n'est indexé.
            logger.warning("PDF has %d pages but no text layer (scanned?)", doc.page_count)
    # Renvoie les pages trouvées (liste vide si aucune).
    return pages


# Extrait le texte d'un document Word : les paragraphes, puis les tableaux.
# Un .docx n'a pas de vraies pages, donc tout est renvoyé en un seul bloc.
def _extract_docx(data: bytes) -> list[PageText]:
    # Ouvre le .docx depuis les octets (BytesIO le fait passer pour un fichier).
    document = docx.Document(io.BytesIO(data))
    # Récupère le texte de chaque paragraphe non vide.
    blocks = [p.text for p in document.paragraphs if p.text.strip()]
    # Puis, pour chaque tableau du document...
    for table in document.tables:
        # ...pour chaque ligne du tableau...
        for row in table.rows:
            # ...on récupère le texte des cellules non vides...
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            # ...et si la ligne contient quelque chose...
            if cells:
                # ...on l'ajoute sous la forme "cellule 1 | cellule 2 | ...".
                blocks.append(" | ".join(cells))
    # Réunit tous les blocs séparés par une ligne vide (= paragraphes) et nettoie.
    text = clean_text("\n\n".join(blocks))
    # Un seul bloc sans numéro de page, ou une liste vide si le document est vide.
    return [PageText(page=None, text=text)] if text else []


# Lit un fichier texte brut. On ne connaît pas son encodage, donc on
# essaie plusieurs encodages jusqu'à ce qu'un fonctionne.
def _extract_txt(data: bytes) -> list[PageText]:
    # Ordre d'essai : UTF-8 ("-sig" enlève le BOM éventuel), puis Windows arabe,
    # puis latin-1 qui accepte n'importe quel octet (il ne peut jamais échouer).
    for encoding in ("utf-8-sig", "cp1256", "latin-1"):  # cp1256 = Windows arabe
        # On tente le décodage...
        try:
            # ...octets -> texte avec cet encodage...
            text = data.decode(encoding)
            # ...ça a marché : on sort de la boucle.
            break
        # Si l'encodage ne convient pas...
        except UnicodeDecodeError:
            # ...on essaie le suivant.
            continue
    # Nettoie le texte décodé.
    text = clean_text(text)
    # Un seul bloc sans numéro de page, ou une liste vide si le fichier est vide.
    return [PageText(page=None, text=text)] if text else []


# Point d'entrée du module : choisit la bonne méthode d'extraction selon
# l'extension du fichier. filename = nom du fichier ; data = son contenu en octets.
def extract(filename: str, data: bytes) -> list[PageText]:
    """Return the text of a document, page by page when the format has pages."""
    # Extension du fichier en minuscules (ex. ".pdf").
    ext = extension(filename)
    # Fichier PDF...
    if ext == ".pdf":
        # ...extraction page par page.
        return _extract_pdf(data)
    # Fichier Word...
    if ext == ".docx":
        # ...extraction des paragraphes et tableaux.
        return _extract_docx(data)
    # Fichier texte...
    if ext == ".txt":
        # ...décodage du texte brut.
        return _extract_txt(data)
    # Aucun format reconnu : on lève une erreur avec l'extension (ou "no extension").
    raise UnsupportedFormatError(f"Unsupported format: {ext or 'no extension'}")
