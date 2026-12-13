"""Choisit SCORE_THRESHOLD : meilleur score de similarité de chaque question, sans appeler le LLM.

Pour chaque question, on calcule son vecteur avec bge-m3 (Ollama) et on cherche le passage le
plus proche dans Qdrant, exactement comme la première étape de /ask. Le script affiche ensuite,
pour chaque seuil possible, combien de questions du corpus passeraient encore et combien de
questions hors corpus seraient refusées tout de suite. Résultat obtenu : 0,55. Environ 1 minute.

Usage : python3 eval/calibrate_threshold.py [--qdrant http://localhost:6333] [--ollama http://localhost:11434]
Seule la bibliothèque standard de Python est utilisée.

Appelé par : eval/run_experiments.sh (expérience "seuil"), ou à la main.
Appelle : Ollama (/api/embed) et Qdrant (/points/query), directement, sans passer par l'API.
Écrit : eval/results/seuil.md (le tableau seuil par seuil).
"""

from __future__ import annotations  # le Python 3.9 de macOS accepte ainsi les annotations « X | None »

import argparse
import json
import urllib.request
from pathlib import Path

# Dossier eval/ : point de départ des chemins par défaut.
HERE = Path(__file__).parent


def post(url: str, payload: dict) -> dict:
    """Envoie un POST JSON et renvoie la réponse JSON (délai maximal : 120 s)."""
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read())


def best_score(args: argparse.Namespace, question: str) -> tuple[float, str]:
    """Similarité du passage le plus proche de la question, et où il se trouve ("fichier#page")."""
    # 1) Vecteur de la question, avec le même modèle que celui de l'indexation.
    embedded = post(f"{args.ollama}/api/embed", {"model": args.embed_model, "input": [question]})
    vector = embedded["embeddings"][0]
    # 2) Le passage le plus proche (limit 1) selon le vecteur dense seul : l'API compare
    #    ce même type de score (cosinus) à SCORE_THRESHOLD avant d'appeler le LLM.
    points = post(
        f"{args.qdrant}/collections/{args.collection}/points/query",
        {"query": vector, "using": "dense", "limit": 1, "with_payload": ["source", "page"]},
    )["result"]["points"]
    # Collection vide : score nul, la question serait refusée.
    if not points:
        return 0.0, "-"
    top = points[0]
    return float(top["score"]), f"{top['payload'].get('source')}#{top['payload'].get('page')}"


def main() -> None:
    """Calcule le meilleur score de chaque question, affiche le tableau des seuils et l'écrit dans seuil.md."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--qdrant", default="http://localhost:6333")
    parser.add_argument("--ollama", default="http://localhost:11434")
    parser.add_argument("--collection", default="chunks")
    parser.add_argument("--embed-model", default="bge-m3")
    parser.add_argument("--questions", default=HERE / "questions.jsonl", type=Path)
    args = parser.parse_args()

    # Une question JSON par ligne (format JSON Lines).
    questions = [json.loads(line) for line in args.questions.read_text(encoding="utf-8").splitlines() if line]
    scored = []
    for q in questions:
        score, where = best_score(args, q["question"])
        scored.append((q, score))
        tag = "hors corpus" if q["out_of_corpus"] else "corpus     "
        print(f"{q['id']:<7} {tag} {score:.3f}  {where}")

    # Les scores des deux groupes : un bon seuil les sépare (corpus au-dessus, hors corpus en dessous).
    inside = [s for q, s in scored if not q["out_of_corpus"]]
    outside = [s for q, s in scored if q["out_of_corpus"]]
    print(f"\nCorpus      : min {min(inside):.3f}  médiane {sorted(inside)[len(inside) // 2]:.3f}")
    print(f"Hors corpus : max {max(outside):.3f}  médiane {sorted(outside)[len(outside) // 2]:.3f}\n")

    lines = [
        "| Seuil | Questions du corpus transmises au LLM | Hors corpus refusées sans LLM |",
        "|---|---|---|",
    ]
    best = None
    # Seuils testés de 0,30 à 0,80 par pas de 0,05 (entiers divisés par 100, pour éviter
    # les approximations d'une boucle sur des nombres à virgule).
    for step in range(30, 81, 5):
        t = step / 100
        # True compte pour 1 : sum() donne le nombre de questions qui remplissent la condition.
        kept = sum(s >= t for s in inside)
        refused = sum(s < t for s in outside)
        lines.append(f"| {t:.2f} | {kept}/{len(inside)} | {refused}/{len(outside)} |")
        if kept == len(inside):
            best = t  # le seuil le plus haut qui laisse encore passer toutes les questions du corpus
    print("\n".join(lines))
    if best is not None:
        print(
            f"\nSeuil conseillé : {best:.2f} (le plus haut qui laisse passer toutes les questions du corpus)."
        )
        print("Les questions hors corpus au-dessus du seuil restent filtrées par le second refus (le LLM).")

    # Tableau enregistré pour le rapport.
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / "seuil.md").write_text(
        "# Calibrage de SCORE_THRESHOLD\n\n" + "\n".join(lines) + "\n", encoding="utf-8"
    )


# Exécuté seulement quand le fichier est lancé directement.
if __name__ == "__main__":
    main()
