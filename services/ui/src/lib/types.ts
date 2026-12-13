// Types TypeScript des données échangées avec l'API.
// Copie du contrat 4.4 de docs/contrats.md (côté serveur : services/api/app/models.py).
// Utilisé par : api.ts, demo.ts et les composants. N'appelle rien (que des types).

/** Une source citée sous la réponse. Ex. : { id: 1, source: "OMS_paludisme_fr.txt", page: null, ... }. */
export interface Citation {
  id: number;
  source: string;
  page: number | null;
  collection: string;
  excerpt: string;
  score: number;
}

/** Réponse de /ask. answered=false = refus (le texte est alors le message de refus). */
export interface AskResponse {
  answered: boolean;
  answer: string;
  citations: Citation[];
  latency_ms: number;
}

/** Corps envoyé à /ask. collections=[] veut dire "toutes les collections autorisées". */
export interface AskRequest {
  question: string;
  collections: string[];
  top_k?: number;
}

/** Un document indexé, tel que renvoyé par GET /documents. */
export interface DocumentInfo {
  source: string;
  collection: string;
  chunks: number;
  language: "fr" | "ar" | "en" | "unknown";
  pages: number | null;
  ingested_at: string;
}

/** Une collection affichée sur la page d'accueil, avec ses sujets cliquables (voir catalog.ts). */
export interface CollectionInfo {
  id: string;
  label: { fr: string; ar: string };
  topics: { fr: string; ar: string; question: { fr: string; ar: string } }[];
}

/** "live" = on parle à la vraie API ; "demo" = API injoignable, réponses d'exemple. */
export type Mode = "live" | "demo";
