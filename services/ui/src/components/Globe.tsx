// Le globe 3D de la page d'accueil (three.js / WebGL) : 3600 points, un "continent" coloré
// par collection, et les passages cités qui s'allument, reliés par des arcs.
// Appelé par : AskView.tsx. Appelle : three.js pour le rendu, globe-map.ts pour les calculs
// de position, catalog.ts pour les couleurs. Purement décoratif : caché aux lecteurs d'écran.

import { useEffect, useRef } from "react";
import * as THREE from "three";
import { hueFor } from "../lib/catalog";
import {
  DOT_COUNT,
  fibonacciSphere,
  inCap,
  nearestDot,
  passageKey,
  passagePoint,
  type Vec3,
} from "../lib/globe-map";
import type { Citation } from "../lib/types";

/** Les 4 états du globe : au repos, recherche en cours, réponse, refus. */
export type GlobeState = "idle" | "thinking" | "answered" | "refused";

/** Ce que Globe reçoit de AskView. */
interface Props {
  collections: string[];
  citations: Citation[];
  focusedId: number | null;
  state: GlobeState;
}

// Gris pour les points hors de toute collection, doré pour les passages cités.
const NEUTRAL = new THREE.Color("#5a6a80");
const GLOW = new THREE.Color("#ffd27a");

// Les deux "shaders" sont de petits programmes exécutés par la carte graphique (langage GLSL).
// On ne met pas de commentaire DANS ces chaînes : ce serait changer le programme envoyé au GPU.
//
// VERTEX : calcule, pour chaque point, sa position à l'écran, sa taille et sa couleur.
// - vFacing : est-ce que le point regarde vers la caméra (face avant) ou non (face arrière) ;
// - wave : en état "thinking" (uThinking = 1), une vague lumineuse parcourt le globe ;
// - un point cité (aGlow > 0) est plus gros et "respire" grâce au sin(uTime) ;
// - "3.2 / -mv.z" : un point plus loin de la caméra est dessiné plus petit (perspective).
const VERTEX = /* glsl */ `
  attribute vec3 aColor;
  attribute float aGlow;
  attribute float aSeed;
  uniform float uTime;
  uniform float uPixelRatio;
  uniform float uThinking;
  varying vec3 vColor;
  varying float vGlow;
  varying float vFacing;
  void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vec3 n = normalize(normalMatrix * position);
    vFacing = dot(n, normalize(-mv.xyz));
    float wave = uThinking * max(0.0, sin(position.y * 6.0 - uTime * 5.0 + aSeed * 2.0));
    vGlow = aGlow;
    vColor = aColor + wave * 0.35;
    float size = 3.4 + aGlow * (9.0 + 2.0 * sin(uTime * 3.0 + aSeed * 6.28)) + wave * 2.2;
    gl_PointSize = size * uPixelRatio * (3.2 / -mv.z);
    gl_Position = projectionMatrix * mv;
  }
`;

// FRAGMENT : calcule la couleur de chaque pixel d'un point.
// - "discard" hors du cercle : chaque point carré devient un disque ;
// - core = le disque net, halo = un flou en plus pour les points cités ;
// - les points de la face arrière sont très transparents (0,12), pour voir le globe en volume ;
// - uDim < 1 (état "refused") assombrit tout sauf les points cités.
const FRAGMENT = /* glsl */ `
  uniform float uDim;
  varying vec3 vColor;
  varying float vGlow;
  varying float vFacing;
  void main() {
    vec2 c = gl_PointCoord - 0.5;
    float d = length(c);
    if (d > 0.5) discard;
    float core = smoothstep(0.5, 0.15, d);
    float halo = vGlow > 0.0 ? smoothstep(0.5, 0.0, d) * 0.6 : 0.0;
    float facing = smoothstep(-0.25, 0.35, vFacing);
    float alpha = (core + halo) * mix(0.12, 1.0, facing) * mix(uDim, 1.0, vGlow);
    gl_FragColor = vec4(vColor, alpha);
  }
`;

/** Vrai si l'utilisateur a demandé moins d'animations dans son système (réglage d'accessibilité). */
function prefersReducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

/**
 * Arc (le plus court chemin sur la sphère) entre deux points de la surface, soulevé
 * au-dessus du globe. Renvoie 65 points (64 segments) qui forment la courbe.
 */
