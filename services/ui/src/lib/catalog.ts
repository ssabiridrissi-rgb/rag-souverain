// Catalogue des collections affichées dans l'interface, avec leurs sujets et leurs couleurs.
// Utilisé par : AskView (sujets cliquables, filtres), CorpusView (une section par collection)
// et Globe (couleur des continents). N'appelle rien.

import type { CollectionInfo } from "./types";

// Collections affichées sur la page d'accueil. Les sujets sont des portes d'entrée dans le
// corpus : cliquer sur un sujet pose sa question. À modifier quand le corpus change.
export const COLLECTIONS: CollectionInfo[] = [
  {
    id: "climat",
    label: { fr: "Climat — rapports du GIEC", ar: "المناخ — تقارير الهيئة الحكومية الدولية" },
    topics: [
      {
        fr: "Réchauffement observé",
        ar: "الاحترار الملحوظ",
        question: {
          fr: "De combien la planète s'est-elle réchauffée depuis l'ère préindustrielle ?",
          ar: "بكم ارتفعت حرارة الأرض منذ ما قبل الثورة الصناعية؟",
        },
      },
      {
        fr: "Eau et sécheresses",
        ar: "المياه والجفاف",
        question: {
          fr: "Comment le changement climatique affecte-t-il les sécheresses en Afrique du Nord ?",
          ar: "كيف يؤثر تغير المناخ على الجفاف في شمال إفريقيا؟",
        },
      },
      {
        fr: "Niveau de la mer",
        ar: "مستوى سطح البحر",
        question: {
          fr: "Quelle hausse du niveau de la mer est attendue d'ici 2100 ?",
          ar: "ما الارتفاع المتوقع لمستوى سطح البحر بحلول عام 2100؟",
        },
      },
      {
        fr: "Scénarios d'émissions",
        ar: "سيناريوهات الانبعاثات",
        question: { fr: "Que décrivent les scénarios SSP ?", ar: "ماذا تصف سيناريوهات SSP؟" },
      },
      {
        fr: "Atténuation",
        ar: "التخفيف",
        question: {
          fr: "Quelles mesures permettent de limiter le réchauffement à 1,5 °C ?",
          ar: "ما التدابير التي تسمح بحصر الاحترار في 1.5 درجة مئوية؟",
        },
      },
    ],
  },
  {
    id: "sante",
    label: { fr: "Santé — fiches de l'OMS", ar: "الصحة — صحائف وقائع منظمة الصحة العالمية" },
    topics: [
      {
        fr: "Paludisme",
        ar: "الملاريا",
        question: { fr: "Comment se transmet le paludisme ?", ar: "كيف تنتقل الملاريا؟" },
      },
      {
        fr: "Diabète",
        ar: "السكري",
        question: {
          fr: "Quels sont les principaux facteurs de risque du diabète de type 2 ?",
          ar: "ما هي أهم عوامل خطر الإصابة بالسكري من النوع الثاني؟",
        },
      },
      {
        fr: "Chaleur et santé",
        ar: "الحرارة والصحة",
        question: {
          fr: "Quels sont les effets des vagues de chaleur sur la santé ?",
          ar: "ما آثار موجات الحر على الصحة؟",
        },
      },
      {
        fr: "Eau potable",
        ar: "مياه الشرب",
        question: {
          fr: "Combien de personnes n'ont pas accès à une eau potable gérée en toute sécurité ?",
          ar: "كم عدد الأشخاص الذين لا تتوفر لهم مياه شرب مأمونة؟",
        },
      },
      {
        fr: "Vaccination",
        ar: "التطعيم",
        question: {
          fr: "Combien de décès la vaccination évite-t-elle chaque année ?",
          ar: "كم عدد الوفيات التي يتم تجنبها كل عام بفضل التطعيم؟",
        },
      },
    ],
  },
];

// Une couleur par collection : bleu-vert pour le climat, rose pour la santé.
export const COLLECTION_HUES: Record<string, string> = {
  climat: "#5ec8d8",
  sante: "#e58fb0",
};

/** Couleur d'une collection. Ex. : hueFor("climat") -> "#5ec8d8" ; collection inconnue -> gris. */
export function hueFor(collection: string): string {
  return COLLECTION_HUES[collection] ?? "#8a96a8";
}
