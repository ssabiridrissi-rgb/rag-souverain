// Outils sur le texte : normalisation (pour le mode démo) et découpage des citations [1].
// Utilisé par : demo.ts (normalizeForMatch) et Answer.tsx (splitCitations). N'appelle rien.
// normalizeForMatch suit la même idée que ragcore.normalize côté Python : minuscules,
// sans accents latins ni voyelles arabes, variantes de lettres arabes unifiées.
// Elle sert seulement à trouver les mots-clés du mode démo.

const ARABIC_DIACRITICS = /[ؐ-ًؚ-ٰٟۖ-ۭـ]/g;
const ARABIC_LETTERS: Record<string, string> = {
  "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي",
};

/**
 * Met un texte sous une forme simple pour comparer des mots.
 * Ex. : "Sécheresse" -> "secheresse" ; "الطَّالِبُ" -> "الطالب".
 */
export function normalizeForMatch(text: string): string {
  // NFD sépare chaque lettre de son accent ; la dernière regex supprime ensuite les accents
  // (plage Unicode des "diacritiques combinants").
  return text
    .toLowerCase()
    .replace(ARABIC_DIACRITICS, "")
    .replace(/[أإآٱىةؤئ]/g, (ch) => ARABIC_LETTERS[ch] ?? ch)
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "");
}

/** Un morceau de réponse : soit du texte, soit une citation [n]. */
export type AnswerPart = { kind: "text"; text: string } | { kind: "cite"; id: number };

/**
 * Découpe "… [1] … [2]" en morceaux de texte et en citations, pour afficher chaque
 * citation comme un bouton cliquable.
 * Ex. : "A [1] et B [2]." -> texte "A ", citation 1, texte " et B ", citation 2, texte ".".
 */
export function splitCitations(answer: string): AnswerPart[] {
  const parts: AnswerPart[] = [];
  const re = /\[(\d{1,2})\]/g;
  // `last` = position où s'arrête le dernier morceau déjà ajouté.
  let last = 0;
  for (const match of answer.matchAll(re)) {
    const index = match.index ?? 0;
    if (index > last) parts.push({ kind: "text", text: answer.slice(last, index) });
    parts.push({ kind: "cite", id: Number(match[1]) });
    last = index + match[0].length;
  }
  // Le texte après la dernière citation (souvent le point final).
  if (last < answer.length) parts.push({ kind: "text", text: answer.slice(last) });
  return parts;
}
