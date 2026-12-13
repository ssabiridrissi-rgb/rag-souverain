// Bloc de réponse sous la barre de recherche : chargement, erreur, refus ou réponse citée.
// Appelé par : AskView.tsx. Appelle : text.ts (découpage des [1]) et catalog.ts (couleurs).

import { hueFor } from "../lib/catalog";
import type { Strings } from "../lib/i18n";
import { splitCitations } from "../lib/text";
import type { AskResponse } from "../lib/types";

/** Ce que Answer reçoit de AskView. focusedId = numéro de la citation mise en avant (ou null). */
interface Props {
  t: Strings;
  asked: string;
  loading: boolean;
  error: string | null;
  response: AskResponse | null;
  focusedId: number | null;
  onFocus: (id: number | null) => void;
  onReset: () => void;
}

/**
 * Affiche l'un des 4 états possibles, dans cet ordre :
 * 1) chargement ("Recherche dans le corpus…") ; 2) erreur (ex. clé invalide) ;
 * 3) refus ("Ce n'est pas dans le corpus") ; 4) réponse avec ses sources numérotées.
 * Exemple pour 4) : "Le paludisme se transmet ... [1]." puis la source 1 avec son extrait.
 */
export function Answer({ t, asked, loading, error, response, focusedId, onFocus, onReset }: Props) {
  // aria-live="polite" : un lecteur d'écran annonce le nouveau contenu quand il apparaît.
  // dir="auto" : le navigateur choisit le sens d'écriture selon le texte (arabe ou français).
  if (loading) {
    return (
      <div className="answer" aria-live="polite">
        <p className="answer-asked" dir="auto">
          {asked}
        </p>
        <p className="thinking">{t.asking}</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="answer answer-error" role="alert">
        <p>{error}</p>
        <button type="button" className="ghost" onClick={onReset}>
          {t.newQuestion}
        </button>
      </div>
    );
  }

  if (!response) return null;

  if (!response.answered) {
    return (
      <div className="answer answer-refused" aria-live="polite">
        <p className="answer-asked" dir="auto">
          {asked}
        </p>
        <h2>{t.refusedTitle}</h2>
        <p dir="auto">{response.answer}</p>
        <p className="muted">{t.refusedHelp}</p>
        <button type="button" className="ghost" onClick={onReset}>
          {t.newQuestion}
        </button>
      </div>
    );
  }

  // Réponse citée. Chaque [n] devient un bouton : un clic met la source n en avant (et
  // un 2e clic l'enlève). Survoler une source fait pareil. Les autres sources sont grisées.
  // La couleur de la collection passe au CSS par la variable --hue.
  // La barre de score fait une largeur proportionnelle au score (0,82 -> 82 %).
  return (
    <article className="answer" aria-live="polite">
      <p className="answer-asked" dir="auto">
        {asked}
      </p>
      <p className="answer-text" dir="auto">
        {splitCitations(response.answer).map((part, i) =>
          part.kind === "text" ? (
            <span key={i}>{part.text}</span>
          ) : (
            <button
              key={i}
              type="button"
              className="cite"
              aria-pressed={focusedId === part.id}
              onClick={() => onFocus(focusedId === part.id ? null : part.id)}
            >
              {part.id}
            </button>
          ),
        )}
      </p>

      <h2 className="sources-title">{t.sources}</h2>
      <ol className="sources">
        {response.citations.map((c) => (
          <li
            key={c.id}
            className={focusedId === null || focusedId === c.id ? "" : "dimmed"}
            style={{ "--hue": hueFor(c.collection) } as React.CSSProperties}
            onMouseEnter={() => onFocus(c.id)}
            onMouseLeave={() => onFocus(null)}
          >
            <span className="source-id" aria-hidden="true">
              {c.id}
            </span>
            <div>
              <p className="source-file">
                {c.source}
                <span className="muted"> — {c.page ? `${t.page} ${c.page}` : t.noPage}</span>
              </p>
              <blockquote dir="auto">{c.excerpt}</blockquote>
              <div className="score" title={`${t.relevance} ${c.score.toFixed(2)}`}>
                <span style={{ width: `${Math.round(c.score * 100)}%` }} />
              </div>
            </div>
          </li>
        ))}
      </ol>

      <footer className="answer-footer">
        <span className="muted">{t.latency(response.latency_ms)}</span>
        <button type="button" className="ghost" onClick={onReset}>
          {t.newQuestion}
        </button>
      </footer>
    </article>
  );
}
