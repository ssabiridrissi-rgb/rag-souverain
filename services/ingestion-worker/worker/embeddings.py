"""Dense embeddings through the local Ollama server (model bge-m3 by default)."""

# ---------------------------------------------------------------------------
# Rôle de ce fichier :
#   Transformer des textes (les chunks) en vecteurs denses = listes de
#   nombres qui représentent le SENS du texte. Deux textes au sens proche
#   auront des vecteurs proches. C'est ce qui permet la recherche sémantique.
#
#   Le calcul est fait par Ollama, un serveur qui tourne en local (les
#   documents ne sortent pas de la machine). On l'appelle en HTTP.
# ---------------------------------------------------------------------------

# logging : pour écrire des messages dans les logs.
import logging

# Protocol : permet de décrire une "interface" (les méthodes qu'un objet doit avoir).
from typing import Protocol

# httpx : librairie pour faire des requêtes HTTP vers le serveur Ollama.
import httpx

# Logger propre à ce module (les messages afficheront "worker.embeddings").
logger = logging.getLogger(__name__)


# Erreur levée quand la génération des embeddings échoue (Ollama injoignable,
# mauvaise réponse, mauvaise dimension...). Hérite de RuntimeError.
class EmbeddingError(RuntimeError):
    # Aucun code en plus : la classe sert seulement à nommer ce type d'erreur.
    pass


# Interface commune à tous les générateurs d'embeddings : tout objet qui a
# un attribut `dim` et une méthode `embed` convient (ex. OllamaEmbedder, ou
# un faux embedder dans les tests). Le reste du code ne dépend que de ça.
class Embedder(Protocol):
    # Dimension des vecteurs produits (ex. 1024 pour bge-m3).
    dim: int

    # Reçoit une liste de textes, renvoie un vecteur (liste de nombres) par texte.
    # Le "..." signifie : pas de code ici, c'est seulement une description.
    def embed(self, texts: list[str]) -> list[list[float]]: ...


# Génère les embeddings en appelant le serveur local Ollama.
class OllamaEmbedder:
    """Calls Ollama's /api/embed endpoint in batches."""

    # Constructeur : prépare la connexion vers Ollama.
    def __init__(
        # L'objet lui-même.
        self,
        # Adresse du serveur Ollama (ex. "http://localhost:11434").
        base_url: str,
        # Nom du modèle d'embedding (ex. "bge-m3").
        model: str,
        # Dimension attendue des vecteurs (sert à vérifier les réponses).
        dim: int,
        # Nombre de textes envoyés par requête (16 par défaut).
        batch_size: int = 16,
        # Temps d'attente maximum d'une requête, en secondes.
        timeout_s: float = 120.0,
        # Client HTTP optionnel : utile dans les tests pour fournir un faux client.
        client: httpx.Client | None = None,
        # Le constructeur ne renvoie rien.
    ) -> None:
        # On garde le nom du modèle.
        self.model = model
        # On garde la dimension attendue.
        self.dim = dim
        # On garde la taille des lots.
        self.batch_size = batch_size
        # Si aucun client n'est fourni, on en crée un : rstrip("/") enlève un "/" final
        # de l'adresse pour éviter les URL du type "...//api/embed".
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_s)

    # Calcule les vecteurs de tous les textes, en les envoyant par lots
    # (pour ne pas faire une seule requête énorme). L'ordre est conservé.
    def embed(self, texts: list[str]) -> list[list[float]]:
        # Liste qui va recevoir tous les vecteurs.
        vectors: list[list[float]] = []
        # start = 0, 16, 32... : début de chaque lot.
        for start in range(0, len(texts), self.batch_size):
            # Calcule les vecteurs du lot texts[start : start + 16] et les ajoute à la liste.
            vectors.extend(self._embed_batch(texts[start : start + self.batch_size]))
        # Un vecteur par texte, dans le même ordre que `texts`.
        return vectors

    # Envoie UN lot de textes à Ollama et vérifie la réponse.
    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        # On essaie l'appel HTTP...
        try:
            # Requête POST vers /api/embed avec le nom du modèle et la liste des textes.
            response = self._client.post("/api/embed", json={"model": self.model, "input": batch})
            # Lève une erreur si Ollama répond avec un code d'erreur (404, 500...).
            response.raise_for_status()
        # Problème réseau ou réponse en erreur...
        except httpx.HTTPError as exc:
            # ...on le transforme en EmbeddingError ("from exc" garde l'erreur d'origine).
            raise EmbeddingError(f"Ollama embedding call failed: {exc}") from exc
        # Lit la réponse JSON et récupère la liste "embeddings" (liste vide si absente).
        vectors = response.json().get("embeddings") or []
        # Vérification : il faut exactement un vecteur par texte envoyé...
        if len(vectors) != len(batch):
            # ...sinon erreur.
            raise EmbeddingError(f"Expected {len(batch)} embeddings, got {len(vectors)}")
        # Vérification : chaque vecteur doit avoir la dimension attendue (sinon il
        # serait incompatible avec la collection Qdrant)...
        if any(len(v) != self.dim for v in vectors):
            # ...sinon erreur avec un message explicatif :
            raise EmbeddingError(
                # dimension attendue et dimension reçue (celle du premier vecteur)...
                f"Embedding dimension mismatch: expected {self.dim}, got {len(vectors[0])}. "
                # ...et un conseil : vérifier les variables EMBED_MODEL et EMBED_DIM.
                "Check EMBED_MODEL / EMBED_DIM."
                # Fin de l'erreur.
            )
        # Tout est bon : on renvoie les vecteurs du lot.
        return vectors

    # Vérification au démarrage du worker : Ollama répond-il, et le modèle
    # est-il téléchargé ? Si non, on s'arrête tout de suite avec un message clair
    # plutôt que d'échouer plus tard sur chaque document.
    def check(self) -> None:
        """Fail fast at startup if Ollama is unreachable or the model is not pulled."""
        # On essaie de contacter Ollama...
        try:
            # ...GET /api/tags renvoie la liste des modèles installés...
            tags = self._client.get("/api/tags")
            # ...erreur si le code de réponse indique un problème.
            tags.raise_for_status()
        # Ollama ne répond pas ou renvoie une erreur...
        except httpx.HTTPError as exc:
            # ...on le signale clairement.
            raise EmbeddingError(f"Ollama unreachable: {exc}") from exc
        # Ensemble des noms des modèles installés, sans le tag de version
        # (ex. "bge-m3:latest" -> "bge-m3").
        names = {m.get("name", "").split(":")[0] for m in tags.json().get("models", [])}
        # Notre modèle (lui aussi sans le tag) n'est pas installé...
        if self.model.split(":")[0] not in names:
            # ...erreur qui donne la commande à lancer pour le télécharger.
            raise EmbeddingError(f"Model '{self.model}' not found in Ollama. Run: ollama pull {self.model}")
