// Tous les textes de l'interface, en français et en arabe (internationalisation = "i18n").
// Utilisé par : tous les composants (via l'objet `t`) et demo.ts. N'appelle rien.

/** Les deux langues de l'interface. */
export type Lang = "fr" | "ar";

// Un texte par clé et par langue. Certains textes sont des fonctions, car ils contiennent
// une valeur. Ex. : t.latency(2140) -> "Répondu en 2.1 s".
// "as const" fige les textes. Comme `t` peut être l'une ou l'autre langue, TypeScript
// n'accepte t.xxx que si la clé xxx existe dans les deux : un oubli de traduction est détecté.
export const STRINGS = {
  fr: {
    brand: "Souverain",
    navAsk: "Demander",
    navCorpus: "Corpus",
    switchLang: "عربي",
    headline: "Je veux savoir",
    lede: "Posez une question à vos documents. Tout reste sur vos serveurs.",
    placeholder: "Votre question…",
    ask: "Demander",
    asking: "Recherche dans le corpus…",
    inCollections: "Chercher dans",
    allCollections: "Toutes les collections",
    explore: "Explorer le corpus",
    answer: "Réponse",
    sources: "Sources citées",
    page: "page",
    noPage: "sans pagination",
    relevance: "pertinence",
    refusedTitle: "Ce n'est pas dans le corpus",
    refusedHelp:
      "Aucun passage assez proche de votre question n'a été trouvé. Reformulez, ou ajoutez le document qui contient la réponse.",
    newQuestion: "Nouvelle question",
    latency: (ms: number) => `Répondu en ${(ms / 1000).toFixed(1)} s`,
    demoBadge: "Mode démo",
    demoNote: "L'API est injoignable : vous voyez des réponses d'exemple. Lancez docker compose pour le vrai système.",
    liveBadge: "Connecté à l'API",
    apiKey: "Clé d'accès",
    apiKeyHelp: "La clé détermine les collections que vous pouvez interroger.",
    save: "Enregistrer",
    errUnauthorized: "Clé d'accès absente ou invalide. Renseignez-la en haut à droite.",
    errForbidden: "Votre clé ne donne accès à aucune de ces collections.",
    errGeneric: "L'API a renvoyé une erreur. Vérifiez qu'elle tourne : docker compose ps",
    errModel: "Le modèle local ne répond pas. Vérifiez qu'Ollama est lancé (ollama serve).",
    corpusTitle: "Documents indexés",
    corpusLede: "Déposez un PDF, un DOCX ou un TXT : il est découpé et indexé automatiquement.",
    dropHere: "Déposez des fichiers ici ou cliquez pour choisir",
    dropFormats: "PDF, DOCX, TXT — 50 Mo maximum",
    uploadInto: "Ajouter à la collection",
    file: "Fichier",
    language: "Langue",
    chunks: "Segments",
    pages: "Pages",
    indexed: "Indexé le",
    remove: "Retirer",
    indexing: "Indexation…",
    emptyCollection: "Aucun document dans cette collection. Déposez-en un pour commencer.",
    unsupported: (name: string) => `${name} n'a pas été ajouté : seuls les PDF, DOCX et TXT sont acceptés.`,
    langNames: { fr: "Français", ar: "Arabe", en: "Anglais", unknown: "—" },
    dragHint: "Faites tourner le globe : chaque point est un passage du corpus.",
  },
  ar: {
    brand: "سيادي",
    navAsk: "اسأل",
    navCorpus: "المدونة",
    switchLang: "Français",
    headline: "أريد أن أعرف",
    lede: "اطرح سؤالك على وثائقك. كل شيء يبقى على خوادمك.",
    placeholder: "سؤالك…",
    ask: "اسأل",
    asking: "جارٍ البحث في المدونة…",
    inCollections: "البحث في",
    allCollections: "كل المجموعات",
    explore: "استكشاف المدونة",
    answer: "الجواب",
    sources: "المصادر المستشهد بها",
    page: "صفحة",
    noPage: "بدون ترقيم",
    relevance: "الصلة",
    refusedTitle: "هذا غير موجود في المدونة",
    refusedHelp: "لم يتم العثور على أي مقطع قريب بما يكفي من سؤالك. أعد صياغته، أو أضف الوثيقة التي تتضمن الجواب.",
    newQuestion: "سؤال جديد",
    latency: (ms: number) => `تمت الإجابة في ${(ms / 1000).toFixed(1)} ث`,
    demoBadge: "وضع العرض",
    demoNote: "الواجهة البرمجية غير متاحة: هذه أجوبة توضيحية. شغّل docker compose للنظام الحقيقي.",
    liveBadge: "متصل بالواجهة البرمجية",
    apiKey: "مفتاح الولوج",
    apiKeyHelp: "يحدد المفتاح المجموعات التي يمكنك الاستعلام فيها.",
    save: "حفظ",
    errUnauthorized: "مفتاح الولوج غير موجود أو غير صالح. أدخله في أعلى الصفحة.",
    errForbidden: "مفتاحك لا يتيح الولوج إلى أي من هذه المجموعات.",
    errGeneric: "أرجعت الواجهة البرمجية خطأً. تحقق من تشغيلها: docker compose ps",
    errModel: "النموذج المحلي لا يستجيب. تحقق من تشغيل Ollama.",
    corpusTitle: "الوثائق المفهرسة",
    corpusLede: "أودع ملف PDF أو DOCX أو TXT: يتم تقطيعه وفهرسته تلقائيًا.",
    dropHere: "اسحب الملفات إلى هنا أو انقر للاختيار",
    dropFormats: "PDF و DOCX و TXT — 50 ميغابايت كحد أقصى",
    uploadInto: "إضافة إلى المجموعة",
    file: "الملف",
    language: "اللغة",
    chunks: "المقاطع",
    pages: "الصفحات",
    indexed: "تاريخ الفهرسة",
    remove: "حذف",
    indexing: "جارٍ الفهرسة…",
    emptyCollection: "لا توجد وثائق في هذه المجموعة. أضف وثيقة للبدء.",
    unsupported: (name: string) => `لم تتم إضافة ${name}: لا تُقبل إلا ملفات PDF و DOCX و TXT.`,
    langNames: { fr: "الفرنسية", ar: "العربية", en: "الإنجليزية", unknown: "—" },
    dragHint: "أدر الكرة: كل نقطة هي مقطع من المدونة.",
  },
} as const;

/** Le type de `t` : l'ensemble des textes d'une langue. */
export type Strings = (typeof STRINGS)[Lang];

// N'importe quelle lettre arabe (bloc Unicode "Arabic").
const ARABIC = /[؀-ۿ]/;

/**
 * Langue d'une question, pour répondre dans la même langue.
 * Ex. : "كيف تنتقل الملاريا؟" -> "ar" ; "Comment se transmet le paludisme ?" -> "fr".
 */
export function questionLang(text: string): Lang {
  return ARABIC.test(text) ? "ar" : "fr";
}