function arcPoints(a: Vec3, b: Vec3, segments = 64): THREE.Vector3[] {
  const va = new THREE.Vector3(...a);
  const vb = new THREE.Vector3(...b);
  const angle = va.angleTo(vb);
  const out: THREE.Vector3[] = [];
  for (let i = 0; i <= segments; i++) {
    const t = i / segments;
    const p = new THREE.Vector3().copy(va).lerp(vb, t).normalize();
    // "slerp" : interpolation sur la sphère (vitesse régulière le long de l'arc).
    // Si les deux points sont presque confondus (angle ≈ 0), on garde l'interpolation simple
    // pour éviter de diviser par sin(0) = 0.
    if (angle > 1e-3) {
      const s = Math.sin(angle);
      p.copy(va).multiplyScalar(Math.sin((1 - t) * angle) / s).add(vb.clone().multiplyScalar(Math.sin(t * angle) / s));
    }
    // On soulève l'arc : 0 aux extrémités, maximum au milieu, et plus haut pour un long arc.
    out.push(p.multiplyScalar(1 + Math.sin(Math.PI * t) * (0.08 + angle * 0.12)));
  }
  return out;
}

/**
 * Composant React du globe. La scène three.js est créée une seule fois ; ensuite, quand
 * les citations, la citation mise en avant ou l'état changent, on appelle de petites
 * fonctions (setHighlights, setFocus, setState) au lieu de tout reconstruire.
 * Exemple : une réponse cite OMS_paludisme_fr.txt -> le globe tourne vers le continent
 * "sante" et le point de ce passage s'allume en doré.
 */
