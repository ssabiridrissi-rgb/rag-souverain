"""Text normalisation and tokenisation shared by indexing and querying.

Both sides MUST use these functions, otherwise sparse (BM25) matching breaks.
"""

import os
import re
import unicodedata

# Arabic diacritics (tashkeel) and tatweel are noise for lexical matching.
# Identifie les signes diacritiques arabes et le tatweel à retirer.
_ARABIC_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
# Définit les variantes de lettres arabes à harmoniser.
_ARABIC_LETTER_MAP = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ة": "ه",
        "ؤ": "و",
        "ئ": "ي",
    }
)
# Définit l'expression régulière utilisée pour extraire les tokens.
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

# Very common words in our three languages. Removing them keeps sparse vectors
# focused on content words. Kept short on purpose: BM25 IDF already down-weights
# frequent terms, this list only removes the worst offenders.
# Regroupe les mots fréquents à exclure de la recherche lexicale.
STOPWORDS: frozenset[str] = frozenset(
    {
        # fr
        "le", "la", "les", "un", "une", "des", "du", "de", "et", "ou", "a", "au", "aux",
        "en", "dans", "par", "pour", "sur", "est", "sont", "que", "qui", "quoi", "ce",
        "cet", "cette", "ces", "se", "sa", "son", "ses", "il", "elle", "ils", "elles",
        "ne", "pas", "plus", "avec", "l", "d", "j", "qu", "n", "s", "c", "y",
        # en
        "the", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "was",
        "be", "by", "with", "as", "at", "it", "this", "that", "from", "what", "which",
        # ar (après normalisation)
        "في", "من", "علي", "الي", "عن", "ان", "او", "و", "ما", "هذا", "هذه", "التي",
        "الذي", "مع", "كل", "لا", "هو", "هي",
    }
)  # fmt: skip


# Vérifie si les traitements spécifiques à l'arabe sont activés.
def arabic_normalization_enabled() -> bool:
    """ARABIC_NORMALIZE=0 turns the Arabic-specific steps off (evaluation, experiment 5).

    The worker and the API read the same .env, so both sides stay consistent; changing the
    value requires a full re-indexing, like any other change in ragcore.
    """
    return os.environ.get("ARABIC_NORMALIZE", "1").strip().lower() not in {"0", "false", "no", "off"}


# Normalise le texte avant son utilisation dans la recherche.
def normalize(text: str) -> str:
    """Lowercase, strip Latin accents and Arabic diacritics, unify Arabic letter variants."""
    text = unicodedata.normalize("NFKC", text).lower()
    if arabic_normalization_enabled():
        text = _ARABIC_DIACRITICS.sub("", text)
        text = text.translate(_ARABIC_LETTER_MAP)
    decomposed = unicodedata.normalize("NFD", text)
    without_marks = "".join(ch for ch in decomposed if not (unicodedata.combining(ch) and ord(ch) < 0x0600))
    return unicodedata.normalize("NFC", without_marks)


# Transforme le texte normalisé en une liste de tokens utiles.
def tokenize(text: str) -> list[str]:
    """Return normalised content tokens (stopwords and 1-char tokens removed)."""
    return [tok for tok in _TOKEN_RE.findall(normalize(text)) if _keep(tok)]


# Filtre les tokens trop courts et les mots présents dans STOPWORDS.
def _keep(tok: str) -> bool:
    # Numbers of 2+ digits (article numbers, years) matter in regulations: keep them.
    if len(tok) < 2:
        return False
    return tok.isdigit() or tok not in STOPWORDS
