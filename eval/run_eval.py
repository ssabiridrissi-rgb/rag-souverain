"""Évalue le système en marche sur les 60 questions de eval/questions.jsonl.

Pour chaque question, le script appelle /ask comme le ferait l'interface, puis mesure :
- questions du corpus : taux de réponse, bonne source (le fichier, et la page pour un PDF,
  fait partie des passages cités), et fidélité si --judge (le LLM local relit la réponse) ;
- questions hors corpus : taux de refus correct ;
- toutes : latence.
Résultats : eval/results/<label>.json (détail par question) et une ligne ajoutée à
eval/results/summary.md, pour comparer les configurations entre elles.

Usage :
    python3 eval/run_eval.py --key dev-admin-key --label reference-500
    python3 eval/run_eval.py --key dev-admin-key --label reference-500 --judge   # + fidélité
Seule la bibliothèque standard de Python est utilisée (rien à installer).

Appelé par : eval/run_experiments.sh (une fois par configuration testée), ou à la main.
Appelle : POST /ask de l'API ; avec --judge, aussi Ollama (/api/chat) et Qdrant (/points/scroll).
"""

from __future__ import annotations  # le Python 3.9 de macOS accepte ainsi les annotations « X | None »

import argparse
import json
import os
import re
import statistics
import time
import urllib.error
import urllib.request
from pathlib import Path

# Dossier eval/ : les chemins par défaut (questions, résultats) en partent, d'où que le script soit lancé.
HERE = Path(__file__).parent
QUESTIONS = HERE / "questions.jsonl"
LABEL = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,59}")

# Consigne donnée au juge (le LLM local) : il ne doit répondre que OUI ou NON.
# {excerpts} et {answer} sont remplacés par .format() dans judge().
JUDGE_PROMPT = """Voici des extraits de documents et une réponse.
Chaque affirmation de la réponse est-elle entièrement soutenue par les extraits ?
Réponds uniquement par OUI ou NON.

Extraits :
{excerpts}

Réponse :
{answer}"""


def post(url: str, payload: dict, headers: dict | None = None, timeout: float = 300) -> dict:
    """Envoie un POST JSON et renvoie la réponse JSON (timeout long : une réponse prend ~12 s)."""
    # **(headers or {}) : ajoute les en-têtes facultatifs (ex. X-API-Key) à Content-Type.
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})  # fmt: skip
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def full_passage(qdrant: str, citation: dict) -> str:
    """Texte complet d'un passage cité : l'API n'en renvoie que les 320 premiers caractères.

    On cherche dans Qdrant les passages du même fichier (et de la même page) et on garde celui
    dont le texte commence par l'extrait. Si Qdrant ne répond pas, on se contente de l'extrait.
    Sans ça, le juge rejetait des réponses justes (38 % de fidélité au lieu de 88 %).
    """
    # Filtre Qdrant : tous les passages dont "source" (et "page") valent ceux de la citation.
    must = [{"key": "source", "match": {"value": citation["source"]}}]
    if citation.get("page") is not None:
        must.append({"key": "page", "match": {"value": citation["page"]}})
    # L'extrait se termine par "…" quand il a été coupé : on l'enlève pour comparer le début.
    prefix = citation["excerpt"].rstrip("…")
    try:
        query = {"filter": {"must": must}, "limit": 500, "with_payload": ["text"]}
        points = post(f"{qdrant}/collections/chunks/points/scroll", query)["result"]["points"]
    except urllib.error.URLError:
        return citation["excerpt"]
    for p in points:
        # Espaces normalisés (comme dans l'extrait de l'API), sinon la comparaison échouerait.
        text = " ".join(str(p["payload"].get("text", "")).split())
        if text.startswith(prefix):
            return text
    return citation["excerpt"]


def judge(ollama: str, qdrant: str, model: str, answer: str, citations: list[dict]) -> bool:
    """Demande au LLM local si chaque affirmation de la réponse est soutenue par les passages cités.

    Température 0 : le juge donne toujours le même verdict pour la même entrée. Renvoie True si OUI.
    """
    # Un bloc par passage cité, numéroté comme dans la réponse : "[1] texte...", "[2] texte...".
    excerpts = "\n\n".join(f"[{c['id']}] {full_passage(qdrant, c)}" for c in citations)
    data = post(f"{ollama}/api/chat", {
        "model": model, "stream": False, "options": {"temperature": 0},
        "messages": [{"role": "user", "content": JUDGE_PROMPT.format(excerpts=excerpts, answer=answer)}],
    })  # fmt: skip
    # Lecture tolérante : "oui.", " OUI, ..." comptent comme OUI ; tout le reste compte comme NON.
    return data.get("message", {}).get("content", "").strip().upper().startswith("OUI")


def source_hit(q: dict, citations: list[dict]) -> bool | None:
    """True si au moins un passage cité correspond à une source attendue.

    expected_sources contient "fichier.pdf#page" (la page doit correspondre) ou "fichier.txt"
    (pas de pages). Exemple : ["IPCC_AR6_WG1_SPM_French.pdf#9"]. None si la question n'est pas annotée.
    """
    expected = set(q.get("expected_sources") or [])
    if not expected:
        return None  # question hors corpus : pas de source attendue
    # Deux formes acceptées : "fichier#page" pour un PDF, ou le nom seul pour un fichier sans pages.
    return any(f"{c['source']}#{c['page']}" in expected or c["source"] in expected for c in citations)


def rate(values: list[bool]) -> str:
    """Pourcentage lisible, ex. [True, True, False, True] -> "75 % (3/4)"."""
    return f"{100 * sum(values) / len(values):.0f} % ({sum(values)}/{len(values)})" if values else "—"


