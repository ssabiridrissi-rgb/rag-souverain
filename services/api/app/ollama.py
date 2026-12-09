"""Client for the local Ollama server: embeddings (bge-m3) and chat generation (qwen2.5)."""

from typing import Protocol

import httpx


class OllamaError(RuntimeError):
    pass


class LanguageModels(Protocol):
    def embed(self, text: str) -> list[float]: ...

    def chat(self, system: str, user: str) -> str: ...


class OllamaClient:
    def __init__(
        self,
        base_url: str,
        embed_model: str,
        llm_model: str,
        temperature: float = 0.1,
        timeout_s: float = 180.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.embed_model = embed_model
        self.llm_model = llm_model
        self.temperature = temperature
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_s)

    def embed(self, text: str) -> list[float]:
        data = self._post("/api/embed", {"model": self.embed_model, "input": [text]})
        vectors = data.get("embeddings") or []
        if not vectors:
            raise OllamaError("Ollama returned no embedding")
        return vectors[0]

    def chat(self, system: str, user: str) -> str:
        data = self._post(
            "/api/chat",
            {
                "model": self.llm_model,
                "stream": False,
                "options": {"temperature": self.temperature},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
        )
        return (data.get("message") or {}).get("content", "").strip()

    def ping(self) -> bool:
        try:
            return self._client.get("/api/tags").status_code == 200
        except httpx.HTTPError:
            return False

    def _post(self, path: str, payload: dict) -> dict:
        try:
            response = self._client.post(path, json=payload)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise OllamaError(f"Ollama call {path} failed: {exc}") from exc
        return response.json()
