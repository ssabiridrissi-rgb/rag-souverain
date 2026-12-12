// Page principale : le globe 3D, la barre de question, les filtres de collection et la réponse.
// Appelé par : App.tsx. Appelle : api.ts (ask), catalog.ts (collections et sujets),
// Globe.tsx (visualisation) et Answer.tsx (affichage de la réponse).

import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, ask } from "../lib/api";
import { COLLECTIONS, hueFor } from "../lib/catalog";
import type { Lang, Strings } from "../lib/i18n";
import type { AskResponse, Mode } from "../lib/types";
import { Answer } from "./Answer";
import { Globe, type GlobeState } from "./Globe";

/** Ce que AskView reçoit de App. onMode prévient App du mode ("live" ou "demo") pour le badge. */
interface Props {
  t: Strings;
  lang: Lang;
  apiKey: string;
  onMode: (mode: Mode) => void;
}

const COLLECTION_IDS = COLLECTIONS.map((c) => c.id);

/**
 * Page "Demander". Gère tout l'état d'une question : texte tapé, collections choisies,
 * chargement, réponse ou erreur, citation mise en avant.
 * Exemple : clic sur le sujet "Paludisme" -> envoie "Comment se transmet le paludisme ?"
 * -> le globe passe en "thinking", puis "answered" avec le point de la source allumé.
 */
export function AskView({ t, lang, apiKey, onMode }: Props) {
  const [question, setQuestion] = useState("");
  // Collections cochées. [] = toutes (comme côté API).
  const [selected, setSelected] = useState<string[]>([]);
  const [response, setResponse] = useState<AskResponse | null>(null);
  // La question réellement envoyée (affichée au-dessus de la réponse).
  const [asked, setAsked] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [focusedId, setFocusedId] = useState<number | null>(null);
  // Indice de la question d'exemple affichée dans le champ vide.
  const [hint, setHint] = useState(0);
  // Référence vers le champ de saisie, pour lui redonner le focus après "Nouvelle question".
  const inputRef = useRef<HTMLInputElement>(null);

  // Toutes les questions des sujets du catalogue, dans la langue courante.
  // useMemo : on ne recalcule la liste que si la langue change.
  const suggestions = useMemo(() => COLLECTIONS.flatMap((c) => c.topics.map((tp) => tp.question[lang])), [lang]);

  // Le texte grisé du champ change toutes les 3,6 s et montre de vraies questions du catalogue.
  // Désactivé si l'utilisateur a demandé moins d'animations dans son système (accessibilité).
  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const id = window.setInterval(() => setHint((h) => (h + 1) % suggestions.length), 3600);
    return () => window.clearInterval(id);
  }, [suggestions.length]);

  /**
   * Envoie une question à l'API et range le résultat dans l'état.
   * Ignore les questions de moins de 3 caractères (l'API les refuserait, 422)
   * et les clics pendant qu'une question est déjà en cours.
   */
  const submit = async (q: string) => {
    const text = q.trim();
    if (text.length < 3 || loading) return;
    setQuestion(text);
    setAsked(text);
    setLoading(true);
    setError(null);
    setResponse(null);
    setFocusedId(null);
    try {
      const result = await ask({ question: text, collections: selected }, apiKey);
      setResponse(result.data);
      onMode(result.mode);
    } catch (e) {
      // On traduit le code HTTP en message clair : 401 clé, 403 collection, 503 Ollama arrêté.
      const status = e instanceof ApiError ? e.status : 0;
      setError(
        status === 401 ? t.errUnauthorized : status === 403 ? t.errForbidden : status === 503 ? t.errModel : t.errGeneric,
      );
      // L'API a répondu (même avec une erreur) : on n'est donc pas en mode démo.
      onMode("live");
    } finally {
      setLoading(false);
    }
  };

  /** Efface la réponse et remet le curseur dans le champ, pour poser une nouvelle question. */
  const reset = () => {
    setResponse(null);
    setAsked("");
    setQuestion("");
    setError(null);
    setFocusedId(null);
    inputRef.current?.focus();
  };

  /** Coche ou décoche une collection dans les filtres. */
  const toggle = (id: string) =>
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  // État du globe : "thinking" pendant la recherche, puis "answered" ou "refused", sinon "idle".
  const state: GlobeState = loading
    ? "thinking"
    : response
      ? response.answered
        ? "answered"
        : "refused"
      : "idle";
  // Tant qu'il n'y a rien à afficher, on montre l'accueil (texte d'intro et sujets à explorer).
  const hasResult = Boolean(response || error || loading);

  // Le formulaire appelle submit ; "void" indique qu'on n'attend pas la promesse ici.
  // Le bouton est désactivé tant que la question fait moins de 3 caractères.
  // Sans résultat, on affiche les sujets cliquables de chaque collection ; avec un résultat, Answer.
  return (
    <main className={`ask ${hasResult ? "ask-has-result" : ""}`}>
      <div className="stage">
        <Globe
          collections={COLLECTION_IDS}
          citations={response?.citations ?? []}
          focusedId={focusedId}
          state={state}
        />
        {!hasResult && <p className="stage-hint">{t.dragHint}</p>}
      </div>

      <section className="column">
        <h1 className="headline">{t.headline}</h1>
        {!hasResult && <p className="lede">{t.lede}</p>}

        <form
          className="search"
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            void submit(question);
          }}
        >
          <input
            ref={inputRef}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={suggestions[hint] ?? t.placeholder}
            aria-label={t.placeholder}
            dir="auto"
            autoFocus
          />
          <button type="submit" className="primary" disabled={loading || question.trim().length < 3}>
            {t.ask}
          </button>
        </form>

        <fieldset className="scope">
          <legend>{t.inCollections}</legend>
          <button
            type="button"
            className="chip"
            aria-pressed={selected.length === 0}
            onClick={() => setSelected([])}
          >
            {t.allCollections}
          </button>
          {COLLECTIONS.map((c) => (
            <button
              key={c.id}
              type="button"
              className="chip"
              aria-pressed={selected.includes(c.id)}
              style={{ "--hue": hueFor(c.id) } as React.CSSProperties}
              onClick={() => toggle(c.id)}
            >
              <span className="chip-dot" aria-hidden="true" />
              {c.label[lang]}
            </button>
          ))}
        </fieldset>

        {hasResult ? (
          <Answer
            t={t}
            asked={asked}
            loading={loading}
            error={error}
            response={response}
            focusedId={focusedId}
            onFocus={setFocusedId}
            onReset={reset}
          />
        ) : (
          <nav className="explore" aria-label={t.explore}>
            {COLLECTIONS.map((c) => (
              <div key={c.id} className="explore-group" style={{ "--hue": hueFor(c.id) } as React.CSSProperties}>
                <h2>{c.label[lang]}</h2>
                <ul>
                  {c.topics.map((topic) => (
                    <li key={topic.fr}>
                      <button type="button" onClick={() => void submit(topic.question[lang])}>
                        {topic[lang]}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        )}
      </section>
    </main>
  );
}
