"""Evaluate the running system against eval/questions.jsonl.

Measures, for questions inside the corpus: answer rate, source recall (expected file, and page
when given, among the citations), faithfulness judged by the local LLM; for questions outside the
corpus: correct refusal rate; for all: latency. Results go to eval/results/<label>.json and a line
is appended to eval/results/summary.md, so runs with different settings can be compared.

Usage:
    python eval/run_eval.py --key dev-admin-key --label hybride-1000
    python eval/run_eval.py --key dev-admin-key --label hybride-1000 --judge   # + faithfulness
Only the Python standard library is needed.
"""

from __future__ import annotations  # macOS ships Python 3.9: keeps 'X | None' hints valid

import argparse
import json
import statistics
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent  # garde les chemins par défaut indépendants du répertoire courant

# Le juge doit répondre uniquement OUI ou NON pour pouvoir convertir sa réponse en booléen.
JUDGE_PROMPT = """Voici des extraits de documents et une réponse.
Chaque affirmation de la réponse est-elle entièrement soutenue par les extraits ?
Réponds uniquement par OUI ou NON.

Extraits :
{excerpts}

Réponse :
{answer}"""


def post(url: str, payload: dict, headers: dict | None = None, timeout: float = 300) -> dict:
    # Les en-têtes fournis sont ajoutés après le Content-Type, afin de pouvoir passer la clé API.
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})  # fmt: skip
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def full_passage(qdrant: str, citation: dict) -> str:
    """Whole text of a cited passage: the API only returns its first 320 characters.

    The passage is found in Qdrant among the chunks of the same file (and page), as the one whose
    text starts with the excerpt. Falls back to the excerpt if Qdrant cannot be reached.
    """
    # Un passage est identifié par son fichier, puis par sa page lorsqu'elle est disponible.
    must = [{"key": "source", "match": {"value": citation["source"]}}]
    if citation.get("page") is not None:
        must.append({"key": "page", "match": {"value": citation["page"]}})
    prefix = citation["excerpt"].rstrip("…")  # l'API coupe parfois l'extrait sur une ellipse
    try:
        query = {"filter": {"must": must}, "limit": 500, "with_payload": ["text"]}
        points = post(f"{qdrant}/collections/chunks/points/scroll", query)["result"]["points"]
    except urllib.error.URLError:
        # Qdrant indisponible : conserver l'extrait déjà reçu par l'API.
        return citation["excerpt"]
    for p in points:
        text = " ".join(str(p["payload"].get("text", "")).split())
        # La chaîne de début est suffisante pour retrouver le chunk correspondant à la citation.
        if text.startswith(prefix):
            return text
    return citation["excerpt"]


def judge(ollama: str, qdrant: str, model: str, answer: str, citations: list[dict]) -> bool:
    # Le juge reçoit les passages complets, contrairement à l'API qui ne renvoie que 320 caractères.
    excerpts = "\n\n".join(f"[{c['id']}] {full_passage(qdrant, c)}" for c in citations)
    data = post(f"{ollama}/api/chat", {
        "model": model, "stream": False, "options": {"temperature": 0},
        "messages": [{"role": "user", "content": JUDGE_PROMPT.format(excerpts=excerpts, answer=answer)}],
    })  # fmt: skip
    # Une réponse commençant par OUI est la seule forme considérée comme fidèle.
    return data.get("message", {}).get("content", "").strip().upper().startswith("OUI")


def source_hit(q: dict, citations: list[dict]) -> bool | None:
    """True if one citation matches an expected source.

    expected_sources lists "file.pdf#page" (the page must match) or "file.txt" (any page).
    """
    expected = set(q.get("expected_sources") or [])
    if not expected:
        return None  # not annotated
    # La page est obligatoire pour un PDF, tandis qu'un fichier texte peut correspondre à toute page.
    return any(f"{c['source']}#{c['page']}" in expected or c["source"] in expected for c in citations)


def rate(values: list[bool]) -> str:
    # Afficher aussi le décompte permet de comparer les résultats sans recalculer les proportions.
    return f"{100 * sum(values) / len(values):.0f} % ({sum(values)}/{len(values)})" if values else "—"


