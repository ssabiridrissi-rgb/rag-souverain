// Client de l'API : toutes les requêtes HTTP de l'interface passent par ce fichier.
// Appelé par : AskView (question) et CorpusView (liste, dépôt, suppression de documents).
// Appelle : uniquement notre propre API, sous /api (redirigé vers FastAPI par Vite en dev
// et par nginx dans Docker). Si l'API est complètement injoignable, on bascule sur les
// données de démo (demo.ts) pour pouvoir quand même montrer l'interface.

import { DEMO_DOCUMENTS, demoAnswer } from "./demo";
import type { AskRequest, AskResponse, DocumentInfo, Mode } from "./types";

/** Erreur renvoyée par l'API avec son code HTTP (ex. 401, 403, 503). */
export class ApiError extends Error {
  constructor(public readonly status: number) {
    super(`API error ${status}`);
  }
}

const BASE = "/api";
// Codes qui veulent dire "pas d'API derrière le proxy" -> on passe en mode démo.
// 502/504 : le proxy (nginx ou Vite) n'arrive pas à joindre FastAPI. 501 : route pas implémentée.
const NOT_READY = new Set([501, 502, 504]);

/** Résultat d'un appel : les données, et "live" (vraie API) ou "demo" (données d'exemple). */
export interface Result<T> {
  data: T;
  mode: Mode;
}

/** En-têtes HTTP avec la clé d'API, si on en a une. Ex. : { "X-API-Key": "dev-admin-key" }. */
function headers(apiKey: string): HeadersInit {
  return apiKey ? { "X-API-Key": apiKey } : {};
}

/**
 * Fait un fetch vers /api + path. Renvoie la réponse, ou null si le réseau a échoué
 * (API arrêtée). On renvoie null au lieu de lever une erreur pour décider du mode démo.
 */
async function call(path: string, init: RequestInit): Promise<Response | null> {
  // Sécurité : l'URL finale doit rester sur notre propre site et sous /api/. Un nom de
  // fichier piégé (ex. "../../autre-site") ne peut donc pas envoyer la requête ailleurs.
  const url = new URL(`${BASE}${path}`, window.location.origin);
  if (url.origin !== window.location.origin || !url.pathname.startsWith(`${BASE}/`)) {
    throw new ApiError(400);
  }
  try {
    return await fetch(url, init);
  } catch {
    return null; // erreur réseau : l'API ne tourne pas
  }
}

/**
 * Pose une question à l'API (POST /api/ask).
 * Exemple : ask({ question: "Comment se transmet le paludisme ?", collections: ["sante"] }, "dev-admin-key")
 * -> { data: { answered: true, answer: "... [1]", citations: [...] }, mode: "live" }.
 * Lève ApiError pour une vraie erreur de l'API (401, 403, 503...).
 */
export async function ask(request: AskRequest, apiKey: string): Promise<Result<AskResponse>> {
  const response = await call("/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers(apiKey) },
    // top_k: 5 par défaut ; "...request" passe après, donc une valeur donnée par l'appelant gagne.
    body: JSON.stringify({ top_k: 5, ...request }),
  });
  if (!response || NOT_READY.has(response.status)) {
    await new Promise((r) => setTimeout(r, 1400)); // laisse le temps de voir l'état "recherche en cours"
    return { data: demoAnswer(request.question, request.collections), mode: "demo" };
  }
  if (!response.ok) throw new ApiError(response.status);
  return { data: (await response.json()) as AskResponse, mode: "live" };
}

/** Liste les documents indexés (GET /api/documents), ou la liste de démo si l'API est absente. */
export async function listDocuments(apiKey: string): Promise<Result<DocumentInfo[]>> {
  const response = await call("/documents", { headers: headers(apiKey) });
  if (!response || NOT_READY.has(response.status)) return { data: DEMO_DOCUMENTS, mode: "demo" };
  if (!response.ok) throw new ApiError(response.status);
  return { data: (await response.json()) as DocumentInfo[], mode: "live" };
}

/**
 * Envoie un fichier dans une collection (POST /api/documents, formulaire multipart).
 * Exemple : uploadDocument(<OMS_paludisme_fr.txt>, "sante", clé). Renvoie le mode utilisé.
 */
export async function uploadDocument(file: File, collection: string, apiKey: string): Promise<Mode> {
  // FormData = le même format qu'un formulaire HTML avec un champ fichier.
  const form = new FormData();
  form.append("file", file);
  form.append("collection", collection);
  const response = await call("/documents", { method: "POST", headers: headers(apiKey), body: form });
  if (!response || NOT_READY.has(response.status)) return "demo";
  if (!response.ok) throw new ApiError(response.status);
  return "live";
}

/** Supprime un document (DELETE /api/documents/<collection>/<fichier>). Renvoie le mode utilisé. */
export async function deleteDocument(collection: string, source: string, apiKey: string): Promise<Mode> {
  // On vérifie les deux morceaux avant de construire l'URL : une collection en minuscules
  // (ex. "sante") et un nom de fichier sans "/" ni "\" et qui ne commence pas par un point.
  if (!SAFE_COLLECTION.test(collection) || !SAFE_FILENAME.test(source)) throw new ApiError(400);
  // encodeURIComponent protège les espaces et caractères spéciaux du nom de fichier dans l'URL.
  const path = `/documents/${encodeURIComponent(collection)}/${encodeURIComponent(source)}`;
  const response = await call(path, { method: "DELETE", headers: headers(apiKey) });
  if (!response || NOT_READY.has(response.status)) return "demo";
  if (!response.ok) throw new ApiError(response.status);
  return "live";
}

/** Nom de collection valide, comme dans le contrat MinIO (premier dossier de la clé). */
const SAFE_COLLECTION = /^[a-z0-9][a-z0-9_-]{0,62}$/;
/** Nom de fichier valide : pas de dossier, pas de "..", pas de fichier caché. */
const SAFE_FILENAME = /^[^/\\.][^/\\]{0,254}$/;

/** Extensions acceptées, comme côté API et worker (le "i" ignore les majuscules : ".PDF" passe). */
export const SUPPORTED = /\.(pdf|docx|txt)$/i;