def main() -> None:
    """Lit les questions, interroge /ask pour chacune, puis écrit le détail et la ligne de synthèse."""
    # Options de la ligne de commande (les textes d'aide sont en anglais, voir --help).
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # Sécurité : on ne donne que des numéros de port, les services sont toujours sur cette machine
    # (le script ne peut donc pas être détourné vers une autre adresse).
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--key", required=True)
    # --label : nom de la configuration testée, sert de nom au fichier de résultats.
    parser.add_argument("--label", required=True, help="name of this configuration, e.g. hybride-1000")
    # --judge : mesure aussi la fidélité (plus long : un appel au LLM de plus par réponse).
    parser.add_argument("--judge", action="store_true", help="also judge faithfulness with the local LLM")
    parser.add_argument("--ollama-port", type=int, default=11434)
    parser.add_argument("--qdrant-port", type=int, default=6333, help="to give the judge the whole passages")
    parser.add_argument("--judge-model", default="qwen2.5:7b")
    # --only : ne garder qu'une partie des questions, selon le début de leur id (c, s, h...).
    parser.add_argument("--only", help="keep the questions whose id starts with this prefix (e.g. c, s, h)")
    args = parser.parse_args()
    ports = (args.api_port, args.ollama_port, args.qdrant_port)
    api, ollama, qdrant = (f"http://localhost:{port}" for port in ports)
    # Le label devient un nom de fichier : lettres, chiffres, point, tiret et souligné seulement.
    if not LABEL.fullmatch(args.label):
        raise SystemExit("--label : lettres, chiffres, '.', '-' ou '_' seulement (ex. reference-500)")
    label = os.path.basename(args.label)

    # Format JSON Lines : une question (un objet JSON) par ligne ; les lignes vides sont ignorées.
    questions = [
        json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    if args.only:
        questions = [q for q in questions if q["id"].startswith(args.only)]
    rows = []
    for i, q in enumerate(questions, start=1):
        # perf_counter : horloge précise pour mesurer une durée (latence vue par le client).
        started = time.perf_counter()
        try:
            # collections vide = toutes celles autorisées pour la clé, comme dans l'interface.
            r = post(f"{api}/ask", {"question": q["question"], "collections": []}, {"X-API-Key": args.key})
        except urllib.error.URLError as exc:
            raise SystemExit(f"API injoignable ({exc}). Lancez docker compose et vérifiez la clé.") from exc
        # Une ligne de résultat par question : ce qui a été répondu, cité, et en combien de temps.
        row = {
            "id": q["id"], "lang": q["lang"], "out_of_corpus": q["out_of_corpus"], "answered": r["answered"],
            "latency_ms": int((time.perf_counter() - started) * 1000), "answer": r["answer"],
            "sources": [f"{c['source']}#{c['page']}" for c in r["citations"]],
            "citations": r["citations"],
            "source_hit": None if q["out_of_corpus"] else source_hit(q, r["citations"]),
        }  # fmt: skip
        # On ne juge que les vraies réponses avec citations : un refus n'a rien à vérifier.
        if args.judge and r["answered"] and r["citations"]:
            row["faithful"] = judge(ollama, qdrant, args.judge_model, r["answer"], r["citations"])
        rows.append(row)
        # Affichage de la progression, une ligne par question.
        verdict = "répond" if r["answered"] else "refuse"
        hit = {True: "source OK", False: "source KO", None: ""}[row["source_hit"]]
        print(f"[{i:>2}/{len(questions)}] {q['id']:<7} {verdict:<7} {row['latency_ms']:>6} ms  {hit}")

    # Deux groupes : questions dont la réponse est dans le corpus, et questions hors corpus (pièges).
    inside = [r for r in rows if not r["out_of_corpus"]]
    outside = [r for r in rows if r["out_of_corpus"]]

    # Résultats "bonne source" des questions du corpus, éventuellement pour une seule langue.
    # lang=None : toutes les langues (la condition "lang in (None, ...)" est alors toujours vraie).
    def hits(lang: str | None = None) -> list[bool]:
        return [r["source_hit"] for r in inside if r["source_hit"] is not None and lang in (None, r["lang"])]

    faithful = [r["faithful"] for r in rows if "faithful" in r]
    latencies = sorted(r["latency_ms"] for r in rows)
    # Indicateurs agrégés. correct_refusals : part des questions hors corpus effectivement refusées.
    summary = {
        "label": label,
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
        # p95 : 95 % des questions ont été servies en moins de ce temps
        # (valeur placée à 95 % de la liste triée).
        "latency_p95_ms": latencies[max(0, int(len(latencies) * 0.95) - 1)],
    }
    # 1) Détail complet dans results/<label>.json (ensure_ascii=False garde l'arabe lisible).
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / f"{label}.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2)
    )
    # 2) Une ligne ajoutée au tableau Markdown commun (créé avec son en-tête la première fois).
    table = out / "summary.md"
    if not table.exists():
        header = "| Configuration | Répond (corpus) | FR | AR | Bonne source | Source FR | Source AR |"
        table.write_text(header + " Fidélité | Refus corrects | Latence médiane |\n" + "|---" * 10 + "|\n")
    with table.open("a", encoding="utf-8") as f:
        f.write(f"| {label} | {summary['answer_rate_in_corpus']} | {summary['answer_rate_fr']} | "
                f"{summary['answer_rate_ar']} | {summary['source_recall']} | {summary['source_recall_fr']} | "
                f"{summary['source_recall_ar']} | {summary['faithfulness']} | "
                f"{summary['correct_refusals']} | {summary['latency_median_ms']} ms |\n")  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False, indent=2))


# Exécuté seulement quand le fichier est lancé directement (pas à l'import).
if __name__ == "__main__":
    main()
