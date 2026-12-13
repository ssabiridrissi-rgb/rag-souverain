# Tests de events.py : lecture des notifications envoyées par MinIO.

# json : pour fabriquer des messages JSON comme ceux de MinIO.
import json

# Ce qu'on teste.
from worker.events import Action, parse_message


# Fabrique un faux record S3 (le format envoyé par MinIO) :
# nom de l'événement, bucket et clé du fichier.
def _record(name: str, key: str, bucket: str = "documents") -> dict:
    # Même structure qu'un vrai record MinIO.
    return {"eventName": name, "s3": {"bucket": {"name": bucket}, "object": {"key": key}}}


# Test : format "access" de MinIO (liste avec "Event"), envoi d'un fichier.
def test_access_format_put():
    # Message brut, avec une clé encodée façon URL ("%C3%A8" = "è", "+" = espace).
    raw = json.dumps(
        # Une liste qui contient un "Event" avec un record de création.
        [{"Event": [_record("s3:ObjectCreated:Put", "reglement/r%C3%A8glement+2026.pdf")], "EventTime": "x"}]
        # Fin du message.
    )
    # On lit le message.
    events = parse_message(raw)
    # On doit obtenir un seul événement...
    assert len(events) == 1
    # ...de type création...
    assert events[0].action is Action.CREATED
    # ...dans le bon bucket...
    assert events[0].bucket == "documents"
    # ...avec la clé décodée.
    assert events[0].key == "reglement/règlement 2026.pdf"  # URL-décodé


# Test : un événement de suppression donne l'action REMOVED.
def test_delete_event():
    # Message qui contient un record de suppression.
    raw = json.dumps([{"Event": [_record("s3:ObjectRemoved:Delete", "a/b.txt")]}])
    # L'événement lu doit être REMOVED.
    assert parse_message(raw)[0].action is Action.REMOVED


# Test : format AWS ("Records") et envoi en plusieurs parties (gros fichiers).
def test_namespace_format_records():
    # Message au format "Records".
    raw = json.dumps({"Records": [_record("s3:ObjectCreated:CompleteMultipartUpload", "a/big.pdf")]})
    # La clé du fichier doit être bien lue.
    assert parse_message(raw)[0].key == "a/big.pdf"


# Test : les messages invalides ou inutiles sont ignorés, sans erreur.
def test_ignores_garbage_and_other_events():
    # Pas du JSON -> aucun événement.
    assert parse_message(b"not json") == []
    # Du JSON sans record -> aucun événement.
    assert parse_message(json.dumps({"foo": 1})) == []
    # Un événement de lecture -> ignoré.
    assert parse_message(json.dumps([{"Event": [_record("s3:ObjectAccessed:Get", "a/b.pdf")]}])) == []
