// Barre du haut : logo, menu (Demander / Corpus), badge du mode, bouton de langue et clé d'API.
// Appelé par : App.tsx. N'appelle pas l'API : il prévient App via les fonctions reçues
// (onApiKey, onToggleLang), et c'est App qui garde les valeurs.

import { useState } from "react";
import type { View } from "../App";
import type { Strings } from "../lib/i18n";
import type { Mode } from "../lib/types";

/** Ce que Header reçoit de App. */
interface Props {
  t: Strings;
  view: View;
  mode: Mode | null;
  apiKey: string;
  onApiKey: (key: string) => void;
  onToggleLang: () => void;
}

/**
 * Affiche l'en-tête. Le badge indique "Connecté à l'API" ou "Mode démo".
 * Le panneau de la clé s'ouvre au clic ; la clé tapée n'est envoyée à App qu'au clic sur Enregistrer.
 */
export function Header({ t, view, mode, apiKey, onApiKey, onToggleLang }: Props) {
  const [open, setOpen] = useState(false);
  // Brouillon de la clé : on peut taper sans changer la vraie clé tant qu'on n'a pas validé.
  const [draft, setDraft] = useState(apiKey);

  // Le lien actif du menu reçoit aria-current="page" (utile aux lecteurs d'écran et au style CSS).
  // Le logo est un petit SVG : 7 points autour d'un point central doré, comme le globe.
  // e.preventDefault() empêche le formulaire de recharger la page à l'envoi.
  return (
    <header className="header">
      <a className="brand" href="#">
        <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true">
          <g fill="currentColor" opacity="0.7">
            <circle cx="16" cy="6" r="1.7" />
            <circle cx="8.5" cy="10.5" r="1.7" />
            <circle cx="23.5" cy="10.5" r="1.7" />
            <circle cx="6" cy="18" r="1.7" />
            <circle cx="26" cy="18" r="1.7" />
            <circle cx="10.5" cy="25" r="1.7" />
            <circle cx="21.5" cy="25" r="1.7" />
          </g>
          <circle cx="16" cy="16" r="3.2" fill="var(--glow)" />
        </svg>
        <span>{t.brand}</span>
      </a>

      <nav className="nav" aria-label="Navigation principale">
        <a href="#" aria-current={view === "ask" ? "page" : undefined}>
          {t.navAsk}
        </a>
        <a href="#corpus" aria-current={view === "corpus" ? "page" : undefined}>
          {t.navCorpus}
        </a>
      </nav>

      <div className="header-tools">
        {mode && (
          <span className={`mode mode-${mode}`} title={mode === "demo" ? t.demoNote : undefined}>
            <span className="mode-dot" aria-hidden="true" />
            {mode === "demo" ? t.demoBadge : t.liveBadge}
          </span>
        )}
        <button type="button" className="ghost" onClick={onToggleLang}>
          {t.switchLang}
        </button>
        <div className="key">
          <button type="button" className="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
            {t.apiKey}
          </button>
          {open && (
            <form
              className="key-panel"
              onSubmit={(e) => {
                e.preventDefault();
                onApiKey(draft.trim());
                setOpen(false);
              }}
            >
              <label htmlFor="api-key">{t.apiKey}</label>
              <input
                id="api-key"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                autoComplete="off"
                spellCheck={false}
              />
              <p>{t.apiKeyHelp}</p>
              <button type="submit" className="primary">
                {t.save}
              </button>
            </form>
          )}
        </div>
      </div>
    </header>
  );
}
