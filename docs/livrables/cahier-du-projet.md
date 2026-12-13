> Cahier du projet, version de référence (7 décembre 2026, avec les résultats de l'évaluation). Le PDF à côté en est l'export.

# Cahier du projet — RAG souverain

7 décembre 2026 · Mohamed Bouhassoune et Saad Sabir Idrissi

Souverain est un assistant de questions-réponses qui tourne entièrement sur nos propres serveurs. Il répond en français ou en arabe à partir des rapports du GIEC et des fiches de l'OMS, cite le document et la page de chaque affirmation, et refuse de répondre quand le corpus ne contient pas l'information.

Projet 5 « Concevoir le système RAG », cours Cloud & IA du Pr. Mohammed Ameksa, Université Mundiapolis. Code : [ssabiridrissi-rgb/rag-souverain](https://github.com/ssabiridrissi-rgb/rag-souverain).

## Le problème

Un grand modèle de langage (LLM) répond avec assurance, même quand il ne sait pas : il invente, et on ne peut pas vérifier d'où vient l'information. Le RAG (Retrieval-Augmented Generation) corrige cela en deux temps : on **cherche** d'abord les passages pertinents dans nos documents, puis on demande au LLM de **répondre uniquement à partir de ces passages**, en les citant.

Le sujet ajoute une contrainte forte : la **souveraineté**. Une université, une administration ou un hôpital ne peut pas envoyer ses documents internes à une API américaine. Tout doit donc tourner en local : le stockage, le calcul des embeddings, la recherche et la génération.

Ce que le système doit faire, d'après le sujet :

- ingérer automatiquement les PDF, DOCX et TXT déposés, en français, arabe et anglais ;
- répondre avec la source (document et page) de chaque affirmation ;
- **refuser** explicitement quand l'information n'est pas dans le corpus ;
- contrôler l'accès par collection de documents ;
- être découpé en services séparés, déployés avec Docker Compose puis Kubernetes, avec une CI/CD ;
- être évalué, avec une comparaison de choix d'architecture publiable dans un article.

## Le corpus

Nous utilisons deux collections, chacune publiée officiellement en français ET en arabe par une organisation de l'ONU. Le droit marocain, choisi par la plupart des groupes, a été écarté.

| Collection | Contenu | Langues | Pourquoi |
|------------|---------|---------|----------|
| climat | GIEC : résumé à l'intention des décideurs du groupe 1 de l'AR6, et pour le rapport spécial « Réchauffement planétaire de 1,5 °C » (SR1.5) le résumé, la foire aux questions et les messages clés — 8 PDF | FR, AR (traductions officielles) | Corpus parallèle : la même question peut être posée dans les deux langues et les résultats comparés ; sujet scientifique lié au Maroc (sécheresse, eau) |
| sante | 8 fiches d'information de l'OMS (paludisme, dengue, diabète, hypertension, vaccination, eau potable, chaleur et santé, changement climatique) — 16 fichiers texte | FR, AR | Documents courts et nombreux ; le refus devient une vraie fonctionnalité (pas de diagnostic) |

Au total 24 documents, chacun présent dans les deux langues. Les résumés des groupes 2 et 3 de l'AR6 n'étant pas disponibles en arabe dans une version exploitable, le rapport spécial 1,5 °C les remplace : il est traduit officiellement en arabe et couvre les impacts et les trajectoires d'émissions.

Avoir deux collections permet aussi de montrer le contrôle d'accès : une clé « public » ne voit que climat, une clé « admin » voit tout.

Le système ne dépend pas du corpus : une collection est simplement un dossier dans MinIO (climat/…, sante/…). Changer de corpus ne demande aucune modification de code.

## Architecture

Le système tient en sept services qui tournent tous sur nos machines : aucun n'appelle un service extérieur.

![Architecture : 7 services et 2 flux, ingestion et question](../img/architecture.png)

architecture · 7 services, 2 flux

Deux flux le traversent : l'ingestion (un document déposé dans MinIO finit indexé dans Qdrant) et l'interrogation (une question posée dans l'interface repart avec une réponse citée). Ollama et Qdrant sont partagés par les deux.

## Le parcours d'un document

Un document déposé devient interrogeable en quelques secondes, sans intervention humaine. C'est le travail du service ingestion-worker.

1.  **Dépôt** — l'utilisateur dépose climat/IPCC_AR6_WG1_SPM_French.pdf dans MinIO (via l'interface ou la console). Le premier dossier du chemin est la collection.
2.  **Événement** — MinIO pousse automatiquement un message dans la liste Redis minio_events. Le worker l'attend avec BLPOP : il ne consomme rien quand rien n'arrive.
3.  **Extraction** — le texte est extrait page par page (PyMuPDF pour les PDF, python-docx pour les DOCX, lecture directe pour les TXT, y compris en encodage arabe Windows).
4.  **Découpage** — le texte est coupé en segments d'environ 500 caractères avec 75 caractères de chevauchement (taille choisie par l'évaluation, voir plus bas). On coupe d'abord sur les paragraphes, puis les phrases, puis les mots. Un segment ne traverse jamais une page : la citation de page reste exacte.
5.  **Langue** — chaque document est étiqueté fr, ar ou en.
6.  **Vecteur dense** — chaque segment est transformé en vecteur de 1 024 nombres par le modèle bge-m3 (Ollama). Deux textes de même sens, même dans deux langues différentes, ont des vecteurs proches.
7.  **Vecteur creux BM25** — chaque segment reçoit aussi un vecteur « mots-clés » calculé par notre encodeur ragcore. Il normalise l'arabe : suppression des voyelles courtes (tashkeel), unification des formes de l'alef et de la ta marbuta.
8.  **Indexation** — les deux vecteurs et les métadonnées (collection, fichier, page, langue, date) sont écrits dans Qdrant.

Trois règles garantissent que l'index reste propre :

- un document redéposé remplace ses anciens segments au lieu de les dupliquer (identifiants calculés à partir du chemin du fichier) ;
- un document supprimé de MinIO disparaît de l'index ;
- au démarrage, le worker compare le bucket et l'index et rattrape ce qu'il a manqué pendant son arrêt. Un document en erreur est mis de côté dans minio_events:failed sans bloquer les autres.

## Le parcours d'une question

Une question traverse six étapes, et peut s'arrêter sur un refus à deux endroits. C'est le travail du service api (endpoint POST /ask).

1.  **Contrôle d'accès** — la clé envoyée dans l'en-tête X-API-Key donne une liste de collections autorisées. Sans clé valide : erreur 401. Aucune collection autorisée : erreur 403.
2.  **Encodage de la question** — la question reçoit les mêmes deux vecteurs qu'un segment : dense (bge-m3) et BM25 (ragcore.encode_query).
3.  **Recherche hybride** — Qdrant cherche les 20 segments les plus proches selon le sens (dense) et les 20 meilleurs selon les mots-clés (BM25), filtrés sur les collections autorisées, puis fusionne les deux classements (RRF). On garde les 5 premiers.
4.  **Premier refus possible** — si le meilleur score de similarité est sous le seuil (SCORE_THRESHOLD, 0,55 après calibrage), on répond « Je ne trouve pas cette information dans les documents disponibles » sans même appeler le LLM.
5.  **Génération** — le LLM local (qwen2.5:7b) reçoit les extraits numérotés \[1\] à \[5\] et une consigne stricte : répondre uniquement à partir des extraits, citer les numéros, répondre dans la langue de la question.
6.  **Second refus possible** — si le LLM juge que les extraits ne contiennent pas la réponse, il renvoie la phrase de refus.

La réponse renvoyée à l'interface contient le texte avec ses marqueurs \[1\], la liste des sources (fichier, page, extrait, score), un indicateur answered et le temps de réponse. Le format exact est fixé dans docs/contrats.md (section 4.4).

## Les choix techniques

Chaque choix a été comparé à au moins une alternative. Le détail est dans docs/adr/0001-architecture.md.

| Besoin                       | Choix                                                 | Alternative écartée              | Pourquoi                                                                                                                   |
|------------------------------|-------------------------------------------------------|----------------------------------|----------------------------------------------------------------------------------------------------------------------------|
| Base vectorielle             | Qdrant                                                | pgvector                         | Recherche hybride native (dense + BM25 + fusion RRF), filtres indexés pour l'accès par collection, tableau de bord intégré |
| Modèles                      | Ollama (bge-m3, qwen2.5:7b)                           | vLLM                             | vLLM vise les GPU NVIDIA, absents de nos Mac M1 ; Ollama sert embeddings et LLM avec un seul serveur                       |
| Déclenchement de l'ingestion | MinIO → Redis → worker                                | Webhook HTTP                     | Avec un webhook, un événement est perdu si le worker est arrêté ; avec Redis il attend dans la file                        |
| Recherche par mots-clés      | Encodeur BM25 maison (libs/ragcore)                   | Modèle Qdrant/bm25 via fastembed | Aucun modèle à télécharger, normalisation de l'arabe maîtrisée                                                             |
| Découpage                    | Caractères, sans traverser les pages                  | Découpage par nombre de tokens   | Indépendant du modèle, identique pour les trois langues, citation de page exacte                                           |
| Code partagé                 | Bibliothèque ragcore installée par le worker et l'API | Code copié dans chaque service   | Le worker et l'API doivent calculer exactement les mêmes identifiants et la même tokenisation                              |
| Interface                    | React + three.js, police embarquée                    | Streamlit                        | Interface sur mesure (globe 3D, arabe de droite à gauche), aucune ressource chargée depuis Internet                        |

**Contrainte matérielle.** Docker sur macOS n'a pas accès au GPU du Mac. En développement, Ollama tourne donc directement sur le Mac et les conteneurs l'appellent via host.docker.internal. Dans Kubernetes, Ollama a son propre déploiement avec un modèle plus petit pour la démonstration.

## L'interface

L'interface reprend l'esprit du site learn-anything : fond presque noir, grand titre « Je veux savoir », sujets à explorer, et un globe de points en 3D qu'on fait tourner à la souris.

Le globe représente le corpus. Chaque point est un passage, chaque collection occupe un « continent » coloré (climat en bleu, santé en rose). Quand une réponse arrive, les passages cités s'allument en doré, des arcs les relient et le globe tourne pour les montrer. En cas de refus, le globe s'éteint. La position d'un passage est calculée à partir de sa collection, de son fichier et de sa page : il s'allume toujours au même endroit.

- **Demander** : question libre ou sujet cliquable, filtre par collection, marqueurs \[1\] cliquables, liste des sources avec extrait et barre de pertinence.
- **Corpus** : dépôt par glisser-déposer dans une collection, liste des documents indexés, suppression.
- **Bilingue** : un bouton fait passer toute l'interface en arabe, de droite à gauche. Une question posée en arabe reçoit une réponse en arabe.
- **Mode démo** : tant que l'API ne répond pas encore, l'interface affiche des réponses d'exemple avec un badge « Mode démo », puis bascule seule quand l'API est prête.
- **Souveraineté** : la police (Readex Pro, latin et arabe) et three.js sont embarqués ; l'interface ne contacte que notre API.

Technique : React 19, TypeScript, three.js avec un shader de points sur mesure, servi par nginx. Captures dans docs/img/.

## Déploiement

Le même code tourne en développement avec Docker Compose et en production avec Kubernetes ; la CI vérifie chaque modification et publie les images.

**Docker Compose (développement).** Une commande, docker compose up -d --build, lance MinIO, Redis, Qdrant, le worker, l'API et l'interface. Un petit job minio-init crée le bucket documents et branche les événements vers Redis. Chaque service a un healthcheck et ses données sont dans des volumes persistants.

| Adresse                         | Service                     |
|---------------------------------|-----------------------------|
| http://localhost:3000           | Interface                   |
| http://localhost:8000/docs      | API (documentation Swagger) |
| http://localhost:9001           | Console MinIO               |
| http://localhost:6333/dashboard | Tableau de bord Qdrant      |

**Kubernetes (Minikube).** Un Deployment et un Service par composant, un PersistentVolumeClaim pour MinIO, Qdrant, Redis et les modèles Ollama, un ConfigMap pour la configuration, un Secret pour les identifiants et les clés API, un Ingress pour l'interface et l'API. Sur Minikube, nos images sont construites sur la machine et chargées dans le cluster (`deploy/k8s/minikube-images.sh`) ; une variante `overlays/ghcr` utilise les images publiées par la CI, pour un vrai cluster.

**CI/CD (GitHub Actions).** À chaque push et pull request : lint (ruff) et tests (pytest) des services Python, typage, tests (vitest) et build de l'interface, validation du fichier Compose. Sur main, les quatre images (worker, API, interface, MinIO) sont construites et publiées sur le registre GitHub (GHCR). Livraison continue : Argo CD dans le cluster surveille `deploy/k8s/overlays/ghcr` et applique chaque changement (GitOps).

**Incidents du premier lancement.** Trois problèmes sont apparus au premier `docker compose up` sur un Mac, et ont été corrigés :

- MinIO a retiré ses images Docker (Docker Hub et quay.io) en septembre 2026 : nous construisons désormais le serveur et le client `mc` depuis les sources officielles, aux mêmes versions (`deploy/compose/minio/Dockerfile`). Le système ne dépend plus d'une image tierce, ce qui va dans le sens de la souveraineté.
- Le worker plantait toutes les 5 secondes quand la file Redis était vide : le délai de lecture de la connexion était plus court que l'attente du `BLPOP`. Le délai est maintenant de 15 s.
- Une réponse prend 40 à 60 s sur un MacBook M1 : c'est le coût d'un LLM de 7 milliards de paramètres en local. Pistes : moins de passages dans le prompt (`TOP_K=3`), un modèle de 3 milliards, et surtout l'affichage de la réponse au fil de l'eau (streaming).

## Évaluation

L'évaluation mesure trois choses : le système trouve-t-il les bons passages, répond-il fidèlement à ce qu'il cite, et refuse-t-il quand il le faut. Tout se fait en local, Ollama servant aussi de juge.

**Jeu de test** (`eval/questions.jsonl`). 60 questions écrites à la main à partir du corpus, chacune avec sa réponse attendue et le document et la page où elle se trouve :

- 25 questions posées dans les deux langues, soit 50 questions : 12 paires sur le GIEC (corpus parallèle, page relevée dans chaque version), 13 paires sur les fiches de l'OMS ;
- 10 questions hors corpus (6 en français, 4 en arabe), dont certaines proches du domaine (tuberculose, Alzheimer, COVID-19 au Maroc) pour éprouver le refus.

| Mesure | Ce qu'elle dit | Comment |
|--------|----------------|---------|
| Taux de réponse | Répond-il aux questions du corpus ? En français et en arabe ? | Comptage |
| Bonne source | Le document (et la page pour les PDF) attendu fait-il partie des passages cités ? | Comparaison avec `expected_sources` |
| Fidélité | Chaque affirmation est-elle soutenue par les extraits cités ? | Juge local (qwen2.5:7b), réponse OUI / NON |
| Refus corrects | Refuse-t-il les 10 questions hors corpus ? | Comptage |
| Latence | Temps de réponse, médiane et 95e centile | Mesuré par le script |

Le seuil de refus `SCORE_THRESHOLD` est calibré à part (`eval/calibrate_threshold.py`) : pour chaque question, on mesure la similarité du passage le plus proche, puis on choisit le seuil le plus haut qui laisse passer toutes les questions du corpus. Les questions hors corpus au-dessus du seuil sont arrêtées par le second refus, celui du LLM.

**Expériences pour l'article.** On fait varier un réglage à la fois ; tout se pilote par la configuration, sans modifier le code, et un script enchaîne les exécutions (`eval/run_experiments.sh`) :

1. taille des segments : 500, 1 000 et 1 500 caractères (réindexation complète à chaque fois) ;
2. recherche dense seule contre recherche hybride dense + BM25 (`RETRIEVAL_MODE`) ;
3. question en français contre la même question en arabe (colonnes FR et AR d'une même exécution) ;
4. avec ou sans normalisation de l'arabe dans BM25 (`ARABIC_NORMALIZE`, réindexation).

Le reranking (`bge-reranker-v2-m3`) reste une perspective : Ollama ne sert pas les modèles de reranking, et l'ajouter imposerait PyTorch dans l'image de l'API (plus de 2 Go).

L'hypothèse à tester : la recherche hybride et la normalisation améliorent surtout les questions en arabe, où le modèle dense est plus faible.

**Résultats.** Première série, 7 décembre 2026, sur un MacBook Pro M1 (16 Go), qwen2.5:7b. Une ligne par configuration ; la référence de cette série était la recherche hybride avec des segments de 1 000 caractères. Fichiers : `eval/results/`.

| Configuration | Répond (corpus) | FR | AR | Bonne source | Source FR | Source AR | Refus corrects | Latence médiane |
|---|---|---|---|---|---|---|---|---|
| hybride, 1 000 caractères | 94 % | 96 % | 92 % | 92 % | 92 % | 92 % | 100 % | 20 s |
| dense seule, 1 000 caractères | 94 % | 96 % | 92 % | 78 % | 96 % | **60 %** | 100 % | 17 s |
| hybride sans normalisation de l'arabe | 94 % | 96 % | 92 % | 92 % | 92 % | 92 % | 100 % | 11 s |
| **hybride, 500 caractères** | **98 %** | **100 %** | **96 %** | **94 %** | **100 %** | 88 % | 100 % | **11 s** |
| hybride, 1 500 caractères | 96 % | 100 % | 92 % | 88 % | 92 % | 84 % | 100 % | 22 s |
| **configuration retenue** : hybride, 500 caractères, seuil 0,55 | **98 %** | **100 %** | **96 %** | **96 %** | **100 %** | **92 %** | **100 %** | **12 s** |

Pourcentages sur 50 questions du corpus (25 par langue) et 10 hors corpus. « Bonne source » : le document attendu, et la page pour les PDF, fait partie des passages cités.

Ce que montrent ces chiffres :

1. **BM25 est indispensable pour l'arabe.** Sans lui, le système retrouve encore le bon document pour 96 % des questions françaises, mais seulement pour 60 % des questions arabes ; avec la recherche hybride, l'arabe remonte à 92 %. C'est l'hypothèse de départ, confirmée : le modèle dense bge-m3 est plus faible en arabe, et la correspondance exacte des mots (chiffres, termes techniques) compense.
2. **Des segments courts sont plus précis.** À 500 caractères, le système répond à 98 % des questions et cite la bonne source dans 94 % des cas, contre 88 % à 1 500. Le prompt envoyé au LLM est aussi plus court : latence médiane de 11 s, contre 22 s à 1 500 caractères. La latence varie toutefois d'une exécution à l'autre sur un portable (11 s aussi pour la série sans normalisation, à 1 000 caractères), ce chiffre est donc indicatif. Nous avons retenu **500 caractères**.
3. **La normalisation de l'arabe ne change presque rien sur ce corpus** : mêmes scores, et 52 questions sur 60 citent exactement les mêmes passages. Les PDF arabes du GIEC contiennent peu de voyelles courtes (tashkeel), et les fiches de l'OMS n'en ont presque pas. Elle reste utile pour des textes vocalisés (religieux, pédagogiques) ; c'est une piste à tester avec un autre corpus.
4. **Le refus fonctionne** : les 10 questions hors corpus sont refusées dans toutes les configurations, y compris les plus proches du domaine (tuberculose, Alzheimer, COVID-19 au Maroc).
5. **Français et arabe** : avec la configuration retenue, l'écart reste faible (100 % contre 96 % de réponses) ; les échecs résiduels sont en arabe, surtout sur des chiffres (concentration de CO2 en 2019). L'extraction du texte arabe des PDF du GIEC est en partie dégradée (lettres liées mal ordonnées, formes de présentation Unicode), ce qui pénalise ces questions.

**Seuil de refus.** Avec 0,55, toutes les questions du corpus passent et 7 questions hors corpus sur 10 sont refusées sans appeler le LLM (économie de 10 à 20 s par question) ; les 3 autres sont refusées par le LLM. À 0,60, une question du corpus serait déjà rejetée : 0,55 est le meilleur compromis.

| Seuil | Questions du corpus transmises au LLM | Hors corpus refusées sans LLM |
|---|---|---|
| 0,50 | 50/50 | 6/10 |
| **0,55** | **50/50** | **7/10** |
| 0,60 | 49/50 | 10/10 |
| 0,65 | 43/50 | 10/10 |

**Fidélité.** Sur la configuration retenue, le juge local estime fidèles **88 % des réponses (43 sur 49)**. Une première mesure (38 %) était faussée : le juge ne voyait que les 320 premiers caractères de chaque passage cité et rejetait des réponses exactes ; il reçoit désormais le passage complet.

Les 6 réponses jugées non fidèles sont toutes en arabe. Relues à la main : 3 sont de vraies erreurs (45 % devenu 50 % pour la baisse des émissions en 2030 ; une réponse confuse sur les récifs coralliens, tirée d'un passage dont le texte arabe est mal extrait ; une réponse à côté de la question sur l'hypertension), et 3 sont exactes mais rejetées par un juge trop sévère (505 000 décès, 489 000 décès, 0,2 °C par décennie). La fidélité réelle est donc d'environ 94 % (46 sur 49), et les erreurs restantes viennent de l'arabe.

**Configuration retenue** : recherche hybride, segments de 500 caractères (75 de chevauchement), seuil de refus 0,55, normalisation de l'arabe conservée. Elle répond à 98 % des questions du corpus, cite la bonne source dans 96 % des cas (100 % en français, 92 % en arabe), refuse les 10 questions hors corpus, en 12 s de latence médiane.

## Organisation et avancement

Le projet est réalisé en binôme sur un dépôt GitHub commun, chacun responsable d'un des deux flux de l'architecture :

| | Saad Sabir Idrissi — les données | Mohamed Bouhassoune — le RAG et le déploiement |
|---|---|---|
| Rôle | Du document au passage indexé : extraction des PDF, découpage, normalisation FR/AR, embeddings, BM25, indexation, événements MinIO → Redis | De la question à la réponse : recherche hybride, génération, citations, refus, clés d'accès, interface, évaluation ; Docker Compose, Kubernetes, CI/CD |
| Code | `libs/ragcore`, `services/ingestion-worker`, `corpus/`, `scripts/` | `services/api`, `services/ui`, `eval/`, `deploy/`, `.github/` |

| Tâche | État |
| --- | --- |
| Architecture, contrats, `ragcore`, worker, Docker Compose, interface, CI | Fait |
| API `/ask` et `/documents`, contrôle d'accès | Fait |
| Corpus, premier lancement, manifests Kubernetes et Argo CD, jeu d'évaluation | Fait |
| Exécution des expériences et résultats | Fait |
| Déploiement Minikube, dépôt final | En cours |

Règles de travail : une branche par tâche, fusion dans main par pull request relue par l'autre, messages de commit au format Conventional Commits (feat(worker): …).

- [x] Fondations : dépôt, structure, Docker Compose, CI
- [x] Worker d'ingestion complet, 25 tests
- [x] Bibliothèque partagée ragcore, 10 tests
- [x] Interface 3D bilingue, 11 tests
- [x] API : /ask avec recherche hybride, refus et citations ; /documents et contrôle d'accès par clé, 20 tests
- [x] Premier lancement complet sur un Mac (docker compose up)
- [x] Indexation du corpus GIEC + OMS (24 documents)
- [x] Manifests Kubernetes, PV/PVC, Argo CD, image MinIO construite depuis les sources
- [x] Jeu de 60 questions et scripts d'expériences
- [x] Exécution des expériences et report des résultats
- [ ] Déploiement sur Minikube et captures
- [ ] Rapport et présentation finale

## Glossaire

Les notions qu'il faut savoir expliquer en une phrase à la soutenance.

| Terme                     | En une phrase                                                                                                                     |
|---------------------------|-----------------------------------------------------------------------------------------------------------------------------------|
| RAG                       | Chercher d'abord les passages utiles dans nos documents, puis faire rédiger la réponse par un LLM à partir de ces seuls passages. |
| LLM                       | Modèle de langage qui génère du texte (ici qwen2.5:7b, exécuté en local par Ollama).                                              |
| Embedding (vecteur dense) | Liste de nombres qui résume le sens d'un texte ; deux textes proches en sens ont des vecteurs proches.                            |
| Similarité cosinus        | Mesure de proximité entre deux vecteurs, de -1 à 1 ; c'est le score de la recherche dense.                                        |
| Segment (chunk)           | Morceau de document d'environ 500 caractères, l'unité qu'on indexe et qu'on cite.                                                 |
| Chevauchement (overlap)   | Texte répété entre deux segments voisins, pour ne pas couper une idée en deux.                                                    |
| BM25                      | Score classique de recherche par mots-clés : un mot rare et répété dans un segment pèse lourd.                                    |
| IDF                       | Partie de BM25 qui donne plus de poids aux mots rares dans le corpus ; Qdrant la calcule pour nous.                               |
| Vecteur creux (sparse)    | Vecteur où seuls les mots présents ont une valeur ; c'est ainsi qu'on stocke BM25 dans Qdrant.                                    |
| Recherche hybride         | Combiner recherche par le sens (dense) et par les mots (BM25) pour profiter des deux.                                             |
| RRF                       | Reciprocal Rank Fusion : fusionne deux classements en additionnant 1/(rang + k) de chaque résultat.                               |
| Reranking                 | Second tri, plus précis et plus lent, des meilleurs résultats par un modèle dédié.                                                |
| Hallucination             | Réponse inventée par un LLM, non fondée sur une source. Le RAG et le refus la limitent.                                           |
| Seuil de refus            | Score minimal sous lequel on considère que le corpus ne contient pas la réponse.                                                  |
| Stockage objet (MinIO)    | Stockage de fichiers accessible par API, compatible avec Amazon S3.                                                               |
| Base vectorielle (Qdrant) | Base qui stocke des vecteurs et retrouve vite les plus proches d'un vecteur donné.                                                |
| Idempotent                | Qu'on peut refaire sans effet de bord : réindexer un document ne crée pas de doublons.                                            |
| PV / PVC                  | Dans Kubernetes, un volume de stockage (PV) et la demande d'un service pour en obtenir un (PVC).                                  |
| GitOps (Argo CD)          | Le dépôt Git décrit l'état voulu du cluster ; un outil applique automatiquement chaque changement.                                |
| Tashkeel                  | Voyelles courtes de l'arabe, souvent absentes des textes ; on les retire pour que les mots se retrouvent.                         |

## Sources

- [Rapport spécial du GIEC « Réchauffement planétaire de 1,5 °C » : résumé, FAQ et messages clés, traductions](https://www.ipcc.ch/sr15/)
- [Traductions du rapport AR6 du GIEC, groupe 1](https://ipcc.ch/report/ar6/wg1/resources/translations/) — résumé pour les décideurs disponible en arabe et en français
- [Résumé du groupe 1 du GIEC, version française](https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_SummaryVolume_French.pdf)
- [Exemple de fiche d'information de l'OMS en français (catalogue des fiches : who.int/fr/news-room/fact-sheets)](https://www.who.int/fr/news-room/fact-sheets/detail/injections)
- [Livret d'éducation financière de l'OIT pour le Maroc, arabe et français](https://www.ilo.org/resource/training-material/financial-education-youth-and-women-morocco-%E2%80%93-trainees-booklet) — piste de corpus écartée
- [Dépôt du projet](https://github.com/ssabiridrissi-rgb/rag-souverain)
