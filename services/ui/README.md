# Interface (chat + corpus)

React + TypeScript + three.js, servie par nginx. Inspirée de [learn-anything](https://learn-anything.xyz) :
fond presque noir, grand titre « Je veux savoir », listes de sujets à explorer, et un **globe de points**.

![Accueil](../../docs/img/ui-accueil.png)

## Le globe

Chaque point du globe représente un passage du corpus. Chaque collection occupe son propre
« continent » coloré (climat en bleu glacier, santé en rose). Quand une réponse arrive :

- les passages cités s'allument en doré et des arcs les relient ;
- le globe tourne pour les placer face à l'utilisateur ;
- survoler une source dans la liste met en valeur son point ;
- en cas de **refus**, le globe s'éteint : rien dans le corpus ne correspond.

La position d'un passage est calculée à partir de `collection + fichier + page` (hachage FNV-1a) :
le même passage s'allume toujours au même endroit (`src/lib/globe-map.ts`).

## Fonctionnalités

| Écran | Contenu |
|-------|---------|
| Demander | question libre ou sujet cliquable, filtre par collection, réponse avec marqueurs `[1]` cliquables, sources (fichier, page, extrait, pertinence), refus explicite |
| Corpus | dépôt glisser-déposer (PDF, DOCX, TXT) dans une collection, liste des documents indexés, suppression |
| Partout | bascule français / arabe avec mise en page de droite à gauche, clé d'accès (en-tête `X-API-Key`) |

## Mode démo

Si l'API est injoignable (pile Docker arrêtée), l'interface affiche des réponses d'exemple avec le badge
« Mode démo », pour pouvoir la montrer sans le back-end. Dès que l'API répond, elle passe en
« Connecté à l'API ». Les réponses d'exemple sont dans `src/lib/demo.ts`.

## Endpoints utilisés

| Méthode | Chemin | Usage |
|---------|--------|-------|
| `POST` | `/ask` | contrat `docs/contrats.md` §4.4 |
| `GET` | `/documents` | liste `[{source, collection, chunks, language, pages, ingested_at}]` |
| `POST` | `/documents` | multipart `file` + `collection` → dépôt dans MinIO |
| `DELETE` | `/documents/{collection}/{source}` | suppression dans MinIO |

## Souveraineté

Aucune ressource externe au chargement : la police (Readex Pro, qui couvre le latin et l'arabe)
est embarquée via `@fontsource`, three.js est empaqueté, et l'interface ne contacte que `/api`.

## Lancer

```bash
npm install
npm run dev        # http://localhost:3000, /api relayé vers http://localhost:8000
npm test           # tests de la logique (démo, citations, globe)
npm run build
```

Avec Docker : service `ui` du Compose, sur http://localhost:3000.
