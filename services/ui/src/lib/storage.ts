// Petits réglages gardés dans le navigateur (langue, clé d'API), pour ne pas les redemander.
// Appelé par : App.tsx. Appelle : localStorage du navigateur.
// Le stockage peut être bloqué (navigation privée, cookies refusés) : on ne plante jamais.

/** Lit une valeur. Ex. : load("lang", "fr") -> "ar" si l'utilisateur avait choisi l'arabe, sinon "fr". */
export function load(key: string, fallback: string): string {
  try {
    return window.localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

/** Enregistre une valeur. Ex. : save("apiKey", "dev-admin-key"). Ne fait rien si le stockage est bloqué. */
export function save(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* stockage bloqué : la valeur reste seulement en mémoire */
  }
}
