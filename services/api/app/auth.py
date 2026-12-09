"""Access control by API key and collection (contract 4.4).

The keys file maps each key to the collections it may query:

    {"dev-admin-key": {"name": "admin", "collections": ["*"]},
     "dev-student-key": {"name": "etudiant", "collections": ["climat"]}}

"*" means every collection.
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

ALL = "*"


class AuthError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class Access:
    """Collections a request may read. `collections=None` means no restriction."""

    name: str
    collections: list[str] | None


class KeyStore:
    def __init__(self, keys: dict[str, dict]) -> None:
        self._keys = keys

    @classmethod
    def from_file(cls, path: str) -> "KeyStore":
        file = Path(path)
        if not file.exists():
            logger.warning("API keys file %s not found: every request will be refused", path)
            return cls({})
        return cls(json.loads(file.read_text(encoding="utf-8")))

    def resolve(self, api_key: str | None, requested: list[str]) -> Access:
        """Intersect the requested collections with those the key allows."""
        if not api_key or api_key not in self._keys:
            raise AuthError(401, "Missing or invalid X-API-Key header")
        entry = self._keys[api_key]
        allowed = list(entry.get("collections", []))
        name = entry.get("name", "anonymous")
        if ALL in allowed:
            return Access(name, sorted(set(requested)) or None)
        granted = sorted(set(requested) & set(allowed)) if requested else sorted(allowed)
        if not granted:
            raise AuthError(403, "This key gives access to none of the requested collections")
        return Access(name, granted)