export function Globe({ collections, citations, focusedId, state }: Props) {
  // mountRef : la <div> dans laquelle on place le canvas WebGL.
  // apiRef : les fonctions de pilotage de la scène, créées dans le premier useEffect.
  const mountRef = useRef<HTMLDivElement>(null);
  const apiRef = useRef<{
    setHighlights: (c: Citation[]) => void;
    setFocus: (focused: number | null) => void;
    setState: (s: GlobeState) => void;
  } | null>(null);

  // On construit la scène une seule fois.
  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;
    const reduced = prefersReducedMotion();

    // alpha: true = fond transparent, la couleur de fond vient du CSS de la page.
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    // On limite la résolution à 2x : au-delà, les écrans très denses coûtent cher pour rien.
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    mount.appendChild(renderer.domElement);

    // Caméra en perspective : angle de vue 38°, placée à 3,4 unités du centre (le globe a un rayon de 1).
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 50);
    camera.position.set(0, 0, 3.4);

    // Un groupe qui contient tout le globe : le faire tourner fait tourner tout ce qu'il contient.
    const globe = new THREE.Group();
    globe.rotation.set(0.12, -0.25, 0);
    scene.add(globe);

    // Les points. Les tableaux Float32Array sont envoyés tels quels à la carte graphique :
    // 3 nombres par point pour la position et la couleur, 1 pour l'éclat (glow) et 1 "graine"
    // aléatoire pour que les points ne clignotent pas tous en même temps.
    const points = fibonacciSphere(DOT_COUNT);
    const positions = new Float32Array(points.flat());
    const colors = new Float32Array(DOT_COUNT * 3);
    const glow = new Float32Array(DOT_COUNT);
    const seeds = new Float32Array(DOT_COUNT).map(() => Math.random());
    // Couleur de départ de chaque point : celle de la collection dont il fait partie, sinon gris.
    const baseColors: THREE.Color[] = points.map((p) => {
      const owner = collections.find((c) => inCap(p, c));
      return owner ? new THREE.Color(hueFor(owner)) : NEUTRAL.clone();
    });
    baseColors.forEach((c, i) => c.toArray(colors, i * 3));

    // On déclare chaque tableau comme un "attribut" lu par le shader VERTEX (aColor, aGlow, aSeed).
    // Les "uniforms" sont des valeurs communes à tous les points (temps, état...).
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute("aColor", new THREE.BufferAttribute(colors, 3));
    geometry.setAttribute("aGlow", new THREE.BufferAttribute(glow, 1));
    geometry.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));
    const uniforms = {
      uTime: { value: 0 },
      uPixelRatio: { value: renderer.getPixelRatio() },
      uThinking: { value: 0 },
      uDim: { value: 1 },
    };
    const material = new THREE.ShaderMaterial({
      vertexShader: VERTEX,
      fragmentShader: FRAGMENT,
      uniforms,
      transparent: true,
      // depthWrite: false évite que des points transparents en cachent d'autres derrière eux.
      depthWrite: false,
    });
    globe.add(new THREE.Points(geometry, material));

    // Une sphère intérieure sombre et un peu transparente : on perçoit le globe comme un volume.
    const shell = new THREE.Mesh(
      new THREE.SphereGeometry(0.985, 48, 48),
      new THREE.MeshBasicMaterial({ color: "#0d1219", transparent: true, opacity: 0.55 }),
    );
    globe.add(shell);

    // Groupe des arcs dorés (un par passage cité).
    const arcs = new THREE.Group();
    globe.add(arcs);

    // --- Interaction : on fait tourner le globe en le glissant, avec de l'inertie ---
    // velX / velY = vitesse de rotation. Au repos, le globe tourne lentement (0.0012 par image),
    // sauf si l'utilisateur a demandé moins d'animations.
    let dragging = false;
    let lastX = 0;
    let lastY = 0;
    let velX = 0;
    let velY = reduced ? 0 : 0.0012;
    // Orientation vers laquelle le globe doit tourner tout seul (après une réponse), ou null.
    // Un quaternion est une façon de représenter une rotation en 3D.
    let targetQuat: THREE.Quaternion | null = null;
    const onDown = (e: PointerEvent) => {
      dragging = true;
      // Si l'utilisateur attrape le globe, on annule la rotation automatique en cours.
      targetQuat = null;
      lastX = e.clientX;
      lastY = e.clientY;
      // On continue à recevoir les mouvements même si le pointeur sort du canvas.
      renderer.domElement.setPointerCapture(e.pointerId);
    };
    const onMove = (e: PointerEvent) => {
      if (!dragging) return;
      // Glisser horizontalement fait tourner autour de l'axe vertical (Y), et inversement.
      velY = (e.clientX - lastX) * 0.005;
      velX = (e.clientY - lastY) * 0.005;
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const onUp = () => {
      dragging = false;
    };
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointermove", onMove);
    renderer.domElement.addEventListener("pointerup", onUp);
    renderer.domElement.addEventListener("pointercancel", onUp);

    // --- Mise en valeur des citations ---
    // arcProgress va de 0 à 1 pendant l'animation de dessin des arcs.
    // targets = pour chaque citation, l'indice du point allumé et le numéro de la citation.
    let arcProgress = 0;
    let targets: { idx: number; id: number }[] = [];
    /**
     * Met une citation en avant : son point brille à fond et son arc est opaque,
     * les autres sont atténués. focused = null : tout le monde brille.
     */
    const setFocus = (focused: number | null) => {
      targets.forEach((t, i) => {
        const on = focused === null || focused === t.id;
        glow[t.idx] = on ? 1 : 0.3;
        const line = arcs.children[i] as THREE.Line | undefined;
        if (line) (line.material as THREE.LineBasicMaterial).opacity = on ? 0.9 : 0.18;
      });
      // needsUpdate : on prévient three.js qu'il doit renvoyer ce tableau à la carte graphique.
      geometry.attributes.aGlow.needsUpdate = true;
    };
    /**
     * Allume les passages cités, dessine les arcs et fait tourner le globe vers eux.
     * Avec une liste vide (nouvelle question), on remet le globe dans son état de départ.
     */
    const setHighlights = (cites: Citation[]) => {
      glow.fill(0);
      baseColors.forEach((c, i) => c.toArray(colors, i * 3));
      arcs.clear();
      targets = [];
      if (cites.length === 0) {
        geometry.attributes.aGlow.needsUpdate = true;
        geometry.attributes.aColor.needsUpdate = true;
        return;
      }
      // Chaque citation (fichier + page) donne toujours le même point du globe (voir globe-map.ts).
      targets = cites.map((c) => {
        const idx = nearestDot(points, passagePoint(c.collection, passageKey(c.source, c.page)));
        glow[idx] = 1;
        GLOW.toArray(colors, idx * 3);
        return { idx, id: c.id };
      });
      // Les arcs partent d'un point "question", placé au milieu des passages cités, un peu plus haut.
      const centroid = new THREE.Vector3();
      targets.forEach((t) => centroid.add(new THREE.Vector3(...points[t.idx])));
      centroid.normalize();
      const origin: Vec3 = [centroid.x, centroid.y + 0.25, centroid.z];
      const originN = new THREE.Vector3(...origin).normalize();
      targets.forEach((t) => {
        const curve = arcPoints([originN.x, originN.y, originN.z], points[t.idx]);
        const line = new THREE.Line(
          new THREE.BufferGeometry().setFromPoints(curve),
          new THREE.LineBasicMaterial({ color: GLOW, transparent: true, opacity: 0.9 }),
        );
        // On ne dessine d'abord aucun point de l'arc : la boucle d'animation le "trace" ensuite.
        // Avec moins d'animations demandées, l'arc est dessiné en entier tout de suite.
        line.geometry.setDrawRange(0, reduced ? curve.length : 0);
        arcs.add(line);
      });
      arcProgress = reduced ? 1 : 0;
      // On fait tourner le globe pour que les passages cités se retrouvent face à l'utilisateur
      // (direction visée : un peu à droite et un peu en haut du centre).
      const worldTarget = centroid.clone();
      const from = worldTarget.clone().applyQuaternion(globe.quaternion).normalize();
      const turn = new THREE.Quaternion().setFromUnitVectors(from, new THREE.Vector3(0.25, 0.1, 1).normalize());
      targetQuat = turn.multiply(globe.quaternion.clone());
      if (reduced) {
        globe.quaternion.copy(targetQuat);
        targetQuat = null;
      }
      // On arrête la rotation libre pendant que le globe se tourne vers les sources.
      velX = 0;
      velY = 0;
      geometry.attributes.aGlow.needsUpdate = true;
      geometry.attributes.aColor.needsUpdate = true;
    };

    /** Change l'ambiance selon l'état : vague en "thinking", globe assombri en "refused". */
    const setState = (s: GlobeState) => {
      uniforms.uThinking.value = s === "thinking" && !reduced ? 1 : 0;
      uniforms.uDim.value = s === "refused" ? 0.35 : 1;
      if (s === "idle" && !reduced) velY = 0.0012;
    };
    // On rend ces fonctions accessibles aux autres useEffect du composant.
    apiRef.current = { setHighlights, setFocus, setState };

    // --- Redimensionnement ---
    // ResizeObserver prévient dès que la taille de la <div> change (fenêtre, téléphone tourné...).
    const resize = () => {
      const { clientWidth: w, clientHeight: h } = mount;
      renderer.setSize(w, h, false);
      // Math.max(h, 1) évite une division par zéro si la <div> n'a pas encore de hauteur.
      camera.aspect = w / Math.max(h, 1);
      // Sur un écran étroit (portrait), on recule la caméra pour que le globe tienne en largeur.
      camera.position.z = camera.aspect < 0.9 ? 3.4 / camera.aspect ** 0.5 : 3.4;
      camera.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(mount);
    resize();

    // --- Boucle d'animation ---
    // requestAnimationFrame appelle tick à chaque image (environ 60 fois par seconde).
    const clock = new THREE.Clock();
    let frame = 0;
    const tick = () => {
      frame = requestAnimationFrame(tick);
      // dt = temps écoulé depuis l'image précédente. On le plafonne à 0,05 s pour éviter un
      // grand saut quand l'onglet revient au premier plan après une pause.
      const dt = Math.min(clock.getDelta(), 0.05);
      uniforms.uTime.value += dt;
      if (targetQuat) {
        // Rotation automatique vers les sources : on se rapproche un peu de la cible à chaque
        // image (mouvement qui ralentit en arrivant), indépendamment du nombre d'images par seconde.
        globe.quaternion.slerp(targetQuat, 1 - Math.pow(0.02, dt));
        if (globe.quaternion.angleTo(targetQuat) < 0.002) targetQuat = null;
      } else {
        globe.rotateOnWorldAxis(new THREE.Vector3(0, 1, 0), velY);
        globe.rotateOnWorldAxis(new THREE.Vector3(1, 0, 0), velX);
        // Inertie : quand on lâche le globe, la vitesse diminue peu à peu. velY revient vers
        // la petite rotation de repos, sauf si des arcs sont affichés (on garde les sources en face).
        if (!dragging) {
          velX *= 0.94;
          velY = velY * 0.96 + (reduced || arcs.children.length ? 0 : 0.0012) * 0.04;
        }
      }
      // Animation du tracé des arcs en un peu moins d'une seconde, avec un ralenti à la fin
      // (courbe "ease-out" : 1 - (1 - x)³).
      if (arcProgress < 1) {
        arcProgress = Math.min(1, arcProgress + dt * 1.1);
        const eased = 1 - Math.pow(1 - arcProgress, 3);
        arcs.children.forEach((child) => {
          const line = child as THREE.Line;
          const count = line.geometry.attributes.position.count;
          line.geometry.setDrawRange(0, Math.ceil(count * eased));
        });
      }
      renderer.render(scene, camera);
    };
    tick();

    // Nettoyage quand le composant disparaît : on arrête l'animation, on retire les écouteurs
    // et on libère la mémoire de la carte graphique (sinon fuite mémoire à chaque changement de page).
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onDown);
      renderer.domElement.removeEventListener("pointermove", onMove);
      renderer.domElement.removeEventListener("pointerup", onUp);
      renderer.domElement.removeEventListener("pointercancel", onUp);
      geometry.dispose();
      material.dispose();
      renderer.dispose();
      mount.removeChild(renderer.domElement);
      apiRef.current = null;
    };
  }, [collections]);

  // Les trois effets suivants transmettent à la scène les changements venus de AskView.
  useEffect(() => {
    apiRef.current?.setHighlights(citations);
  }, [citations]);

  useEffect(() => {
    apiRef.current?.setFocus(focusedId);
  }, [focusedId]);

  useEffect(() => {
    apiRef.current?.setState(state);
  }, [state]);

  return <div ref={mountRef} className="globe" aria-hidden="true" />;
}
