"""Tests du client Ollama (app/ollama.py), avec des réponses HTTP simulées par respx.

Lancé par : pytest. Aucun vrai serveur Ollama n'est contacté.
"""

import httpx
import pytest
import respx

from app.ollama import OllamaClient, OllamaError


@respx.mock
def test_embed_and_chat():
    """embed renvoie le vecteur, chat nettoie les espaces et demande une réponse non streamée."""
    respx.post("http://ollama:11434/api/embed").mock(
        return_value=httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})
    )
    chat = respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={"message": {"content": " Réponse [1] "}})
    )
    client = OllamaClient("http://ollama:11434", "bge-m3", "qwen2.5:7b")
    assert client.embed("bonjour") == [0.1, 0.2]
    assert client.chat("système", "question") == "Réponse [1]"
    # On relit la requête envoyée pour vérifier qu'on a bien demandé "stream": false.
    sent = chat.calls[0].request.read().decode()
    assert '"stream":false' in sent.replace(" ", "")


@respx.mock
def test_errors_are_wrapped():
    """Une erreur HTTP 500 d'Ollama devient une OllamaError (que l'API transforme en 503)."""
    respx.post("http://ollama:11434/api/embed").mock(return_value=httpx.Response(500))
    with pytest.raises(OllamaError):
        OllamaClient("http://ollama:11434", "bge-m3", "qwen2.5:7b").embed("x")
