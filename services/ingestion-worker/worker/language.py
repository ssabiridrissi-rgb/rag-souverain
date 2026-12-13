"""Lightweight language detection (fr / ar / en) without any external model.

Enough to tag chunks for filtering and for the evaluation by language.
"""

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Deviner la langue d'un texte (arabe, français ou anglais) avec une
#   méthode simple, sans modèle d'IA :
#     1. on compte les lettres arabes et les lettres latines ;
#     2. si c'est surtout de l'arabe -> "ar" ;
#     3. sinon on compte les petits mots très fréquents du français
#        (le, la, les...) et de l'anglais (the, and, of...) pour trancher.
#   La langue est enregistrée avec chaque chunk (filtres, évaluation par langue).
# ---------------------------------------------------------------------------

# re : expressions régulières, pour reconnaître des lettres et des mots.
import re

# Reconnaît une lettre arabe : blocs Unicode "Arabe" (U+0600 à U+06FF)
# et "Arabe supplément" (U+0750 à U+077F).
_ARABIC_CHAR = re.compile(r"[؀-ۿݐ-ݿ]")
# Reconnaît une lettre latine : A-Z, a-z, et les lettres accentuées (À à ÿ : é, è, ç...).
_LATIN_CHAR = re.compile(r"[A-Za-zÀ-ÿ]")
# Reconnaît un mot en minuscules (lettres, accents, apostrophe comme dans "l'article").
_WORD = re.compile(r"[a-zà-ÿ']+")

# Mots outils très fréquents en français (plus quelques mots juridiques).
# .split() transforme la phrase en liste de mots ; frozenset = ensemble
# non modifiable, très rapide pour tester "mot in _FR".
_FR = frozenset(
    # Première partie de la liste des mots français.
    "le la les des du de et est une un pour dans par sur au aux que qui ne pas avec "
    # Suite de la liste (les deux chaînes sont collées automatiquement par Python).
    "sont être cette ces son sa ses il elle doit selon article".split()
    # Fin de la liste des mots français.
)
# Même principe pour l'anglais : mots outils très fréquents.
_EN = frozenset(
    # Première partie de la liste des mots anglais.
    "the and of to in is are for on with that this be by as at from shall must "
    # Suite de la liste des mots anglais.
    "an or which not it article".split()
    # Fin de la liste des mots anglais.
)


# Détecte la langue dominante du texte.
# Renvoie "ar" (arabe), "fr" (français), "en" (anglais) ou "unknown" (inconnue).
def detect_language(text: str) -> str:
    """Return 'ar', 'fr', 'en' or 'unknown'."""
    # On n'analyse que les 4000 premiers caractères : suffisant et plus rapide.
    sample = text[:4000]
    # Nombre de lettres arabes dans l'échantillon.
    arabic = len(_ARABIC_CHAR.findall(sample))
    # Nombre de lettres latines dans l'échantillon.
    latin = len(_LATIN_CHAR.findall(sample))
    # Moins de 20 lettres au total (chiffres, symboles...) : pas assez pour décider...
    if arabic + latin < 20:
        # ...donc langue inconnue.
        return "unknown"
    # Plus de lettres arabes que de lettres latines...
    if arabic > latin:
        # ...c'est de l'arabe.
        return "ar"
    # Sinon, c'est du français ou de l'anglais : on extrait les mots en minuscules.
    words = _WORD.findall(sample.lower())
    # Combien de mots sont dans la liste française (True compte pour 1, False pour 0).
    fr = sum(w in _FR for w in words)
    # Combien de mots sont dans la liste anglaise.
    en = sum(w in _EN for w in words)
    # Aucun mot reconnu dans les deux listes...
    if fr == en == 0:
        # ...donc langue inconnue.
        return "unknown"
    # La langue avec le plus de mots reconnus gagne ; en cas d'égalité -> français.
    return "fr" if fr >= en else "en"
