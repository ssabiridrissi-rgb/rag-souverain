"""Contrôle d'accès par clé d'API et par collection (contrat 4.4).

Appelé par : `app.main` (fonction `authorize`, au début de chaque route protégée).
Appelle : seulement json et pathlib. Le fichier des clés associe chaque clé aux
collections qu'elle peut interroger :

    {"dev-admin-key": {"name": "admin", "collections": ["*"]},
     "dev-student-key": {"name": "etudiant", "collections": ["climat"]}}

"*" veut dire toutes les collections.
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

ALL = "*"


class AuthError(Exception):
    """Erreur d'accès avec son code HTTP : 401 (clé absente ou fausse) ou 403 (collection interdite)."""

    def __init__(self, status: int, detail: str) -> None:
        """Garde le code HTTP et le message, que `app.main` transforme en réponse HTTP."""
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class Access:
    """Ce qu'une requête a le droit de lire. `collections=None` veut dire : aucune restriction.

    Exemple : Access(name="etudiant", collections=["climat"]).
    """

    name: str
    collections: list[str] | None


class KeyStore:
    """Les clés d'API chargées en mémoire, et la règle qui décide de l'accès."""

    def __init__(self, keys: dict[str, dict]) -> None:
        """Reçoit le contenu du fichier des clés (un dict clé -> {name, collections})."""
        self._keys = keys

    @classmethod
    def from_file(cls, path: str) -> "KeyStore":
        """Charge les clés depuis le fichier JSON (API_KEYS_FILE).

        Si le fichier n'existe pas, on démarre quand même mais avec zéro clé :
        toutes les requêtes seront refusées (401). C'est plus sûr que d'ouvrir l'accès.
        """
        file = Path(path)
        if not file.exists():
            logger.warning("API keys file %s not found: every request will be refused", path)
            return cls({})
        return cls(json.loads(file.read_text(encoding="utf-8")))

    def resolve(self, api_key: str | None, requested: list[str]) -> Access:
        """Croise les collections demandées avec celles que la clé autorise.

        Reçoit la clé (en-tête X-API-Key) et les collections demandées. Renvoie un Access.
        Exemples avec la clé étudiant (collections ["climat"]) :
        - demande [] -> ["climat"] (tout ce qui est autorisé) ;
        - demande ["climat", "sante"] -> ["climat"] (on garde l'intersection) ;
        - demande ["sante"] -> erreur 403.
        """
        if not api_key or api_key not in self._keys:
            raise AuthError(401, "Missing or invalid X-API-Key header")
        entry = self._keys[api_key]
        allowed = list(entry.get("collections", []))
        name = entry.get("name", "anonymous")
        # Clé admin ("*") : elle a droit à ce qu'elle demande. Si elle ne demande rien,
        # None = pas de filtre du tout, donc toutes les collections.
        if ALL in allowed:
            return Access(name, sorted(set(requested)) or None)
        # sorted(set(...)) : enlève les doublons et donne toujours le même ordre.
        granted = sorted(set(requested) & set(allowed)) if requested else sorted(allowed)
        if not granted:
            raise AuthError(403, "This key gives access to none of the requested collections")
        return Access(name, granted)
