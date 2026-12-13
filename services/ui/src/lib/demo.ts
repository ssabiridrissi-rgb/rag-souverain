// Réponses et documents d'exemple, utilisés quand l'API est injoignable (voir api.ts).
// Appelé par : api.ts. Appelle : i18n.ts (langue) et text.ts (normalisation des mots-clés).
// L'interface les signale clairement avec le badge "Mode démo". Les faits sont repris des
// rapports du GIEC (AR6) et des fiches de l'OMS ; les noms de fichiers et les numéros de
// page sont indicatifs : ce ne sont pas ceux du vrai corpus indexé.

import type { AskResponse, Citation, DocumentInfo } from "./types";
import { questionLang, type Lang } from "./i18n";
import { normalizeForMatch } from "./text";

/**
 * Un scénario de démo : si la question contient un de ses mots-clés, on renvoie sa réponse
 * et ses citations, dans la langue de la question.
 */
interface Scenario {
  keywords: string[];
  collection: string;
  answer: Record<Lang, string>;
  // Omit : les citations d'exemple n'ont pas encore d'id ni de collection, on les ajoute dans demoAnswer.
  citations: Record<Lang, Omit<Citation, "id" | "collection">[]>;
}

// Les mots-clés sont écrits déjà "normalisés" (sans accents, ta marbuta remplacée par ha),
// comme la question après normalizeForMatch. Ex. : "rechauff" trouve "réchauffement".
const SCENARIOS: Scenario[] = [
  {
    keywords: ["rechauff", "temperatur", "preindustriel", "1850", "احترار", "حراره", "الصناعيه"],
    collection: "climat",
    answer: {
      fr: "La température à la surface du globe a été supérieure d'environ 1,1 °C sur la période 2011-2020 par rapport à 1850-1900 [1]. Le GIEC attribue ce réchauffement sans équivoque à l'influence humaine [2].",
      ar: "كانت درجة حرارة سطح الأرض خلال الفترة 2011-2020 أعلى بنحو 1.1 درجة مئوية مقارنة بالفترة 1850-1900 [1]. وتعزو الهيئة هذا الاحترار بشكل لا لبس فيه إلى التأثير البشري [2].",
    },
    citations: {
      fr: [
        { source: "GIEC_AR6_GT1_RID_fr.pdf", page: 5, excerpt: "La température à la surface du globe a été plus élevée de 1,09 °C en 2011-2020 qu'en 1850-1900…", score: 0.86 },
        { source: "GIEC_AR6_GT1_RID_fr.pdf", page: 4, excerpt: "Il est sans équivoque que l'influence humaine a réchauffé l'atmosphère, l'océan et les terres…", score: 0.79 },
      ],
      ar: [
        { source: "IPCC_AR6_WG1_SPM_ar.pdf", page: 5, excerpt: "كانت درجة حرارة سطح الأرض أعلى بمقدار 1.09 درجة مئوية في الفترة 2011-2020 مقارنة بالفترة 1850-1900…", score: 0.84 },
        { source: "IPCC_AR6_WG1_SPM_ar.pdf", page: 4, excerpt: "من المؤكد أن التأثير البشري أدى إلى احترار الغلاف الجوي والمحيطات واليابسة…", score: 0.77 },
      ],
    },
  },
  {
    keywords: ["sechere", "secheresse", "eau", "afrique", "mediterran", "maroc", "جفاف", "المياه", "افريقيا", "المتوسط"],
    collection: "climat",
    answer: {
      fr: "Le GIEC observe une augmentation des sécheresses agricoles et écologiques dans la région méditerranéenne, Afrique du Nord comprise [1]. Ces sécheresses devraient s'intensifier avec chaque palier de réchauffement supplémentaire [2].",
      ar: "تلاحظ الهيئة تزايد حالات الجفاف الزراعي والإيكولوجي في منطقة البحر الأبيض المتوسط، بما فيها شمال إفريقيا [1]. ومن المتوقع أن تشتد مع كل درجة إضافية من الاحترار [2].",
    },
    citations: {
      fr: [
        { source: "GIEC_AR6_GT1_RID_fr.pdf", page: 9, excerpt: "Le changement climatique induit par l'homme a contribué à l'augmentation des sécheresses agricoles et écologiques dans certaines régions, dont la Méditerranée…", score: 0.81 },
        { source: "GIEC_AR6_GT2_RID_fr.pdf", page: 15, excerpt: "Chaque augmentation supplémentaire du réchauffement planétaire intensifiera les sécheresses…", score: 0.72 },
      ],
      ar: [
        { source: "IPCC_AR6_WG1_SPM_ar.pdf", page: 9, excerpt: "ساهم تغير المناخ الناجم عن النشاط البشري في زيادة حالات الجفاف الزراعي والإيكولوجي في بعض المناطق، ومنها البحر المتوسط…", score: 0.8 },
        { source: "IPCC_AR6_WG2_SPM_ar.pdf", page: 15, excerpt: "كل زيادة إضافية في الاحترار العالمي ستزيد من حدة الجفاف…", score: 0.7 },
      ],
    },
  },
  {
    keywords: ["niveau de la mer", "mer", "2100", "ocean", "مستوي سطح البحر", "البحر"],
    collection: "climat",
    answer: {
      fr: "D'ici 2100, le niveau moyen de la mer devrait monter de 0,28 à 0,55 m dans le scénario d'émissions le plus bas, et de 0,63 à 1,01 m dans le plus élevé, par rapport à 1995-2014 [1].",
      ar: "بحلول عام 2100، يُتوقع أن يرتفع متوسط مستوى سطح البحر بما بين 0.28 و0.55 متر في سيناريو الانبعاثات الأدنى، وبما بين 0.63 و1.01 متر في السيناريو الأعلى، مقارنة بالفترة 1995-2014 [1].",
    },
    citations: {
      fr: [{ source: "GIEC_AR6_GT1_RID_fr.pdf", page: 21, excerpt: "Il est probable que le niveau moyen de la mer s'élève de 0,28-0,55 m (SSP1-1.9) à 0,63-1,01 m (SSP5-8.5) d'ici 2100…", score: 0.88 }],
      ar: [{ source: "IPCC_AR6_WG1_SPM_ar.pdf", page: 21, excerpt: "من المرجح أن يرتفع متوسط مستوى سطح البحر بمقدار 0.28-0.55 م (SSP1-1.9) إلى 0.63-1.01 م (SSP5-8.5) بحلول عام 2100…", score: 0.86 }],
    },
  },
  {
    keywords: ["paludisme", "malaria", "moustique", "anophele", "الملاريا", "البعوض"],
    collection: "sante",
    answer: {
      fr: "Le paludisme se transmet à l'être humain par la piqûre de moustiques femelles du genre Anopheles infectés par un parasite [1]. Il ne se transmet pas d'une personne à l'autre par contact ordinaire [1].",
      ar: "تنتقل الملاريا إلى الإنسان عن طريق لدغات إناث بعوض الأنوفيلة المصابة بالطفيلي [1]. ولا تنتقل من شخص إلى آخر عن طريق المخالطة العادية [1].",
    },
    citations: {
      fr: [{ source: "OMS_fiche_paludisme_fr.pdf", page: 1, excerpt: "Le paludisme est transmis à l'homme par les piqûres de moustiques femelles infectés du genre Anopheles…", score: 0.91 }],
      ar: [{ source: "WHO_fact_sheet_malaria_ar.pdf", page: 1, excerpt: "تنتقل الملاريا إلى البشر عن طريق لدغات إناث بعوض الأنوفيلة المصابة…", score: 0.9 }],
    },
  },
  {
    keywords: ["diabete", "السكري"],
    collection: "sante",
    answer: {
      fr: "Les principaux facteurs de risque du diabète de type 2 sont le surpoids, la sédentarité et une prédisposition génétique [1]. Une alimentation saine et une activité physique régulière permettent de le prévenir ou de le retarder [1].",
      ar: "أهم عوامل خطر الإصابة بالسكري من النوع الثاني هي زيادة الوزن وقلة النشاط البدني والاستعداد الوراثي [1]. ويمكن الوقاية منه أو تأخيره باتباع نظام غذائي صحي وممارسة النشاط البدني بانتظام [1].",
    },
    citations: {
      fr: [{ source: "OMS_fiche_diabete_fr.pdf", page: 2, excerpt: "Le diabète de type 2 est en grande partie le résultat d'un excès de poids et de la sédentarité…", score: 0.83 }],
      ar: [{ source: "WHO_fact_sheet_diabetes_ar.pdf", page: 2, excerpt: "ينجم السكري من النوع الثاني إلى حد كبير عن فرط الوزن والخمول البدني…", score: 0.82 }],
    },
  },
  {
    keywords: ["chaleur", "canicule", "الحر", "الحراره"],
    collection: "sante",
    answer: {
      fr: "Les vagues de chaleur aggravent les maladies cardiovasculaires, respiratoires et rénales et peuvent provoquer des coups de chaleur [1]. L'OMS estime qu'environ 489 000 décès par an étaient liés à la chaleur entre 2000 et 2019 [1].",
      ar: "تؤدي موجات الحر إلى تفاقم أمراض القلب والجهاز التنفسي والكلى، وقد تسبب ضربات الشمس [1]. وتقدر المنظمة أن نحو 489 ألف وفاة سنويًا كانت مرتبطة بالحرارة بين عامي 2000 و2019 [1].",
    },
    citations: {
      fr: [{ source: "OMS_fiche_chaleur_sante_fr.pdf", page: 1, excerpt: "Entre 2000 et 2019, environ 489 000 décès par an ont été liés à la chaleur…", score: 0.8 }],
      ar: [{ source: "WHO_fact_sheet_heat_ar.pdf", page: 1, excerpt: "بين عامي 2000 و2019، ارتبطت نحو 489 ألف حالة وفاة سنويًا بالحرارة…", score: 0.79 }],
    },
  },
  {
    keywords: ["eau potable", "potable", "مياه الشرب", "مامونه"],
    collection: "sante",
    answer: {
      fr: "En 2022, 2,2 milliards de personnes n'avaient toujours pas accès à des services d'alimentation en eau potable gérés en toute sécurité [1].",
      ar: "في عام 2022، كان 2.2 مليار شخص لا يزالون يفتقرون إلى خدمات مياه الشرب المدارة بشكل مأمون [1].",
    },
    citations: {
      fr: [{ source: "OMS_fiche_eau_potable_fr.pdf", page: 1, excerpt: "En 2022, 2,2 milliards de personnes n'avaient toujours pas accès à des services d'eau potable gérés en toute sécurité…", score: 0.89 }],
      ar: [{ source: "WHO_fact_sheet_drinking_water_ar.pdf", page: 1, excerpt: "في عام 2022، كان 2.2 مليار شخص لا يزالون يفتقرون إلى مياه الشرب المدارة بشكل مأمون…", score: 0.88 }],
    },
  },
  {
    keywords: ["vaccin", "التطعيم", "اللقاح"],
    collection: "sante",
    answer: {
      fr: "La vaccination évite chaque année entre 3,5 et 5 millions de décès dus à des maladies comme la diphtérie, le tétanos, la coqueluche, la grippe et la rougeole [1].",
      ar: "يُجنب التطعيم كل عام ما بين 3.5 و5 ملايين وفاة ناجمة عن أمراض مثل الخناق والكزاز والسعال الديكي والإنفلونزا والحصبة [1].",
    },
    citations: {
      fr: [{ source: "OMS_fiche_vaccination_fr.pdf", page: 1, excerpt: "La vaccination permet actuellement d'éviter 3,5 à 5 millions de décès par an…", score: 0.87 }],
      ar: [{ source: "WHO_fact_sheet_immunization_ar.pdf", page: 1, excerpt: "يحول التطعيم حاليًا دون وقوع ما بين 3.5 و5 ملايين وفاة سنويًا…", score: 0.85 }],
    },
  },
  {
    keywords: ["ssp", "scenario", "سيناريوهات", "سيناريو"],
    collection: "climat",
    answer: {
      fr: "Les scénarios SSP décrivent cinq trajectoires d'émissions futures, des plus faibles (SSP1-1.9) aux plus élevées (SSP5-8.5), combinant hypothèses socio-économiques et niveaux de forçage radiatif [1].",
      ar: "تصف سيناريوهات SSP خمسة مسارات للانبعاثات المستقبلية، من الأدنى (SSP1-1.9) إلى الأعلى (SSP5-8.5)، وتجمع بين افتراضات اجتماعية واقتصادية ومستويات من التأثير الإشعاعي [1].",
    },
    citations: {
      fr: [{ source: "GIEC_AR6_GT1_RID_fr.pdf", page: 13, excerpt: "Cinq nouveaux scénarios d'émissions illustratifs sont examinés de manière cohérente dans ce rapport…", score: 0.78 }],
      ar: [{ source: "IPCC_AR6_WG1_SPM_ar.pdf", page: 13, excerpt: "يتناول هذا التقرير بشكل متسق خمسة سيناريوهات توضيحية جديدة للانبعاثات…", score: 0.76 }],
    },
  },
  {
    keywords: ["attenuation", "1,5", "1.5", "limiter", "التخفيف", "حصر"],
    collection: "climat",
    answer: {
      fr: "Limiter le réchauffement à 1,5 °C suppose des réductions rapides, profondes et immédiates des émissions dans tous les secteurs, notamment un recul massif des combustibles fossiles et le déploiement des énergies bas carbone [1].",
      ar: "يتطلب حصر الاحترار في 1.5 درجة مئوية تخفيضات سريعة وعميقة وفورية في الانبعاثات في جميع القطاعات، ولا سيما تقليصًا كبيرًا للوقود الأحفوري ونشر الطاقات المنخفضة الكربون [1].",
    },
    citations: {
      fr: [{ source: "GIEC_AR6_GT3_RID_fr.pdf", page: 22, excerpt: "Les trajectoires qui limitent le réchauffement à 1,5 °C impliquent des réductions rapides et profondes des émissions de GES dans tous les secteurs…", score: 0.82 }],
      ar: [{ source: "IPCC_AR6_WG3_SPM_ar.pdf", page: 22, excerpt: "تنطوي المسارات التي تحصر الاحترار في 1.5 درجة مئوية على تخفيضات سريعة وعميقة في انبعاثات غازات الدفيئة في جميع القطاعات…", score: 0.8 }],
    },
  },
];

