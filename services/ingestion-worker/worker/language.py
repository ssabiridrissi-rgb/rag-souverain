"""Lightweight language detection (fr / ar / en) without any external model.

Enough to tag chunks for filtering and for the evaluation by language.
"""

import re

_ARABIC_CHAR = re.compile(r"[؀-ۿݐ-ݿ]")
_LATIN_CHAR = re.compile(r"[A-Za-zÀ-ÿ]")
_WORD = re.compile(r"[a-zà-ÿ']+")

_FR = frozenset(
    "le la les des du de et est une un pour dans par sur au aux que qui ne pas avec "
    "sont être cette ces son sa ses il elle doit selon article".split()
)
_EN = frozenset(
    "the and of to in is are for on with that this be by as at from shall must "
    "an or which not it article".split()
)


# Détecte la langue dominante du texte : arabe, français ou anglais.
def detect_language(text: str) -> str:
    """Return 'ar', 'fr', 'en' or 'unknown'."""
    sample = text[:4000]
    arabic = len(_ARABIC_CHAR.findall(sample))
    latin = len(_LATIN_CHAR.findall(sample))
    if arabic + latin < 20:
        return "unknown"
    if arabic > latin:
        return "ar"
    words = _WORD.findall(sample.lower())
    fr = sum(w in _FR for w in words)
    en = sum(w in _EN for w in words)
    if fr == en == 0:
        return "unknown"
    return "fr" if fr >= en else "en"
