"""Client du serveur Ollama local : embeddings (bge-m3) et génération de réponse (qwen2.5).

Appelé par : `app.service` (embed + chat pour chaque question) et `app.main` (ping pour /health).
Appelle : l'API HTTP d'Ollama via httpx (`/api/embed`, `/api/chat`, `/api/tags`).
Aucune donnée ne sort de la machine : Ollama tourne en local.
"""

from typing import Protocol

import httpx


class OllamaError(RuntimeError):
    """Erreur levée quand un appel à Ollama échoue. `app.main` la transforme en réponse 503."""

    pass


class LanguageModels(Protocol):
    """Ce que le service attend des modèles : `embed` et `chat`.

    Grâce à ce Protocol, les tests utilisent FakeModels au lieu d'un vrai Ollama.
    """

    def embed(self, text: str) -> list[float]: ...

    def chat(self, system: str, user: str) -> str: ...


class OllamaClient:
    """Appels HTTP à Ollama pour les deux modèles du projet."""

    def __init__(
        self,
        base_url: str,
        embed_model: str,
        llm_model: str,
        temperature: float = 0.1,
        timeout_s: float = 180.0,
        client: httpx.Client | None = None,
    ) -> None:
        """Reçoit l'URL d'Ollama (OLLAMA_URL), les deux modèles, la température et le délai max.

        Le délai est long (180 s) : sur CPU, générer une réponse avec un modèle 7B peut prendre du temps.
        """
        self.embed_model = embed_model
        self.llm_model = llm_model
        self.temperature = temperature
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_s)

    def embed(self, text: str) -> list[float]:
        """Renvoie le vecteur (1024 nombres) de la question, avec bge-m3.

        Exemple : embed("Comment le paludisme se transmet-il à l'être humain ?") -> 1024 nombres.
        """
        # L'API /api/embed attend une liste de textes : on envoie une liste d'un seul élément.
        data = self._post("/api/embed", {"model": self.embed_model, "input": [text]})
        vectors = data.get("embeddings") or []
        if not vectors:
            raise OllamaError("Ollama returned no embedding")
        return vectors[0]

    def chat(self, system: str, user: str) -> str:
        """Envoie le prompt au LLM et renvoie le texte de sa réponse.

        Reçoit le message "système" (les règles) et le message "utilisateur" (extraits + question).
        """
        data = self._post(
            "/api/chat",
            {
                "model": self.llm_model,
                # stream=False : on reçoit la réponse complète en une fois, pas mot par mot.
                "stream": False,
                "options": {"temperature": self.temperature},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
        )
        return (data.get("message") or {}).get("content", "").strip()

    def ping(self) -> bool:
        """Dit si Ollama répond (utilisé par /health). Ne lève jamais d'erreur."""
        try:
            return self._client.get("/api/tags").status_code == 200
        except httpx.HTTPError:
            return False

    def _post(self, path: str, payload: dict) -> dict:
        """Fait un POST JSON vers Ollama et renvoie la réponse décodée.

        Toute erreur réseau ou HTTP devient une OllamaError, pour que le reste du code
        n'ait qu'un seul type d'erreur à gérer.
        """
        try:
            response = self._client.post(path, json=payload)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaError(f"Ollama call {path} failed: {exc}") from exc
        return response.json()
