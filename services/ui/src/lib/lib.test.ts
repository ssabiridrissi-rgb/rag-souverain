// Tests unitaires de la partie "logique" de l'interface (sans navigateur ni API).
// Lancé par : npm test (vitest). Teste : text.ts, demo.ts, i18n.ts et globe-map.ts.
// describe = un groupe de tests ; it = un test ; expect(...).toBe(...) = la vérification.

import { describe, expect, it } from "vitest";
import { demoAnswer } from "./demo";
import { DOT_COUNT, capCenter, fibonacciSphere, inCap, nearestDot, passagePoint } from "./globe-map";
import { questionLang } from "./i18n";
import { normalizeForMatch, splitCitations } from "./text";

describe("splitCitations", () => {
  it("separates text and markers", () => {
    expect(splitCitations("A [1] et B [2].")).toEqual([
      { kind: "text", text: "A " },
      { kind: "cite", id: 1 },
      { kind: "text", text: " et B " },
      { kind: "cite", id: 2 },
      { kind: "text", text: "." },
    ]);
  });
  it("keeps plain text untouched", () => {
    expect(splitCitations("Pas de source")).toEqual([{ kind: "text", text: "Pas de source" }]);
  });
});

describe("normalizeForMatch", () => {
  it("strips French accents and Arabic diacritics", () => {
    expect(normalizeForMatch("Sécheresse")).toBe("secheresse");
    expect(normalizeForMatch("الطَّالِبُ")).toBe("الطالب");
    expect(normalizeForMatch("أستاذ")).toBe(normalizeForMatch("استاذ"));
  });
});

describe("demoAnswer", () => {
  it("answers in French with citations", () => {
    const r = demoAnswer("Comment se transmet le paludisme ?", []);
    expect(r.answered).toBe(true);
    expect(r.citations[0].collection).toBe("sante");
    expect(r.answer).toContain("[1]");
  });
  it("answers in Arabic when asked in Arabic", () => {
    const r = demoAnswer("كيف تنتقل الملاريا؟", []);
    expect(questionLang(r.answer)).toBe("ar");
    expect(r.citations[0].source).toMatch(/_ar\.pdf$/);
  });
  // "niveau de la mer ... 2100" touche plusieurs mots-clés du scénario "mer" : c'est lui qui gagne.
  it("prefers the most specific scenario", () => {
    const r = demoAnswer("Quelle hausse du niveau de la mer est attendue d'ici 2100 ?", []);
    expect(r.answer).toContain("0,28");
  });
  it("refuses questions outside the corpus", () => {
    const r = demoAnswer("Qui a gagné la Coupe du monde 2022 ?", []);
    expect(r.answered).toBe(false);
    expect(r.citations).toHaveLength(0);
  });
  // Question sur le paludisme, mais recherche limitée à "climat" -> refus.
  it("respects the selected collections", () => {
    expect(demoAnswer("Comment se transmet le paludisme ?", ["climat"]).answered).toBe(false);
  });
});

describe("globe map", () => {
  const points = fibonacciSphere(DOT_COUNT);
  // Chaque point doit être à distance 1 du centre (on vérifie les 50 premiers, à 6 décimales).
  it("puts points on the unit sphere", () => {
    for (const p of points.slice(0, 50)) expect(Math.hypot(...p)).toBeCloseTo(1, 6);
  });
  // Même passage -> même point, et ce point est bien dans le continent de sa collection.
  it("maps a passage to a stable dot inside its collection", () => {
    const a = nearestDot(points, passagePoint("climat", "GIEC.pdf#5"));
    const b = nearestDot(points, passagePoint("climat", "GIEC.pdf#5"));
    expect(a).toBe(b);
    expect(inCap(points[a], "climat")).toBe(true);
  });
  it("gives unknown collections a stable centre", () => {
    expect(capCenter("finance")).toEqual(capCenter("finance"));
  });
});
