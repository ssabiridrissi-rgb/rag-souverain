// Composant racine de l'interface : il garde la langue, la clé d'API et la vue affichée.
// Appelé par : main.tsx. Appelle : Header (barre du haut), AskView (page de questions)
// ou CorpusView (page d'administration des documents), et storage pour se souvenir des choix.

import { useEffect, useState } from "react";
import { AskView } from "./components/AskView";
import { CorpusView } from "./components/CorpusView";
import { Header } from "./components/Header";
import { STRINGS, type Lang } from "./lib/i18n";
import { load, save } from "./lib/storage";
import type { Mode } from "./lib/types";

/** Les deux pages de l'application : "ask" (questions) et "corpus" (documents). */
export type View = "ask" | "corpus";

/**
 * Lit la page à afficher dans l'URL.
 * Exemple : "http://localhost:3000/#corpus" -> "corpus" ; sans "#corpus" -> "ask".
 */
function viewFromHash(): View {
  return window.location.hash === "#corpus" ? "corpus" : "ask";
}

/**
 * L'application entière. Ne reçoit rien et affiche l'en-tête plus la page courante.
 * La navigation passe par le "#" de l'URL : pas besoin de routeur ni de serveur.
 */
export function App() {
  // Les fonctions passées à useState ne sont lues qu'au premier affichage (valeur initiale).
  // La langue et la clé sont relues dans le navigateur pour ne pas les redemander.
  const [lang, setLang] = useState<Lang>(() => (load("lang", "fr") === "ar" ? "ar" : "fr"));
  const [apiKey, setApiKey] = useState(() => load("apiKey", "dev-admin-key"));
  const [view, setView] = useState<View>(viewFromHash);
  // null tant qu'on n'a pas encore contacté l'API ; ensuite "live" ou "demo".
  const [mode, setMode] = useState<Mode | null>(null);
  // t = tous les textes de l'interface dans la langue choisie (t.ask, t.sources...).
  const t = STRINGS[lang];

  // À chaque changement de langue : on règle la langue et le sens d'écriture de la page.
  // dir="rtl" fait passer toute la mise en page de droite à gauche pour l'arabe.
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    save("lang", lang);
  }, [lang]);

  // On écoute les changements du "#" de l'URL (clic sur un lien du menu, bouton retour).
  // La fonction renvoyée retire l'écouteur quand le composant disparaît.
  useEffect(() => {
    const onHash = () => setView(viewFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const updateKey = (key: string) => {
    setApiKey(key);
    save("apiKey", key);
  };

  return (
    <div className="app">
      <Header
        t={t}
        view={view}
        mode={mode}
        apiKey={apiKey}
        onApiKey={updateKey}
        onToggleLang={() => setLang(lang === "fr" ? "ar" : "fr")}
      />
      {view === "ask" ? (
        <AskView t={t} lang={lang} apiKey={apiKey} onMode={setMode} />
      ) : (
        <CorpusView t={t} lang={lang} apiKey={apiKey} onMode={setMode} />
      )}
    </div>
  );
}
