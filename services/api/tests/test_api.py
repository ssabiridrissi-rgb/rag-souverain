"""Tests des routes HTTP de l'API (/health, /ask, /documents) avec le TestClient de FastAPI.

Lancé par : pytest. Les services sont remplacés par les faux objets de conftest.py,
donc on teste les vraies routes, la vraie auth et le vrai refus, sans Ollama ni MinIO.
"""

from fastapi.testclient import TestClient

from app.main import app


def client(services) -> TestClient:
    """Branche les faux services sur l'application et renvoie un client HTTP de test."""
    app.state.services = services
    return TestClient(app)


def test_health(make_services):
    """/health répond 200 et indique que Qdrant est joignable."""
    r = client(make_services()).get("/health")
    assert r.status_code == 200
    assert r.json()["qdrant"] is True


def test_ask_requires_a_key(make_services):
    """Sans clé : 401. Clé étudiant qui demande la collection "sante" : 403."""
    c = client(make_services())
    assert c.post("/ask", json={"question": "rattrapage ?"}).status_code == 401
    r = c.post(
        "/ask", json={"question": "rattrapage ?", "collections": ["sante"]}, headers={"X-API-Key": "student"}
    )
    assert r.status_code == 403


def test_ask_returns_cited_answer(make_services):
    """Cas normal : réponse avec [1] -> answered=True et la citation pointe vers la bonne page."""
    svc = make_services("La session de rattrapage a lieu en juillet [1].")
    r = client(svc).post(
        "/ask", json={"question": "Quand a lieu le rattrapage ?"}, headers={"X-API-Key": "admin"}
    )
    body = r.json()
    assert r.status_code == 200
    assert body["answered"] is True
    assert body["citations"][0]["source"] == "reglement.pdf"
    assert body["citations"][0]["page"] == 7


def test_ask_refuses_without_calling_llm_when_nothing_is_close(make_services):
    """Refus 1 : question hors corpus sous le seuil -> refus, et le LLM n'est jamais appelé."""
    svc = make_services("ne devrait pas être appelé", threshold=0.9)
    r = client(svc).post(
        "/ask", json={"question": "Qui a gagné la coupe du monde ?"}, headers={"X-API-Key": "admin"}
    )
    assert r.json()["answered"] is False
    assert svc["ollama"].chat_calls == 0


def test_ask_refuses_when_llm_says_so(make_services):
    """Refus 2 : le LLM répond la phrase de refus -> answered=False et aucune citation."""
    svc = make_services("Je ne trouve pas cette information dans les documents disponibles.")
    r = client(svc).post("/ask", json={"question": "rattrapage en août ?"}, headers={"X-API-Key": "admin"})
    # Astuce : on compare la réponse à elle-même avec deux champs forcés. L'égalité n'est
    # vraie que si "answered" vaut déjà False et "citations" déjà [].
    assert r.json() == {**r.json(), "answered": False, "citations": []}


def test_ask_refuses_ungrounded_answer_without_citation(make_services):
    """Refus 2 bis : une réponse sans aucune citation [n] est refusée (elle n'est pas prouvée)."""
    svc = make_services("Le rattrapage a lieu en juillet.")
    r = client(svc).post("/ask", json={"question": "rattrapage ?"}, headers={"X-API-Key": "admin"})
    assert r.json()["answered"] is False


def test_ask_answers_refusal_in_arabic(make_services):
    """Une question en arabe reçoit le refus en arabe."""
    svc = make_services("")
    r = client(svc).post(
        "/ask", json={"question": "متى يكون الاستدراك؟ rattrapage"}, headers={"X-API-Key": "admin"}
    )
    assert r.json()["answer"].startswith("لا أجد")


def test_ask_respects_student_scope(make_services):
    """La clé étudiant ne reçoit jamais de citation hors de sa collection, même en parlant de paludisme."""
    svc = make_services("Le paludisme est transmis par les moustiques [1].")
    r = client(svc).post("/ask", json={"question": "paludisme ?"}, headers={"X-API-Key": "student"})
    body = r.json()
    assert all(c["collection"] == "reglement" for c in body["citations"])


def test_documents_list_upload_delete(make_services):
    """Parcours complet de l'admin : lister, déposer (201), refuser un .exe (415), refuser
    un étudiant (403), supprimer (204), puis supprimer à nouveau (404).
    """
    svc = make_services()
    c = client(svc)
    docs = c.get("/documents", headers={"X-API-Key": "admin"}).json()
    assert {d["source"] for d in docs} == {"reglement.pdf", "oms_paludisme.pdf", "giec_rid.pdf"}
    assert c.get("/documents", headers={"X-API-Key": "student"}).json()[0]["collection"] == "reglement"

    files = {"file": ("rapport.pdf", b"%PDF-1.4 test", "application/pdf")}
    r = c.post("/documents", files=files, data={"collection": "climat"}, headers={"X-API-Key": "admin"})
    assert r.status_code == 201 and svc["_store"].exists("climat/rapport.pdf")

    bad = c.post(
        "/documents",
        files={"file": ("x.exe", b"x", "application/octet-stream")},
        data={"collection": "climat"},
        headers={"X-API-Key": "admin"},
    )
    assert bad.status_code == 415
    denied = c.post(
        "/documents", files=files, data={"collection": "climat"}, headers={"X-API-Key": "student"}
    )
    assert denied.status_code == 403

    assert c.delete("/documents/climat/rapport.pdf", headers={"X-API-Key": "admin"}).status_code == 204
    assert c.delete("/documents/climat/rapport.pdf", headers={"X-API-Key": "admin"}).status_code == 404
