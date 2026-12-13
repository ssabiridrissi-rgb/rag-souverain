// Point d'entrée de l'interface web : c'est le premier fichier exécuté par le navigateur.
// Chargé par : index.html (via Vite). Appelle : le composant App, la police embarquée
// (aucun CDN, tout est servi par notre nginx) et la feuille de style globale.

import "@fontsource-variable/readex-pro";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles/app.css";

// On "monte" l'application React dans la <div id="root"> de index.html.
// Le "!" dit à TypeScript que cet élément existe forcément.
// StrictMode active des vérifications supplémentaires de React en développement.
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
