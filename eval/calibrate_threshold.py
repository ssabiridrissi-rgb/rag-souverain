"""Choose SCORE_THRESHOLD: best dense score of each question, without calling the LLM.

For every question of eval/questions.jsonl, the question is embedded with bge-m3 (Ollama) and the
closest passage is looked up in Qdrant, exactly like the first step of /ask. The script then shows,
for each candidate threshold, how many corpus questions would still reach the LLM and how many
off-corpus questions would be refused straight away. Takes about a minute.

Usage: python eval/calibrate_threshold.py [--qdrant http://localhost:6333] [--ollama http://localhost:11434]
Only the Python standard library is needed.
"""

from __future__ import annotations  # macOS ships Python 3.9: keeps 'X | None' hints valid

import argparse
import json
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent


def post(url: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST", headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read())


def best_score(args: argparse.Namespace, question: str) -> tuple[float, str]:
    embedded = post(f"{args.ollama}/api/embed", {"model": args.embed_model, "input": [question]})
    vector = embedded["embeddings"][0]
    points = post(
        f"{args.qdrant}/collections/{args.collection}/points/query",
        {"query": vector, "using": "dense", "limit": 1, "with_payload": ["source", "page"]},
    )["result"]["points"]
    if not points:
        return 0.0, "-"
    top = points[0]
    return float(top["score"]), f"{top['payload'].get('source')}#{top['payload'].get('page')}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--qdrant", default="http://localhost:6333")
    parser.add_argument("--ollama", default="http://localhost:11434")
    parser.add_argument("--collection", default="chunks")
    parser.add_argument("--embed-model", default="bge-m3")
    parser.add_argument("--questions", default=HERE / "questions.jsonl", type=Path)
    args = parser.parse_args()

    questions = [json.loads(line) for line in args.questions.read_text(encoding="utf-8").splitlines() if line]
    scored = []
    for q in questions:
        score, where = best_score(args, q["question"])
        scored.append((q, score))
        tag = "hors corpus" if q["out_of_corpus"] else "corpus     "
        print(f"{q['id']:<7} {tag} {score:.3f}  {where}")

    inside = [s for q, s in scored if not q["out_of_corpus"]]
    outside = [s for q, s in scored if q["out_of_corpus"]]
    print(f"\nCorpus      : min {min(inside):.3f}  médiane {sorted(inside)[len(inside) // 2]:.3f}")
    print(f"Hors corpus : max {max(outside):.3f}  médiane {sorted(outside)[len(outside) // 2]:.3f}\n")

    lines = [
        "| Seuil | Questions du corpus transmises au LLM | Hors corpus refusées sans LLM |",
        "|---|---|---|",
    ]
    best = None
    for step in range(30, 81, 5):
        t = step / 100
        kept = sum(s >= t for s in inside)
        refused = sum(s < t for s in outside)
        lines.append(f"| {t:.2f} | {kept}/{len(inside)} | {refused}/{len(outside)} |")
        if kept == len(inside):
            best = t  # highest threshold that still lets every corpus question through
    print("\n".join(lines))
    if best is not None:
        print(
            f"\nSeuil conseillé : {best:.2f} (le plus haut qui laisse passer toutes les questions du corpus)."
        )
        print("Les questions hors corpus au-dessus du seuil restent filtrées par le second refus (le LLM).")

    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / "seuil.md").write_text(
        "# Calibrage de SCORE_THRESHOLD\n\n" + "\n".join(lines) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