const REFUSAL: Record<Lang, string> = {
  fr: "Je ne trouve pas cette information dans les documents disponibles.",
  ar: "لا أجد هذه المعلومة في الوثائق المتاحة.",
};

/**
 * Imite /ask sans serveur : choisit le scénario qui a le plus de mots-clés dans la question.
 * Exemples :
 * - demoAnswer("Comment se transmet le paludisme ?", []) -> réponse citée, collection "sante" ;
 * - la même question avec ["climat"] -> refus (le scénario paludisme n'est pas dans "climat") ;
 * - "Qui a gagné la Coupe du monde 2022 ?" -> refus.
 */
export function demoAnswer(question: string, collections: string[]): AskResponse {
  const lang = questionLang(question);
  const q = normalizeForMatch(question);
  const allowed = (s: Scenario) => collections.length === 0 || collections.includes(s.collection);
  // On compte les mots-clés trouvés dans chaque scénario, et on garde celui qui en a le plus.
  const best = SCENARIOS.filter(allowed)
    .map((s) => ({ s, hits: s.keywords.filter((k) => q.includes(normalizeForMatch(k))).length }))
    .filter((x) => x.hits > 0)
    .sort((a, b) => b.hits - a.hits)[0];

  if (!best) {
    return { answered: false, answer: REFUSAL[lang], citations: [], latency_ms: 340 };
  }
  // On numérote les citations [1], [2]... et on leur ajoute la collection du scénario.
  // La latence affichée est inventée, mais du même ordre que la vraie.
  const citations = best.s.citations[lang].map((c, i) => ({ ...c, id: i + 1, collection: best.s.collection }));
  return { answered: true, answer: best.s.answer[lang], citations, latency_ms: 2100 + citations.length * 350 };
}

