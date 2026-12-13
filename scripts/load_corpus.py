"""Envoie chaque document de corpus/<collection>/ à l'API (qui le range dans MinIO).

Usage : python scripts/load_corpus.py --key dev-admin-key [--api http://localhost:8000] [--dir corpus]
Seule la bibliothèque standard de Python est nécessaire.

Appelé par : la personne qui prépare la démo ou l'évaluation, une fois la pile lancée.
Appelle : POST /documents de l'API (services/api). Ensuite, MinIO prévient le worker par
Redis, et c'est le worker qui découpe et indexe le document : ce script n'attend pas la fin.
Exemple : corpus/climat/rapport.pdf est envoyé dans la collection "climat".
"""

from __future__ import annotations  # macOS fournit Python 3.9 : garde valides les annotations 'X | None'

import argparse
import mimetypes
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

# Les seuls formats que le worker sait lire ; les autres fichiers du dossier sont ignorés.
SUPPORTED = {".pdf", ".docx", ".txt"}


def multipart(fields: dict[str, str], file_field: str, path: Path) -> tuple[bytes, str]:
    """Construit à la main le corps d'un formulaire multipart/form-data (champs + un fichier).

    C'est le format d'un formulaire HTML avec envoi de fichier ; urllib ne sait pas le
    fabriquer seul, d'où cette fonction (pas de dépendance externe comme requests).
    Renvoie (corps en octets, valeur de l'en-tête Content-Type avec la frontière).
    Exemple : multipart({"collection": "climat"}, "file", Path("a.pdf")).
    """
    # Frontière : chaîne aléatoire qui sépare les parties et ne doit pas apparaître dans le contenu.
    boundary = uuid.uuid4().hex
    parts = []
    # Une partie par champ texte (ici seulement "collection").
    for name, value in fields.items():
        header = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
        parts.append(f"{header}{value}\r\n".encode())
    # Type MIME deviné d'après l'extension (ex. application/pdf), sinon "octets bruts".
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    # Puis la partie fichier : en-têtes, contenu binaire, et frontière de fin (suivie de "--").
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{path.name}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n".encode()
    )
    parts.append(path.read_bytes())
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def upload(api: str, key: str, collection: str, path: Path) -> str:
    """Envoie un fichier à POST /documents et renvoie un message lisible ("OK (201)", "ERREUR 403 : ...").

    Ne lève jamais d'exception : une erreur sur un fichier ne doit pas arrêter l'envoi des autres.
    """
    body, ctype = multipart({"collection": collection}, "file", path)
    # La clé API passe dans l'en-tête X-API-Key ; elle doit donner accès à la collection.
    req = urllib.request.Request(f"{api}/documents", data=body, method="POST",
                                 headers={"Content-Type": ctype, "X-API-Key": key})  # fmt: skip
    try:
        # Délai de 120 s : un gros PDF peut être long à transférer.
        with urllib.request.urlopen(req, timeout=120) as resp:
            return f"OK ({resp.status})"
    except urllib.error.HTTPError as exc:
        # L'API a répondu avec une erreur (clé refusée, format non supporté...) : on montre son message.
        return f"ERREUR {exc.code} : {exc.read().decode(errors='replace')[:200]}"
    except urllib.error.URLError as exc:
        # Pas de réponse du tout : API arrêtée ou mauvaise adresse.
        return f"API injoignable : {exc.reason}"


def main() -> int:
    """Lit les options, envoie tous les documents et renvoie le code de sortie (0 si tout est passé)."""
    # La description de l'aide (--help) est la première ligne de la docstring du module.
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--key", required=True, help="clé API avec accès aux collections (ex. dev-admin-key)")
    parser.add_argument("--dir", default="corpus", type=Path)
    args = parser.parse_args()

    # "*/*" : les fichiers d'un niveau de sous-dossier ; le nom du sous-dossier est la collection.
    files = sorted(p for p in args.dir.glob("*/*") if p.suffix.lower() in SUPPORTED)
    if not files:
        print(f"Aucun document dans {args.dir}/<collection>/ (voir corpus/README.md)")
        return 1
    failures = 0
    for path in files:
        result = upload(args.api.rstrip("/"), args.key, path.parent.name, path)
        # True compte pour 1 : on ajoute 1 à chaque échec.
        failures += not result.startswith("OK")
        print(f"{path.parent.name}/{path.name:<50} {result}")
    print(f"\n{len(files) - failures}/{len(files)} documents envoyés. L'indexation continue dans le worker.")
    # Code de sortie 1 si au moins un échec : utile dans un script qui enchaîne les étapes.
    return 1 if failures else 0


# Ce bloc ne s'exécute que si le fichier est lancé directement (pas s'il est importé).
if __name__ == "__main__":
    sys.exit(main())
