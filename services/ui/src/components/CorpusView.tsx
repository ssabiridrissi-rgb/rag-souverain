// Page d'administration "Corpus" : liste des documents indexés, dépôt et suppression.
// Appelé par : App.tsx. Appelle : api.ts (listDocuments, uploadDocument, deleteDocument)
// et catalog.ts (une section par collection, avec sa couleur).

import { useEffect, useRef, useState } from "react";
import { ApiError, SUPPORTED, deleteDocument, listDocuments, uploadDocument } from "../lib/api";
import { COLLECTIONS, hueFor } from "../lib/catalog";
import type { Lang, Strings } from "../lib/i18n";
import type { DocumentInfo, Mode } from "../lib/types";

/** Ce que CorpusView reçoit de App. */
interface Props {
  t: Strings;
  lang: Lang;
  apiKey: string;
  onMode: (mode: Mode) => void;
}

/** Un fichier envoyé mais pas encore indexé (affiché "Indexation…" dans le tableau). */
interface Pending {
  name: string;
  collection: string;
}

/**
 * Page "Corpus". Exemple : on choisit "Santé", on dépose OMS_paludisme_fr.txt ->
 * une ligne "Indexation…" apparaît, puis le document s'affiche avec ses segments.
 */
export function CorpusView({ t, lang, apiKey, onMode }: Props) {
  const [docs, setDocs] = useState<DocumentInfo[]>([]);
  // Collection dans laquelle les fichiers déposés seront ajoutés (la 1re du catalogue par défaut).
  const [target, setTarget] = useState(COLLECTIONS[0].id);
  const [pending, setPending] = useState<Pending[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  // Vrai pendant qu'un fichier est glissé au-dessus de la zone de dépôt (pour la surligner).
  const [dragOver, setDragOver] = useState(false);
  // Référence vers le champ fichier caché : la zone de dépôt "clique" dessus pour ouvrir le sélecteur.
  const inputRef = useRef<HTMLInputElement>(null);

  /** Recharge la liste des documents depuis l'API (ou la liste de démo). */
  const refresh = async () => {
    try {
      const result = await listDocuments(apiKey);
      setDocs(result.data);
      onMode(result.mode);
    } catch (e) {
      setMessage(e instanceof ApiError && e.status === 401 ? t.errUnauthorized : t.errGeneric);
    }
  };

  // On recharge la liste à l'ouverture de la page et à chaque changement de clé
  // (une autre clé peut voir d'autres collections).
  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiKey]);

  /**
   * Envoie les fichiers choisis, un par un. Les formats non acceptés sont signalés et sautés.
   * En mode démo, on imite le worker : le document apparaît après 1,8 s avec des chiffres estimés.
   */
  const addFiles = async (files: FileList | null) => {
    if (!files) return;
    setMessage(null);
    for (const file of Array.from(files)) {
      if (!SUPPORTED.test(file.name)) {
        setMessage(t.unsupported(file.name));
        continue;
      }
      setPending((p) => [...p, { name: file.name, collection: target }]);
      try {
        const mode = await uploadDocument(file, target, apiKey);
        if (mode === "demo") {
          // On imite le worker : le document apparaît une fois "indexé".
          await new Promise((r) => setTimeout(r, 1800));
          const ext = file.name.split(".").pop()?.toLowerCase();
          // On remplace une éventuelle version précédente du même fichier (comme un ré-upload),
          // avec des valeurs estimées : environ 1 segment pour 900 octets, 1 page pour 40 Ko de PDF.
          setDocs((d) => [
            ...d.filter((x) => !(x.collection === target && x.source === file.name)),
            {
              source: file.name,
              collection: target,
              chunks: Math.max(1, Math.round(file.size / 900)),
              language: /[؀-ۿ]/.test(file.name) ? "ar" : "fr",
              pages: ext === "pdf" ? Math.max(1, Math.round(file.size / 40000)) : null,
              ingested_at: new Date().toISOString(),
            },
          ]);
        } else {
          // Vraie API : le worker indexe en arrière-plan, on relit simplement la liste.
          await refresh();
        }
      } catch {
        setMessage(t.errGeneric);
      } finally {
        setPending((p) => p.filter((x) => x.name !== file.name));
      }
    }
  };

  /** Supprime un document : en démo on le retire de la liste, sinon on relit la liste de l'API. */
  const remove = async (doc: DocumentInfo) => {
    try {
      const mode = await deleteDocument(doc.collection, doc.source, apiKey);
      if (mode === "demo") setDocs((d) => d.filter((x) => x !== doc));
      else await refresh();
    } catch {
      setMessage(t.errGeneric);
    }
  };

  // Format de date selon la langue : "28 nov. 2026" en français, format marocain en arabe.
  const dateFmt = new Intl.DateTimeFormat(lang === "ar" ? "ar-MA" : "fr-FR", { dateStyle: "medium" });

  // La zone de dépôt accepte le glisser-déposer et le clic (qui ouvre le champ fichier caché).
  // onDragOver doit appeler preventDefault, sinon le navigateur refuse le dépôt.
  // Après un choix, on vide le champ fichier pour pouvoir choisir à nouveau le même fichier.
  // Puis une section par collection : un tableau des documents, et les fichiers en cours d'indexation.
  return (
    <main className="corpus">
      <header className="corpus-head">
        <h1>{t.corpusTitle}</h1>
        <p className="lede">{t.corpusLede}</p>
      </header>

      <div className="upload">
        <label className="upload-target">
          {t.uploadInto}
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            {COLLECTIONS.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label[lang]}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className={`dropzone ${dragOver ? "dropzone-over" : ""}`}
          onClick={() => inputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            void addFiles(e.dataTransfer.files);
          }}
        >
          <span>{t.dropHere}</span>
          <span className="muted">{t.dropFormats}</span>
        </button>
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.docx,.txt"
          multiple
          hidden
          onChange={(e) => {
            void addFiles(e.target.files);
            e.target.value = "";
          }}
        />
        {message && (
          <p className="notice" role="alert">
            {message}
          </p>
        )}
      </div>

      {COLLECTIONS.map((c) => {
        const rows = docs.filter((d) => d.collection === c.id);
        const waiting = pending.filter((p) => p.collection === c.id);
        return (
          <section key={c.id} className="collection" style={{ "--hue": hueFor(c.id) } as React.CSSProperties}>
            <h2>
              <span className="chip-dot" aria-hidden="true" />
              {c.label[lang]}
            </h2>
            {rows.length === 0 && waiting.length === 0 ? (
              <p className="muted">{t.emptyCollection}</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">{t.file}</th>
                      <th scope="col">{t.language}</th>
                      <th scope="col" className="num">
                        {t.pages}
                      </th>
                      <th scope="col" className="num">
                        {t.chunks}
                      </th>
                      <th scope="col">{t.indexed}</th>
                      <th scope="col">
                        <span className="sr-only">{t.remove}</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((d) => (
                      <tr key={d.source}>
                        <td dir="auto">{d.source}</td>
                        <td>{t.langNames[d.language]}</td>
                        <td className="num">{d.pages ?? "—"}</td>
                        <td className="num">{d.chunks}</td>
                        <td>{dateFmt.format(new Date(d.ingested_at))}</td>
                        <td>
                          <button type="button" className="ghost small" onClick={() => void remove(d)}>
                            {t.remove}
                          </button>
                        </td>
                      </tr>
                    ))}
                    {waiting.map((p) => (
                      <tr key={`p-${p.name}`} className="pending">
                        <td dir="auto">{p.name}</td>
                        <td colSpan={5} className="muted">
                          {t.indexing}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      })}
    </main>
  );
}