def main() -> None:
    # Les arguments permettent de cibler une pile locale, un jeu de questions ou quelques IDs.
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--key", required=True)
    parser.add_argument("--label", required=True, help="name of this configuration, e.g. hybride-1000")
    parser.add_argument("--questions", default=HERE / "questions.jsonl", type=Path)
    parser.add_argument("--judge", action="store_true", help="also judge faithfulness with the local LLM")
    parser.add_argument("--ollama", default="http://localhost:11434")
    parser.add_argument(
        "--qdrant", default="http://localhost:6333", help="to give the judge the whole passages"
    )
    parser.add_argument("--judge-model", default="qwen2.5:7b")
    parser.add_argument("--only", help="keep the questions whose id starts with this prefix (e.g. c, s, h)")
    args = parser.parse_args()

    # Chaque ligne JSONL représente une question indépendante, sans ligne vide.
    questions = [
        json.loads(line) for line in args.questions.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    if args.only:
        # Le préfixe permet de lancer rapidement un sous-ensemble, par exemple c01 ou h.
        questions = [q for q in questions if q["id"].startswith(args.only)]
    rows = []
    # Évaluer chaque question séquentiellement pour conserver l'ordre du jeu de questions.
    for i, q in enumerate(questions, start=1):
        started = time.perf_counter()
        try:
            # La clé API est envoyée uniquement sur la requête /ask.
            r = post(
                f"{args.api}/ask", {"question": q["question"], "collections": []}, {"X-API-Key": args.key}
            )
        except urllib.error.URLError as exc:
            # Arrêter clairement si la pile API n'est pas disponible.
            raise SystemExit(f"API injoignable ({exc}). Lancez docker compose et vérifiez la clé.") from exc
        # Conserver la réponse brute et les mesures nécessaires à la synthèse finale.
        row = {
            "id": q["id"], "lang": q["lang"], "out_of_corpus": q["out_of_corpus"], "answered": r["answered"],
            "latency_ms": int((time.perf_counter() - started) * 1000), "answer": r["answer"],
            "sources": [f"{c['source']}#{c['page']}" for c in r["citations"]],
            "citations": r["citations"],
            "source_hit": None if q["out_of_corpus"] else source_hit(q, r["citations"]),
        }  # fmt: skip
        # Le juge n'est utile que lorsqu'une réponse contient au moins une citation.
        if args.judge and r["answered"] and r["citations"]:
            row["faithful"] = judge(args.ollama, args.qdrant, args.judge_model, r["answer"], r["citations"])
        rows.append(row)
        # Afficher un verdict compact pour suivre la progression pendant une longue évaluation.
        verdict = "répond" if r["answered"] else "refuse"
        hit = {True: "source OK", False: "source KO", None: ""}[row["source_hit"]]
        print(f"[{i:>2}/{len(questions)}] {q['id']:<7} {verdict:<7} {row['latency_ms']:>6} ms  {hit}")

    # Les questions du corpus servent à mesurer réponse et rappel de source.
    inside = [r for r in rows if not r["out_of_corpus"]]
    # Les questions hors corpus servent uniquement à vérifier les refus corrects.
    outside = [r for r in rows if r["out_of_corpus"]]

    def hits(lang: str | None = None) -> list[bool]:
        # Ignorer les questions sans annotation de source, notamment les questions hors corpus.
        return [r["source_hit"] for r in inside if r["source_hit"] is not None and lang in (None, r["lang"])]

    # Ne conserver que les lignes effectivement jugées par le LLM.
    faithful = [r["faithful"] for r in rows if "faithful" in r]
    # Trier les latences avant de calculer la médiane et le percentile 95.
    latencies = sorted(r["latency_ms"] for r in rows)
    # Centraliser toutes les mesures dans un objet réutilisable pour JSON et Markdown.
    summary = {
        "label": args.label,
        "questions": len(rows),
        "answer_rate_in_corpus": rate([r["answered"] for r in inside]),
        "answer_rate_fr": rate([r["answered"] for r in inside if r["lang"] == "fr"]),
        "answer_rate_ar": rate([r["answered"] for r in inside if r["lang"] == "ar"]),
        "source_recall": rate(hits()),
        "source_recall_fr": rate(hits("fr")),
        "source_recall_ar": rate(hits("ar")),
        "faithfulness": rate(faithful),
        "correct_refusals": rate([not r["answered"] for r in outside]),
        "latency_median_ms": int(statistics.median(latencies)),
        "latency_p95_ms": latencies[max(0, int(len(latencies) * 0.95) - 1)],
    }
    # Les résultats restent dans le dossier eval, quel que soit le répertoire depuis lequel le script est lancé.
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / f"{args.label}.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2)
    )
    table = out / "summary.md"
    # Créer l'en-tête une seule fois, puis ajouter une ligne à chaque nouvelle configuration.
    if not table.exists():
        header = "| Configuration | Répond (corpus) | FR | AR | Bonne source | Source FR | Source AR |"
        table.write_text(header + " Fidélité | Refus corrects | Latence médiane |\n" + "|---" * 10 + "|\n")
    with table.open("a", encoding="utf-8") as f:
        f.write(f"| {args.label} | {summary['answer_rate_in_corpus']} | {summary['answer_rate_fr']} | "
                f"{summary['answer_rate_ar']} | {summary['source_recall']} | {summary['source_recall_fr']} | "
                f"{summary['source_recall_ar']} | {summary['faithfulness']} | "
                f"{summary['correct_refusals']} | {summary['latency_median_ms']} ms |\n")  # fmt: skip
    # Afficher la synthèse dans le terminal en plus d'écrire les fichiers de résultats.
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
