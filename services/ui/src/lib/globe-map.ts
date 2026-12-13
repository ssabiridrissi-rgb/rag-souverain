// Calculs géométriques du globe 3D (sans three.js, donc faciles à tester).
// Appelé par : components/Globe.tsx et lib.test.ts. N'appelle rien d'externe.
// Chaque collection possède un "continent" (une calotte sur la sphère). Un passage
// (fichier + page) tombe toujours sur le même point : une citation allume donc toujours
// le même endroit du globe.

/** Un point ou une direction en 3D : [x, y, z]. */
export type Vec3 = [number, number, number];

export const DOT_COUNT = 3600;
// Rayon angulaire d'un "continent" : 38 degrés, convertis en radians.
const CAP_ANGLE = (38 * Math.PI) / 180;

/**
 * Hachage FNV-1a sur 32 bits : même texte -> même nombre, à chaque visite.
 * Sert à placer un passage au même endroit sans rien stocker.
 */
export function hash(text: string): number {
  // 0x811c9dc5 et 0x01000193 sont les constantes officielles de FNV-1a.
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    // Math.imul multiplie comme en C sur 32 bits (une multiplication JS normale perdrait des bits).
    h = Math.imul(h, 0x01000193);
  }
  // ">>> 0" convertit le résultat en entier positif.
  return h >>> 0;
}

/**
 * Répartit n points de façon régulière sur une sphère de rayon 1 (spirale de Fibonacci).
 * Exemple : fibonacciSphere(3600) donne les 3600 points du globe.
 */
export function fibonacciSphere(n: number): Vec3[] {
  const points: Vec3[] = [];
  // L'angle d'or (environ 137,5°) : en tournant de cet angle à chaque point, ils ne s'alignent jamais.
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < n; i++) {
    // y descend régulièrement de 1 (pôle nord) à -1 (pôle sud) ; r = rayon du cercle à cette hauteur.
    const y = 1 - (i / (n - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    const theta = golden * i;
    points.push([Math.cos(theta) * r, y, Math.sin(theta) * r]);
  }
  return points;
}

/** Convertit une latitude et une longitude (en degrés) en point 3D sur la sphère. */
function fromLatLon(latDeg: number, lonDeg: number): Vec3 {
  const lat = (latDeg * Math.PI) / 180;
  const lon = (lonDeg * Math.PI) / 180;
  return [Math.cos(lat) * Math.sin(lon), Math.sin(lat), Math.cos(lat) * Math.cos(lon)];
}

// Position choisie à la main pour nos deux collections, pour que le globe soit joli.
const KNOWN_CENTERS: Record<string, Vec3> = {
  climat: fromLatLon(18, -28),
  sante: fromLatLon(-22, 52),
};

/**
 * Renvoie le centre du "continent" d'une collection.
 * "climat" et "sante" ont une place fixe ; une nouvelle collection (ex. "finance") reçoit
 * une place calculée à partir de son nom, donc toujours la même.
 */
export function capCenter(collection: string): Vec3 {
  const known = KNOWN_CENTERS[collection];
  if (known) return known;
  const h = hash(collection);
  // Latitude entre -60 et 60 (on évite les pôles), longitude entre -180 et 180.
  return fromLatLon((h % 120) - 60, ((h >>> 8) % 360) - 180);
}

// Petites opérations sur les vecteurs : produit scalaire, produit vectoriel, normalisation.
const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: Vec3, b: Vec3): Vec3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
const normalize = (a: Vec3): Vec3 => {
  // "|| 1" évite une division par zéro si le vecteur est nul.
  const l = Math.hypot(a[0], a[1], a[2]) || 1;
  return [a[0] / l, a[1] / l, a[2] / l];
};

/**
 * Dit si un point du globe fait partie du "continent" d'une collection.
 * Sur une sphère de rayon 1, le produit scalaire = cosinus de l'angle entre les deux points.
 */
export function inCap(point: Vec3, collection: string): boolean {
  return dot(point, capCenter(collection)) >= Math.cos(CAP_ANGLE);
}

/**
 * Renvoie un point fixe, à l'intérieur du continent de la collection, pour un passage donné.
 * Exemple : passagePoint("climat", "IPCC_AR6_WG1_SPM_French.pdf#9") donne toujours le même point.
 */
export function passagePoint(collection: string, key: string): Vec3 {
  const c = capCenter(collection);
  const h = hash(`${collection}|${key}`);
  // On découpe le hachage en deux nombres entre 0 et 1 (16 bits chacun).
  const u = (h & 0xffff) / 0xffff;
  const v = (h >>> 16) / 0xffff;
  // Distance au centre (on reste à 85 % du bord) et direction autour du centre.
  // La racine carrée répartit les points uniformément dans le disque au lieu de les tasser au centre.
  const angle = CAP_ANGLE * 0.85 * Math.sqrt(u);
  const azimuth = 2 * Math.PI * v;
  // On construit deux directions t1 et t2 perpendiculaires au centre c, pour "tourner autour" de lui.
  // helper doit ne pas être parallèle à c, d'où le choix entre deux axes.
  const helper: Vec3 = Math.abs(c[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0];
  const t1 = normalize(cross(c, helper));
  const t2 = cross(c, t1);
  const s = Math.sin(angle);
  return normalize([
    c[0] * Math.cos(angle) + (t1[0] * Math.cos(azimuth) + t2[0] * Math.sin(azimuth)) * s,
    c[1] * Math.cos(angle) + (t1[1] * Math.cos(azimuth) + t2[1] * Math.sin(azimuth)) * s,
    c[2] * Math.cos(angle) + (t1[2] * Math.cos(azimuth) + t2[2] * Math.sin(azimuth)) * s,
  ]);
}

/** Renvoie l'indice du point du globe le plus proche d'une cible (le plus grand produit scalaire). */
export function nearestDot(points: Vec3[], target: Vec3): number {
  let best = 0;
  // Un produit scalaire de vecteurs unitaires vaut au moins -1 : -2 est donc battu par n'importe quel point.
  let bestDot = -2;
  for (let i = 0; i < points.length; i++) {
    const d = dot(points[i], target);
    if (d > bestDot) {
      bestDot = d;
      best = i;
    }
  }
  return best;
}

/** Clé d'un passage. Ex. : ("IPCC_AR6_WG1_SPM_French.pdf", 9) -> "IPCC_AR6_WG1_SPM_French.pdf#9" ; page null -> "#-". */
export function passageKey(source: string, page: number | null): string {
  return `${source}#${page ?? "-"}`;
}
