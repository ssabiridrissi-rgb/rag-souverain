# Corpus

Deux collections, publiées officiellement en français **et** en arabe : 24 documents, versionnés dans le dépôt
(documents publics, environ 30 Mo) pour que le projet fonctionne dès le clonage.

## `climat` — GIEC (8 PDF)

| Fichier | Document | Pages |
|---------|----------|-------|
| `IPCC_AR6_WG1_SPM_French.pdf` / `IPCC_AR6_WG1_SPM_Arabic.pdf` | 6e rapport (AR6), groupe 1 : résumé à l'intention des décideurs | 40 |
| `IPCC-Special-Report-1.5-SPM_fr.pdf` / `IPCC-Special-Report-1.5_SPM_ar.pdf` | Rapport spécial « Réchauffement planétaire de 1,5 °C » (SR1.5) : résumé à l'intention des décideurs | 32 |
| `SR15_FAQs_french.pdf` / `SR15_FAQs_arabic.pdf` | SR1.5 : foire aux questions | 24 |
| `SR15_Headline_Statements_French.pdf` / `SR15_Headline_Statements_Arabic.pdf` | SR1.5 : messages clés | 2–3 |

Sources : https://www.ipcc.ch/report/ar6/wg1/resources/translations/ et https://www.ipcc.ch/sr15/

## `sante` — OMS (16 fichiers texte)

Huit fiches d'information, chacune en français (`_fr.txt`) et en arabe (`_ar.txt`) : paludisme, dengue,
diabète, hypertension, vaccination, eau potable, chaleur et santé, changement climatique. Chaque fichier commence
par l'adresse de la fiche et sa date.

Sources : https://www.who.int/fr/news-room/fact-sheets (français) et https://www.who.int/ar/news-room/fact-sheets (arabe).

## Charger le corpus

La pile doit tourner (`docker compose up -d` dans `deploy/compose`), puis, depuis la racine du dépôt :

```bash
python3 scripts/load_corpus.py --key dev-admin-key
```

Le script envoie chaque fichier à l'API (`POST /documents`), qui le dépose dans MinIO ; le worker l'indexe
automatiquement. Suivre l'indexation : `docker compose logs -f ingestion-worker`.

Pour ajouter un document : le placer dans `corpus/<collection>/` (PDF, DOCX ou TXT, nom parlant avec la langue)
et relancer le script, ou le déposer depuis la page **Corpus** de l'interface. Si on ajoute des questions
d'évaluation sur ce document, noter le fichier et la page dans `eval/questions.jsonl`.