// Liste de documents affichée sur la page Corpus en mode démo.
export const DEMO_DOCUMENTS: DocumentInfo[] = [
  { source: "GIEC_AR6_GT1_RID_fr.pdf", collection: "climat", chunks: 74, language: "fr", pages: 36, ingested_at: "2026-11-28T10:12:00Z" },
  { source: "IPCC_AR6_WG1_SPM_ar.pdf", collection: "climat", chunks: 69, language: "ar", pages: 40, ingested_at: "2026-11-28T10:14:00Z" },
  { source: "GIEC_AR6_GT2_RID_fr.pdf", collection: "climat", chunks: 81, language: "fr", pages: 40, ingested_at: "2026-11-28T10:19:00Z" },
  { source: "IPCC_AR6_WG2_SPM_ar.pdf", collection: "climat", chunks: 77, language: "ar", pages: 44, ingested_at: "2026-11-28T10:22:00Z" },
  { source: "GIEC_AR6_GT3_RID_fr.pdf", collection: "climat", chunks: 92, language: "fr", pages: 52, ingested_at: "2026-11-28T10:30:00Z" },
  { source: "OMS_fiche_paludisme_fr.pdf", collection: "sante", chunks: 9, language: "fr", pages: 4, ingested_at: "2026-11-29T09:02:00Z" },
  { source: "WHO_fact_sheet_malaria_ar.pdf", collection: "sante", chunks: 8, language: "ar", pages: 4, ingested_at: "2026-11-29T09:03:00Z" },
  { source: "OMS_fiche_diabete_fr.pdf", collection: "sante", chunks: 7, language: "fr", pages: 3, ingested_at: "2026-11-29T09:05:00Z" },
  { source: "OMS_fiche_vaccination_fr.pdf", collection: "sante", chunks: 6, language: "fr", pages: 3, ingested_at: "2026-11-29T09:07:00Z" },
];
