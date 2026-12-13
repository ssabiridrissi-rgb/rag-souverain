# Évaluation

Mesurer si le système trouve les bons passages, répond fidèlement et refuse quand il le faut,
puis comparer plusieurs réglages pour l'article. Tout tourne en local : Ollama sert aussi de juge.

## Le jeu de questions : `questions.jsonl`

60 questions, une par ligne, écrites à partir du corpus indexé :

| Groupe | Questions | Identifiants |
|--------|-----------|--------------|
| GIEC (`climat`) | 12 paires français / arabe, page relevée dans chaque version | `c01-fr`, `c01-ar` … `c12-ar` |
| OMS (`sante`) | 13 paires français / arabe | `s01-fr` … `s13-ar` |
| Hors corpus | 10 (6 en français, 4 en arabe), dont des sujets voisins : tuberculose, Alzheimer, COVID-19 | `h01-fr` … `h10-ar` |

| Champ | Sens |
|-------|------|
| `id`, `lang`, `collection` | identifiant, langue, collection visée |
| `question` | la question posée |
| `expected_answer` | la réponse attendue, pour la notation manuelle |
| `expected_sources` | où se trouve la réponse : `fichier.pdf#page` (la page doit correspondre) ou `fichier.txt` |
| `out_of_corpus` | `true` : le système doit refuser |

Une réponse a la « bonne source » si au moins un des passages **cités** correspond à une entrée de `expected_sources`.
Quand l'information figure à plusieurs endroits (résumé et messages clés du SR1.5, par exemple), toutes les pages sont listées.

## Calibrer le seuil de refus

```bash
python3 eval/calibrate_threshold.py
```

Pour chaque question, le script calcule la similarité du passage le plus proche (comme la première étape de `/ask`,
sans appeler le LLM), puis affiche, pour chaque seuil, combien de questions du corpus passent et combien de
questions hors corpus sont refusées d'emblée. Seuil conseillé : le plus haut qui laisse passer tout le corpus.
Le tableau est enregistré dans `results/seuil.md`. Reporter la valeur dans `SCORE_THRESHOLD` (`deploy/compose/.env`,
puis `docker compose up -d api`).

## Lancer une évaluation

La pile Docker doit tourner et le corpus être indexé.

```bash
python3 eval/run_eval.py --key dev-admin-key --label hybride-1000            # ~50 min (60 questions)
python3 eval/run_eval.py --key dev-admin-key --label hybride-1000 --judge    # + fidélité jugée par le LLM local
python3 eval/run_eval.py --key dev-admin-key --label essai --only c01        # quelques questions, pour tester
```

Chaque exécution écrit `results/<label>.json` (détail question par question) et ajoute une ligne à
`results/summary.md` :

| Mesure | Ce qu'elle dit |
|--------|----------------|
| Répond (corpus), FR, AR | part des questions du corpus auxquelles le système répond, par langue |
| Bonne source, FR, AR | le fichier (et la page) attendus sont-ils parmi les citations ? |
| Fidélité | la réponse est-elle entièrement soutenue par les extraits cités ? (juge : LLM local) |
| Refus corrects | part des questions hors corpus refusées |
| Latence médiane | temps de réponse |

## Les expériences de l'article

On change **un seul réglage** à la fois, sans toucher au code. Le script les enchaîne, réindexe quand il le faut
et remet la configuration de référence à la fin (environ 5 h : à lancer le soir, Mac branché) :

```bash
bash eval/run_experiments.sh                  # tout
bash eval/run_experiments.sh base dense       # seulement certaines
```

| Expérience | Réglage | Libellé dans `summary.md` |
|------------|---------|---------------------------|
| `reindex` | réindexe avec la configuration de référence (500 caractères, seuil 0,55) | — |
| `seuil` | calibrage de `SCORE_THRESHOLD` | `results/seuil.md` |
| `base` | référence : hybride, segments de 500 caractères, avec juge | `reference-500` |
| `dense` | `RETRIEVAL_MODE=dense` : sans BM25 | `dense-500` |
| `sans-norm` | `ARABIC_NORMALIZE=0` : BM25 sans normalisation de l'arabe (réindexation) | `reference-500-sans-normalisation` |
| `chunk-1000` | `CHUNK_SIZE=1000`, `CHUNK_OVERLAP=150` (réindexation) | `hybride-1000` |
| `chunk-1500` | `CHUNK_SIZE=1500`, `CHUNK_OVERLAP=225` (réindexation) | `hybride-1500` |

La première série (7 décembre 2026) avait pour référence des segments de 1 000 caractères ; ses lignes sont
conservées dans `summary.md`. Elle a conduit à retenir 500 caractères et un seuil de 0,55.

Le juge de fidélité reçoit le texte **complet** des passages cités, retrouvé dans Qdrant : l'API ne renvoie que
leurs 320 premiers caractères, et avec ces seuls extraits le juge rejetait des réponses pourtant correctes
(38 % de fidélité mesurée lors de la première série, artefact de mesure).

Français contre arabe : lire les colonnes FR et AR d'une même ligne.
Le reranking (`bge-reranker-v2-m3`) n'est pas évalué : Ollama ne sert pas ce type de modèle, et l'ajouter
imposerait PyTorch dans l'image de l'API. Il est présenté comme une perspective.
