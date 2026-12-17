/**
 * T3-Shield — Présentation de soutenance PFA (AI & Data)
 * Ayoub Zitouni — EMSI / SensThings
 *
 * Contenu strictement dérivé du rapport final :
 * T3-Shield_Rapport_Stage_AI_Data_Final.pdf
 */
const pptxgen = require("pptxgenjs");
const path = require("path");

const FIG = path.resolve(__dirname, "..", "rapport", "figures");
const img = (p) => path.join(FIG, p);

// ─────────────────────────────────────────── Design system
const C = {
  navy:    "0E1B2A",
  navy2:   "17293C",
  navy3:   "22394F",
  teal:    "1C7293",
  tealLt:  "E7F0F5",
  mint:    "07866B",
  mintLt:  "E2F4F0",
  amber:   "B56A18",
  amberLt: "FBF1E1",
  red:     "A93226",
  redLt:   "FAEAE8",
  ink:     "0E1B2A",
  muted:   "5B6B7C",
  muted2:  "8A9AA8",
  line:    "DCE3EA",
  surf:    "F5F7FA",
  white:   "FFFFFF",
};
const HEAD = "Cambria";
const BODY = "Calibri";

const W = 13.333, H = 7.5;
const M = 0.62;                 // marge latérale
const CW = W - 2 * M;           // largeur de contenu

const shadow = (o = {}) => ({
  type: "outer", angle: 90, blur: 10, offset: 2, color: "94A5B4",
  opacity: 0.22, ...o,
});

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.author = "Ayoub Zitouni";
pres.company = "SensThings";
pres.title = "T3-Shield — Soutenance PFA AI & Data";

// ─────────────────────────────────────────── Helpers
function darkSlide() {
  const s = pres.addSlide();
  s.background = { color: C.navy };
  return s;
}

function lightSlide() {
  const s = pres.addSlide();
  s.background = { color: C.white };
  return s;
}

/** Titre de slide + numéro de section + bouton Accueil discret. */
function head(s, num, title, kicker) {
  s.addShape(pres.ShapeType.ellipse, {
    x: M, y: 0.44, w: 0.62, h: 0.62, fill: { color: C.teal },
  });
  s.addText(num, {
    x: M, y: 0.44, w: 0.62, h: 0.62, align: "center", valign: "middle",
    fontFace: BODY, fontSize: 18, bold: true, color: C.white, isTextBox: true, margin: 0,
  });
  s.addText(title, {
    x: M + 0.85, y: 0.40, w: CW - 2.2, h: 0.5, align: "left", valign: "middle",
    fontFace: HEAD, fontSize: 30, bold: true, color: C.ink, isTextBox: true, margin: 0,
  });
  if (kicker) {
    s.addText(kicker, {
      x: M + 0.87, y: 0.88, w: CW - 2.2, h: 0.28, align: "left", valign: "top",
      fontFace: BODY, fontSize: 13, color: C.muted, isTextBox: true, margin: 0,
    });
  }
  // Bouton Accueil (vers le plan, slide 2)
  s.addShape(pres.ShapeType.roundRect, {
    x: W - M - 1.05, y: 0.52, w: 1.05, h: 0.36, rectRadius: 0.18,
    fill: { color: C.surf }, line: { color: C.line, width: 1 },
    hyperlink: { slide: 2, tooltip: "Retour au plan" },
  });
  s.addText("Plan", {
    x: W - M - 1.05, y: 0.52, w: 1.05, h: 0.36, align: "center", valign: "middle",
    fontFace: BODY, fontSize: 11, color: C.teal, bold: true, isTextBox: true, margin: 0,
    hyperlink: { slide: 2, tooltip: "Retour au plan" },
  });
}

/** Carte arrondie teintée (sans liseré d'accent). */
function card(s, x, y, w, h, fill, opts = {}) {
  s.addShape(pres.ShapeType.roundRect, {
    x, y, w, h, rectRadius: 0.10,
    fill: { color: fill },
    line: opts.line ? { color: opts.line, width: 1 } : { color: fill },
    ...(opts.shadow ? { shadow: shadow() } : {}),
  });
}

/** Pastille ronde avec un glyphe/numéro. */
function badge(s, x, y, d, color, glyph, size = 13, glyphColor = "FFFFFF") {
  s.addShape(pres.ShapeType.ellipse, { x, y, w: d, h: d, fill: { color } });
  s.addText(glyph, {
    x, y, w: d, h: d, align: "center", valign: "middle",
    fontFace: BODY, fontSize: size, bold: true, color: glyphColor, isTextBox: true, margin: 0,
  });
}

function txt(s, text, o) {
  s.addText(text, { fontFace: BODY, isTextBox: true, margin: 0, ...o });
}

/** Flèche fine vers la droite (pipeline horizontal). */
function arrowR(s, x, y, w, color = C.muted2) {
  s.addShape(pres.ShapeType.rightArrow, {
    x, y, w, h: 0.16, fill: { color }, line: { color },
  });
}
/** Flèche fine vers le bas. */
function arrowD(s, x, y, h, color = C.muted2) {
  s.addShape(pres.ShapeType.downArrow, {
    x, y, w: 0.16, h, fill: { color }, line: { color },
  });
}

function foot(s, text) {
  txt(s, text, {
    x: M, y: H - 0.52, w: CW, h: 0.3, align: "left", valign: "middle",
    fontSize: 10, color: C.muted2, italic: true,
  });
}

// ══════════════════════════════════════════════════════════════
// SLIDE 1 — Page de garde
// ══════════════════════════════════════════════════════════════
{
  const s = darkSlide();

  // Halo décoratif discret
  s.addShape(pres.ShapeType.ellipse, {
    x: 9.3, y: -1.9, w: 6.2, h: 6.2, fill: { color: C.teal, transparency: 88 }, line: { color: C.navy } });
  s.addShape(pres.ShapeType.ellipse, {
    x: 10.6, y: -0.7, w: 3.6, h: 3.6, fill: { color: C.mint, transparency: 90 }, line: { color: C.navy } });

  txt(s, "PROJET DE FIN D'ANNÉE  ·  AI & DATA", {
    x: M, y: 1.18, w: 8.6, h: 0.3, fontSize: 13, bold: true, color: "6FC3DF", charSpacing: 2,
  });

  txt(s, "T3-Shield", {
    x: M, y: 1.62, w: 9.0, h: 1.05, fontFace: HEAD, fontSize: 58, bold: true, color: C.white,
  });

  txt(s, "Couche d'intelligence analytique et détection d'anomalies", {
    x: M, y: 2.68, w: 9.0, h: 0.5, fontSize: 21, color: "C8D6E2",
  });

  // Mini-parcours IoT → Data → IA → Alerte
  const chips = ["IoT", "Données", "IA", "Détection", "Alerte"];
  const cw = 1.44, gap = 0.36;
  chips.forEach((t, i) => {
    const x = M + i * (cw + gap);
    s.addShape(pres.ShapeType.roundRect, {
      x, y: 3.42, w: cw, h: 0.52, rectRadius: 0.26,
      fill: { color: C.navy2 }, line: { color: C.navy3, width: 1 },
    });
    txt(s, t, { x, y: 3.42, w: cw, h: 0.52, align: "center", valign: "middle",
      fontSize: 12, bold: true, color: "9FD4E8" });
    if (i < chips.length - 1) arrowR(s, x + cw + 0.08, 3.60, gap - 0.16, C.navy3);
  });

  // Bloc identité
  s.addShape(pres.ShapeType.roundRect, {
    x: M, y: 4.36, w: 7.7, h: 1.92, rectRadius: 0.12,
    fill: { color: C.navy2 }, line: { color: C.navy3, width: 1 },
  });
  txt(s, "Réalisé par", { x: M + 0.42, y: 4.60, w: 3.2, h: 0.24, fontSize: 11, color: C.muted2 });
  txt(s, "Ayoub ZITOUNI", { x: M + 0.42, y: 4.84, w: 3.4, h: 0.34, fontSize: 19, bold: true, color: C.white });
  txt(s, "École Marocaine des Sciences de l'Ingénieur", {
    x: M + 0.42, y: 5.20, w: 3.6, h: 0.5, fontSize: 11, color: "9FB3C4" });

  txt(s, "Encadrant professionnel", { x: M + 4.30, y: 4.60, w: 3.1, h: 0.24, fontSize: 11, color: C.muted2 });
  txt(s, "M. Amine ELMOADIN", { x: M + 4.30, y: 4.84, w: 3.2, h: 0.34, fontSize: 17, bold: true, color: C.white });
  txt(s, "SensThings  ·  Année universitaire 2025-2026", {
    x: M + 4.30, y: 5.20, w: 3.2, h: 0.5, fontSize: 11, color: "9FB3C4" });

  // Logos
  s.addShape(pres.ShapeType.roundRect, {
    x: 9.05, y: 4.36, w: 3.66, h: 1.92, rectRadius: 0.12, fill: { color: C.white } });
  s.addImage({ path: img("emsi_logo_haut.png"), x: 9.30, y: 4.58, w: 2.10, h: 0.52 });
  s.addImage({ path: img("fig_sensthings_logo_main.png"), x: 11.62, y: 4.50, w: 0.86, h: 0.84 });
  txt(s, "SensThings  ·  Deeptech IoT", {
    x: 9.30, y: 5.52, w: 3.16, h: 0.3, fontSize: 10.5, color: C.muted, align: "left" });

  txt(s, "Soutenance  ·  Juin 2026", {
    x: M, y: 6.52, w: 6, h: 0.3, fontSize: 11, color: C.muted2 });

  s.addNotes(
`Bonjour, je m'appelle Ayoub Zitouni, étudiant ingénieur à l'EMSI.
Je vais vous présenter mon projet de fin d'année, réalisé au sein de SensThings, une entreprise marocaine de deeptech spécialisée dans l'IoT et la sécurité.

Le projet s'appelle T3-Shield. Ma mission a consisté à construire la couche d'intelligence analytique et de détection d'anomalies de cette plateforme.

J'ai été encadré par Monsieur Amine Almoaden côté entreprise.

TRANSITION : Voici comment je vais organiser cette présentation.

[Durée : 1 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 2 — Plan (menu interactif)
// ══════════════════════════════════════════════════════════════
{
  const s = darkSlide();
  txt(s, "Plan de la présentation", {
    x: M, y: 0.62, w: 8, h: 0.6, fontFace: HEAD, fontSize: 32, bold: true, color: C.white });
  txt(s, "Cliquez sur une section pour y accéder directement", {
    x: M, y: 1.20, w: 8, h: 0.3, fontSize: 12, color: C.muted2 });

  const items = [
    ["01", "Contexte",           "SensThings · T3-Shield",         3],
    ["02", "Problématique",      "Existant et limites",            5],
    ["03", "Solution",           "Mission et pipeline",            7],
    ["04", "Architecture",       "Backend et moteur",              9],
    ["05", "Intelligence & ML",  "Analytics · Risque · XAI",      12],
    ["06", "Réalisation",        "Temps réel et démonstration",   16],
    ["07", "Résultats",          "Tests et validation",           18],
    ["08", "Perspectives",       "Limites et conclusion",         19],
  ];

  const bw = 5.9, bh = 0.92, gx = 0.35, gy = 0.28;
  items.forEach((it, i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = M + col * (bw + gx), y = 1.82 + row * (bh + gy);
    const link = { slide: it[3], tooltip: `Aller à : ${it[1]}` };

    s.addShape(pres.ShapeType.roundRect, {
      x, y, w: bw, h: bh, rectRadius: 0.10,
      fill: { color: C.navy2 }, line: { color: C.navy3, width: 1 }, hyperlink: link,
    });
    badge(s, x + 0.26, y + 0.235, 0.45, C.teal, it[0], 12);
    txt(s, it[1], { x: x + 0.86, y: y + 0.15, w: bw - 1.1, h: 0.34,
      fontSize: 16, bold: true, color: C.white, valign: "middle", hyperlink: link });
    txt(s, it[2], { x: x + 0.86, y: y + 0.49, w: bw - 1.1, h: 0.28,
      fontSize: 11, color: "9FB3C4", valign: "middle", hyperlink: link });
  });

  txt(s, "Durée estimée : 18 minutes  ·  suivies d'une démonstration", {
    x: M, y: 6.72, w: CW, h: 0.3, fontSize: 11, color: C.muted2, italic: true });

  s.addNotes(
`La présentation suit une progression logique en huit temps : d'abord le contexte de l'entreprise et du produit, puis la problématique et les limites de l'existant.

Je présenterai ensuite ma mission et la solution que j'ai construite, son architecture, puis le cœur technique : la détection d'anomalies, l'analytique comportementale et le machine learning.

Je terminerai par la démonstration, les résultats de validation et les perspectives.

TRANSITION : Commençons par l'entreprise qui m'a accueilli.

[Durée : 30 s]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 3 — SensThings
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "01", "SensThings", "Organisme d'accueil");

  // Colonne gauche : logo + identité
  card(s, M, 1.55, 3.5, 4.55, C.surf, { line: C.line });
  s.addImage({ path: img("fig_sensthings_logo_main.png"), x: M + 0.85, y: 1.85, w: 1.8, h: 1.77 });
  txt(s, "Deeptech marocaine", {
    x: M + 0.3, y: 3.78, w: 2.9, h: 0.3, align: "center", fontSize: 15, bold: true, color: C.ink });

  const facts = [
    ["Création", "2022"],
    ["Origine", "Spin-off UM6P"],
    ["Sites", "Ben Guérir · Rabat · Skhirat"],
  ];
  facts.forEach((f, i) => {
    const y = 4.20 + i * 0.56;
    txt(s, f[0], { x: M + 0.30, y, w: 1.05, h: 0.28, fontSize: 10.5, color: C.muted });
    txt(s, f[1], { x: M + 1.35, y, w: 1.85, h: 0.28, fontSize: 11.5, bold: true, color: C.ink });
  });

  // Colonne droite : 3 axes
  txt(s, "Trois axes d'activité", {
    x: M + 3.85, y: 1.58, w: 6, h: 0.32, fontSize: 16, bold: true, color: C.ink });

  const axes = [
    [C.teal,  "1", "Dispositifs embarqués",
      "Capteurs, passerelles et dispositifs de scan pour institutions publiques et grands opérateurs."],
    [C.mint,  "2", "Plateformes logicielles cloud",
      "Agrégation des données produites par les dispositifs et restitution aux utilisateurs."],
    [C.amber, "3", "Intégration et accompagnement",
      "Déploiement terrain, formation des opérateurs, supervision à grande échelle."],
  ];
  axes.forEach((a, i) => {
    const y = 2.02 + i * 1.10;
    card(s, M + 3.85, y, 8.22, 0.94, C.surf);
    badge(s, M + 4.08, y + 0.235, 0.47, a[0], a[1], 13);
    txt(s, a[2], { x: M + 4.72, y: y + 0.14, w: 7.2, h: 0.28, fontSize: 13.5, bold: true, color: C.ink });
    txt(s, a[3], { x: M + 4.72, y: y + 0.44, w: 7.2, h: 0.42, fontSize: 11.5, color: C.muted });
  });

  // Encart rôle dans le projet
  card(s, M + 3.85, 5.38, 8.22, 0.72, C.tealLt);
  badge(s, M + 4.08, 5.54, 0.40, C.teal, "T3", 10);
  txt(s, "Rôle dans le projet : SensThings conçoit le dispositif T3 Shield et la plateforme cloud qui exploite ses signaux.", {
    x: M + 4.65, y: 5.38, w: 7.25, h: 0.72, valign: "middle", fontSize: 12, color: C.ink });

  foot(s, "Source : rapport, chapitre 1 — Présentation de l'organisme d'accueil.");

  s.addNotes(
`SensThings est une jeune entreprise marocaine de deeptech, créée en 2022, issue de l'Université Mohammed VI Polytechnique. Elle dispose d'un site industriel à Ben Guérir, d'une antenne à Rabat et d'une usine de production à Skhirat.

Son activité s'organise en trois axes : la conception de dispositifs embarqués, le développement des plateformes cloud qui exploitent leurs données, et l'intégration sur le terrain auprès des institutions.

C'est exactement à la jonction des deux premiers axes que se situe mon travail : exploiter, dans le cloud, les données produites par le matériel.

TRANSITION : Voyons maintenant le produit concerné, T3-Shield.

[Durée : 1 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 4 — Contexte T3-Shield
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "01", "T3 Shield : du terrain à la plateforme", "Contexte du projet");

  // Photo produit
  card(s, M, 1.55, 5.15, 3.28, C.surf, { line: C.line });
  s.addImage({ path: img("fig_t3shield_antennes.png"), x: M + 0.18, y: 1.73, w: 4.79, h: 2.67 });
  txt(s, "Dispositif T3 Shield — détection radiofréquence en salle d'examen", {
    x: M + 0.18, y: 4.44, w: 4.79, h: 0.28, fontSize: 10, color: C.muted, italic: true });

  // Chiffres clés
  const kpi = [
    ["~2 000", "unités prévues"],
    ["12", "régions"],
    ["2026", "baccalauréat"],
  ];
  kpi.forEach((k, i) => {
    const x = M + i * 1.77;
    card(s, x, 4.98, 1.60, 1.12, C.tealLt);
    txt(s, k[0], { x, y: 5.10, w: 1.60, h: 0.48, align: "center", fontFace: HEAD,
      fontSize: 22, bold: true, color: C.teal });
    txt(s, k[1], { x, y: 5.60, w: 1.60, h: 0.36, align: "center", fontSize: 10.5, color: C.muted });
  });

  // Chaîne de valeur verticale
  txt(s, "Chaîne de la donnée", {
    x: M + 5.55, y: 1.58, w: 6.5, h: 0.3, fontSize: 16, bold: true, color: C.ink });

  const flow = [
    [C.teal,  "Dispositif T3 Shield", "Scan RF d'une salle : téléphonie, WiFi, Bluetooth"],
    [C.teal,  "Télémétrie",           "Analyses RF + signaux de vie (batterie, capteurs, statuts)"],
    [C.navy3, "Backend cloud",        "Réception, validation et persistance"],
    [C.amber, "Analyse",              "Détection d'anomalies et évaluation du risque"],
    [C.mint,  "Alerte / Dashboard",   "Restitution temps réel au superviseur"],
  ];
  flow.forEach((f, i) => {
    const y = 2.00 + i * 0.86;
    card(s, M + 5.55, y, 6.52, 0.68, i >= 3 ? C.surf : C.surf);
    badge(s, M + 5.74, y + 0.155, 0.37, f[0], String(i + 1), 11);
    txt(s, f[1], { x: M + 6.24, y: y + 0.06, w: 2.6, h: 0.56, valign: "middle",
      fontSize: 12.5, bold: true, color: C.ink });
    txt(s, f[2], { x: M + 8.86, y: y + 0.06, w: 3.1, h: 0.56, valign: "middle",
      fontSize: 10.5, color: C.muted });
    if (i < flow.length - 1) arrowD(s, M + 5.92, y + 0.70, 0.16, C.muted2);
  });

  foot(s, "Certification internationale ANSI/IEEE Std 149 obtenue en avril 2026 (BTL Inc.).");

  s.addNotes(
`T3 Shield est un appareil de détection radiofréquence conçu par SensThings. Porté par un vérificateur, il scanne une salle d'examen et détecte les communications sans fil : téléphonie mobile, WiFi, Bluetooth.

Pour le baccalauréat 2026, près de 2 000 unités doivent être déployées sur les douze régions du Royaume.

Chaque appareil remonte en continu deux types de données : les analyses radiofréquence, et des signaux de vie — batterie, température, état des capteurs. Ces données arrivent dans le backend cloud, sont stockées, puis doivent être analysées pour produire des alertes.

Le point important, c'est que la chaîne existait déjà jusqu'au stockage. C'est l'étape « Analyse » qui manquait.

TRANSITION : Et c'est précisément là que se situe la problématique.

[Durée : 1 min 30]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 5 — Problématique
// ══════════════════════════════════════════════════════════════
{
  const s = darkSlide();

  s.addShape(pres.ShapeType.ellipse, {
    x: 10.4, y: 4.6, w: 5.0, h: 5.0, fill: { color: C.teal, transparency: 90 }, line: { color: C.navy } });

  badge(s, M, 0.52, 0.62, C.teal, "02", 18);
  txt(s, "Problématique", {
    x: M + 0.85, y: 0.48, w: 8, h: 0.5, fontFace: HEAD, fontSize: 30, bold: true, color: C.white, valign: "middle" });
  s.addShape(pres.ShapeType.roundRect, {
    x: W - M - 1.05, y: 0.56, w: 1.05, h: 0.36, rectRadius: 0.18,
    fill: { color: C.navy2 }, line: { color: C.navy3, width: 1 }, hyperlink: { slide: 2 } });
  txt(s, "Plan", { x: W - M - 1.05, y: 0.56, w: 1.05, h: 0.36, align: "center", valign: "middle",
    fontSize: 11, bold: true, color: "9FD4E8", hyperlink: { slide: 2 } });

  // Question centrale
  card(s, M, 1.38, CW, 1.08, C.navy2);
  txt(s, "« Comment transformer la télémétrie IoT en information intelligente et exploitable ? »", {
    x: M + 0.4, y: 1.38, w: CW - 0.8, h: 1.08, valign: "middle", align: "center",
    fontFace: HEAD, fontSize: 21, italic: true, color: "9FD4E8" });

  const qs = [
    ["?", "Détection automatique", "Comment détecter seul les situations anormales d'un parc de milliers d'appareils ?"],
    ["!", "Faux positifs",         "Comment alerter sans noyer les superviseurs sous le bruit ?"],
    ["~", "Comportement propre",   "Comment apprendre l'habitude de chaque appareil avec une mémoire bornée ?"],
    ["+", "Règles et ML",          "Comment combiner déterminisme et apprentissage sans double comptage ?"],
    ["=", "Explicabilité",         "Comment rendre chaque alerte justifiable et auditable ?"],
  ];
  const bw2 = 2.35, gx2 = 0.25;
  qs.forEach((q, i) => {
    const x = M + i * (bw2 + gx2);
    card(s, x, 2.86, bw2, 2.62, C.navy2);
    badge(s, x + (bw2 - 0.5) / 2, 3.10, 0.50, C.teal, q[0], 16);
    txt(s, q[1], { x: x + 0.16, y: 3.74, w: bw2 - 0.32, h: 0.56, align: "center",
      fontSize: 13, bold: true, color: C.white });
    txt(s, q[2], { x: x + 0.16, y: 4.34, w: bw2 - 0.32, h: 1.0, align: "center",
      fontSize: 10.5, color: "9FB3C4" });
  });

  card(s, M, 5.76, CW, 0.78, C.navy3);
  txt(s, "Enjeu institutionnel : les alertes alimentent des procédures officielles — elles doivent être justifiables.", {
    x: M + 0.4, y: 5.76, w: CW - 0.8, h: 0.78, valign: "middle", align: "center",
    fontSize: 13, color: C.white });

  s.addNotes(
`Avant mon intervention, le backend recevait, validait et stockait les données des dispositifs. Il diffusait même les analyses en temps réel. Mais il ne les interprétait pas.

À l'échelle de 2 000 appareils, la question n'est plus « les données arrivent-elles ? » mais « que signifient-elles ? ».

Cinq questions structurent le projet : détecter automatiquement, sans générer trop de faux positifs, en apprenant le comportement propre à chaque appareil, en combinant règles et machine learning sans double comptage, et surtout en restant explicable.

Ce dernier point est essentiel : dans un contexte institutionnel, une alerte qu'on ne peut pas justifier est une alerte inutilisable.

TRANSITION : Regardons concrètement ce qui existait et ce qui manquait.

[Durée : 1 min 15]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 6 — Étude de l'existant
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "02", "Étude de l'existant", "Ce qui existait avant mon intervention, et ce qui manquait");

  const colX = [M, M + 3.95, M + 8.15];
  const colW = [3.75, 4.00, 3.93];
  const heads = [
    ["EXISTANT", C.teal],
    ["LIMITE", C.amber],
    ["BESOIN", C.mint],
  ];
  heads.forEach((h, i) => {
    card(s, colX[i], 1.52, colW[i], 0.48, i === 0 ? C.tealLt : i === 1 ? C.amberLt : C.mintLt);
    txt(s, h[0], { x: colX[i], y: 1.52, w: colW[i], h: 0.48, align: "center", valign: "middle",
      fontSize: 12.5, bold: true, color: h[1], charSpacing: 1 });
  });

  const rows = [
    ["Collecte et stockage de la télémétrie",
     "Surveillance purement manuelle : aucune détection automatique",
     "Un moteur de détection à seuils explicites"],
    ["Écrans de santé du parc",
     "Aucune mémoire du comportement habituel d'un appareil",
     "Un profil comportemental par appareil"],
    ["Historique des analyses et des heartbeats",
     "Aucune synthèse : le superviseur trie lui-même les événements bruts",
     "Un score de risque agrégé et hiérarchisé"],
    ["Diffusion temps réel des analyses",
     "Une alerte automatique serait une « boîte noire »",
     "Une explication factuelle attachée à chaque alerte"],
  ];
  rows.forEach((r, i) => {
    const y = 2.12 + i * 1.10;
    for (let c = 0; c < 3; c++) {
      card(s, colX[c], y, colW[c], 0.96, c === 1 ? C.amberLt : C.surf);
      txt(s, r[c], { x: colX[c] + 0.22, y: y + 0.04, w: colW[c] - 0.44, h: 0.88, valign: "middle",
        fontSize: 11.5, color: c === 1 ? C.ink : C.ink });
    }
    if (i < rows.length) {
      arrowR(s, colX[0] + colW[0] + 0.045, y + 0.40, 0.31, C.muted2);
      arrowR(s, colX[1] + colW[1] + 0.045, y + 0.40, 0.31, C.muted2);
    }
  });

  foot(s, "Source : rapport, chapitre 1 — Étude de l'existant.");

  s.addNotes(
`Cette slide résume l'analyse de l'existant, telle qu'elle figure dans mon rapport.

À gauche : ce qui fonctionnait déjà — la collecte, le stockage, les écrans de santé, la diffusion temps réel. La plateforme était donc solide sur la partie transport de la donnée.

Au centre : les limites. Aucune détection automatique, aucune mémoire du comportement, aucune synthèse du risque, et le risque d'alertes non explicables.

À droite : les besoins qui en découlent, et qui définissent exactement ma mission.

TRANSITION : Ces quatre besoins se traduisent en sept chantiers.

[Durée : 1 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 7 — Ma mission
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "03", "Ma mission — AI & Data", "Sept chantiers, du socle déterministe à la restitution");

  const missions = [
    [C.teal,  "Détection d'anomalies", "Moteur de 13 règles déterministes, architecture hexagonale"],
    [C.teal,  "Analytics",             "Vecteur de 20 caractéristiques extrait à chaque événement"],
    [C.mint,  "Profils comportementaux","Baselines par appareil via l'algorithme de Welford"],
    [C.amber, "Risk Scoring",          "Score 0–100 décomposable, à décroissance temporelle"],
    [C.teal,  "Machine Learning",      "4 modèles de détection de nouveauté calibrés"],
    [C.mint,  "Explicabilité (XAI)",   "Facteurs pondérés attachés à chaque anomalie"],
    [C.amber, "Temps réel & tests",    "Diffusion Redis/WebSocket, 60 tests automatisés"],
  ];

  const cwd = 3.85, chg = 1.52, gxx = 0.28, gyy = 0.24;
  missions.forEach((m, i) => {
    const col = i % 3, row = Math.floor(i / 3);
    const x = M + col * (cwd + gxx), y = 1.52 + row * (chg + gyy);
    card(s, x, y, cwd, chg, C.surf);
    badge(s, x + 0.26, y + 0.30, 0.46, m[0], String(i + 1), 13);
    txt(s, m[1], { x: x + 0.84, y: y + 0.26, w: cwd - 1.06, h: 0.34, fontSize: 14, bold: true, color: C.ink });
    txt(s, m[2], { x: x + 0.84, y: y + 0.62, w: cwd - 1.06, h: 0.70, fontSize: 11.5, color: C.muted });
  });

  // Bandeau de synthèse : occupe les deux colonnes libres de la dernière ligne
  const byy = 1.52 + 2 * (chg + gyy);
  card(s, M + (cwd + gxx), byy, 2 * cwd + gxx, chg, C.navy);
  txt(s, "Construction de la couche d'intelligence analytique de T3-Shield", {
    x: M + (cwd + gxx) + 0.4, y: byy, w: 2 * cwd + gxx - 0.8, h: chg,
    valign: "middle", align: "center", fontFace: HEAD, fontSize: 19, bold: true, color: C.white });

  foot(s, "Chacun de ces chantiers a été développé de façon incrémentale, revu puis validé par des tests automatisés.");

  s.addNotes(
`Ma mission comportait sept chantiers.

Le socle, d'abord : un moteur de détection à base de règles déterministes, bâti sur une architecture hexagonale.

Puis la couche analytique : extraction de caractéristiques, profils comportementaux par appareil, et un score de risque synthétique.

Ensuite l'apprentissage automatique, avec quatre modèles de détection de nouveauté, et l'explicabilité des alertes.

Enfin l'intégration : la diffusion temps réel et la validation par les tests.

L'ensemble forme ce que j'appelle la couche d'intelligence analytique de T3-Shield.

TRANSITION : Voyons comment ces briques s'enchaînent.

[Durée : 1 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 8 — Solution : le pipeline
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "03", "La solution : un pipeline en 7 étapes", "De la télémétrie brute à l'alerte expliquée");

  const steps = [
    [C.navy3, "Télémétrie",     "Événement normalisé"],
    [C.teal,  "Features",       "20 caractéristiques"],
    [C.teal,  "Règles",         "13 règles déterministes"],
    [C.mint,  "Profil",         "Baseline par appareil"],
    [C.mint,  "Machine Learning","Détection de nouveauté"],
    [C.amber, "Risk Score",     "0 – 100, décomposable"],
    [C.amber, "Explication",    "Facteurs pondérés"],
  ];
  const sw = 1.58, sg = 0.20;
  steps.forEach((st, i) => {
    const x = M + i * (sw + sg);
    card(s, x, 1.70, sw, 2.46, C.surf);
    badge(s, x + (sw - 0.46) / 2, 1.92, 0.46, st[0], String(i + 1), 12);
    txt(s, st[1], { x: x + 0.08, y: 2.52, w: sw - 0.16, h: 0.66, align: "center",
      fontSize: 12.5, bold: true, color: C.ink });
    txt(s, st[2], { x: x + 0.08, y: 3.20, w: sw - 0.16, h: 0.76, align: "center",
      fontSize: 10.5, color: C.muted });
    if (i < steps.length - 1) arrowR(s, x + sw + 0.02, 2.85, sg - 0.04, C.muted2);
  });

  // Sortie
  card(s, M, 4.40, CW, 0.76, C.tealLt);
  txt(s, "→   Anomalie persistée, score mis à jour, alerte diffusée en temps réel au superviseur concerné", {
    x: M + 0.4, y: 4.40, w: CW - 0.8, h: 0.76, valign: "middle", align: "center",
    fontSize: 13.5, bold: true, color: C.teal });

  // Trois principes
  const prin = [
    ["Le déterministe d'abord", "Chaque alerte reste justifiable par un seuil connu et documenté."],
    ["Le ML en complément",     "Un détecteur ML est enregistré comme une règle, plafonné à 30 points sur 100."],
    ["L'explication toujours",  "Aucune anomalie n'est publiée sans ses facteurs explicatifs."],
  ];
  prin.forEach((p, i) => {
    const x = M + i * (4.05 + 0.24);
    card(s, x, 5.38, 4.05, 1.04, C.surf);
    txt(s, p[0], { x: x + 0.24, y: 5.50, w: 3.6, h: 0.3, fontSize: 12.5, bold: true, color: C.teal });
    txt(s, p[1], { x: x + 0.24, y: 5.80, w: 3.6, h: 0.52, fontSize: 10.5, color: C.muted });
  });

  s.addNotes(
`Voici la solution dans son ensemble, sous forme de pipeline.

À chaque événement de télémétrie reçu, le système extrait vingt caractéristiques numériques. Ces caractéristiques alimentent en parallèle trois choses : les treize règles déterministes, le profil comportemental de l'appareil, et les modèles de machine learning.

Les trois signaux convergent ensuite vers un score de risque unique, de 0 à 100, accompagné d'une explication.

Trois principes guident cette conception : le déterministe d'abord, car chaque alerte doit rester justifiable ; le machine learning en complément, jamais en remplacement ; et une explication systématique.

TRANSITION : Voyons maintenant où tout cela s'insère techniquement.

[Durée : 1 min 15]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 9 — Architecture générale
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "04", "Architecture générale", "Ma contribution s'insère dans le worker et l'API du tableau de bord");

  // Colonne de gauche : la chaîne
  const chain = [
    [C.navy3, "Dispositifs T3-Shield", "Heartbeats et analyses RF",           false],
    [C.navy3, "API d'ingestion",       "FastAPI — validation, réponse 202",   false],
    [C.navy3, "MongoDB",               "Persistance de la télémétrie",        false],
    [C.teal,  "Worker périodique",     "Toutes les 30 s, curseur durable",    true],
    [C.teal,  "Moteur d'anomalies",    "13 règles + détecteurs ML",           true],
    [C.mint,  "Analytics / IA",        "Features, profils, modèles",          true],
    [C.amber, "Risk Score + explication", "Score 0–100 décomposable",         true],
    [C.navy3, "Redis Pub/Sub",         "Canal devices:{client}",              false],
    [C.navy3, "WebSocket",             "Fan-out par périmètre",               false],
    [C.navy3, "Dashboard superviseur", "Alertes et risques en direct",        false],
  ];

  const bx = M + 0.30, bwid = 5.05, bhh = 0.47, step = 0.545;
  const y0 = 1.55;

  // Cadre « ma contribution »
  s.addShape(pres.ShapeType.roundRect, {
    x: M, y: y0 + 3 * step - 0.09, w: 6.30, h: 4 * step - 0.01, rectRadius: 0.10,
    fill: { color: C.tealLt }, line: { color: C.teal, width: 1.5, dashType: "dash" },
  });
  txt(s, "MA CONTRIBUTION", {
    x: M + 4.92, y: y0 + 3 * step + 0.72, w: 1.46, h: 0.3, align: "center",
    fontSize: 9, bold: true, color: C.teal, charSpacing: 0.6, rotate: 90 });

  chain.forEach((c, i) => {
    const y = y0 + i * step;
    card(s, bx, y, bwid, bhh, c[3] ? C.white : C.surf, c[3] ? { line: C.teal } : {});
    badge(s, bx + 0.14, y + 0.085, 0.30, c[0], "", 9);
    txt(s, c[1], { x: bx + 0.56, y, w: 2.3, h: bhh, valign: "middle",
      fontSize: 11.5, bold: true, color: C.ink });
    txt(s, c[2], { x: bx + 2.88, y, w: 2.05, h: bhh, valign: "middle",
      fontSize: 9.5, color: C.muted });
    if (i < chain.length - 1) arrowD(s, bx + 0.21, y + bhh + 0.005, 0.07, C.muted2);
  });

  // Colonne de droite : les 4 services + technos
  txt(s, "Quatre services, une image Docker", {
    x: M + 6.62, y: 1.55, w: 5.5, h: 0.3, fontSize: 15, bold: true, color: C.ink });

  const svc = [
    ["main_ingestion", "Réception de la télémétrie"],
    ["main_dashboard", "Consultation et administration"],
    ["main_websocket", "Diffusion temps réel"],
    ["main_worker",    "4 jobs périodiques (dont le moteur)"],
  ];
  svc.forEach((v, i) => {
    const y = 2.00 + i * 0.66;
    card(s, M + 6.62, y, 5.45, 0.56, i === 3 ? C.tealLt : C.surf);
    txt(s, v[0], { x: M + 6.84, y, w: 2.15, h: 0.56, valign: "middle",
      fontSize: 11, bold: true, color: i === 3 ? C.teal : C.ink, fontFace: "Consolas" });
    txt(s, v[1], { x: M + 9.05, y, w: 2.85, h: 0.56, valign: "middle",
      fontSize: 10.5, color: C.muted });
  });

  txt(s, "Socle technique", {
    x: M + 6.62, y: 4.82, w: 5.5, h: 0.3, fontSize: 15, bold: true, color: C.ink });

  const logos = ["python.png", "fastapi.png", "mongodb.png", "redis.png", "websocket.png", "sklearn.png", "docker.png"];
  logos.forEach((l, i) => {
    const x = M + 6.70 + i * 0.78;
    s.addShape(pres.ShapeType.roundRect, { x, y: 5.26, w: 0.64, h: 0.64, rectRadius: 0.12,
      fill: { color: C.surf }, line: { color: C.line, width: 1 } });
    s.addImage({ path: img(path.join("logos", l)), x: x + 0.10, y: 5.36, w: 0.44, h: 0.44 });
  });
  txt(s, "Python 3.12 · FastAPI · MongoDB · Redis · WebSocket · scikit-learn · Docker", {
    x: M + 6.62, y: 6.02, w: 5.5, h: 0.3, fontSize: 10, color: C.muted });

  s.addNotes(
`Voici l'architecture complète, et surtout où se situe ma contribution.

Le flux part des dispositifs, passe par l'API d'ingestion en FastAPI, et la télémétrie est stockée dans MongoDB. Cette partie existait déjà.

La zone encadrée en bleu, c'est mon travail : un worker qui s'exécute toutes les trente secondes, consomme les nouveaux heartbeats depuis un curseur durable, applique le moteur d'anomalies, l'analytique et les modèles, puis calcule le score de risque et son explication.

Le résultat repart ensuite vers Redis, puis le serveur WebSocket, puis le tableau de bord — en réutilisant les canaux existants, ce qui m'a permis d'hériter du cloisonnement multi-client sans écrire de code supplémentaire.

À droite : le backend s'exécute en quatre services issus d'une seule image Docker.

TRANSITION : Entrons dans le moteur de détection lui-même.

[Durée : 2 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 10 — Moteur de détection d'anomalies
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "04", "Moteur de détection d'anomalies", "Un cœur métier pur, isolé de toute infrastructure");

  // Hexagone conceptuel
  card(s, M, 1.55, 5.95, 3.05, C.surf, { line: C.line });
  txt(s, "Architecture hexagonale (ports et adaptateurs)", {
    x: M + 0.25, y: 1.70, w: 5.45, h: 0.3, fontSize: 13, bold: true, color: C.ink });

  s.addShape(pres.ShapeType.hexagon, {
    x: M + 2.05, y: 2.22, w: 1.85, h: 1.55, fill: { color: C.teal }, line: { color: C.teal } });
  txt(s, "Cœur\nPython pur", {
    x: M + 2.05, y: 2.22, w: 1.85, h: 1.55, align: "center", valign: "middle",
    fontSize: 12, bold: true, color: C.white });

  card(s, M + 0.25, 2.48, 1.62, 1.02, C.white, { line: C.line });
  txt(s, "TelemetrySource", { x: M + 0.31, y: 2.58, w: 1.50, h: 0.28, align: "center",
    fontSize: 9.5, bold: true, color: C.teal, fontFace: "Consolas" });
  txt(s, "Mongo\nou mémoire", { x: M + 0.31, y: 2.88, w: 1.50, h: 0.54, align: "center",
    fontSize: 9.5, color: C.muted });

  card(s, M + 4.08, 2.48, 1.62, 1.02, C.white, { line: C.line });
  txt(s, "AnomalyRepository", { x: M + 4.11, y: 2.58, w: 1.56, h: 0.28, align: "center",
    fontSize: 9, bold: true, color: C.teal, fontFace: "Consolas" });
  txt(s, "Mongo\nou mémoire", { x: M + 4.14, y: 2.88, w: 1.50, h: 0.54, align: "center",
    fontSize: 9.5, color: C.muted });

  arrowR(s, M + 1.90, 2.91, 0.13, C.muted2);
  arrowR(s, M + 3.93, 2.91, 0.13, C.muted2);

  txt(s, "Aucune dépendance à MongoDB, Redis ou à la configuration ⇒ testable sans infrastructure", {
    x: M + 0.25, y: 3.94, w: 5.45, h: 0.5, align: "center", fontSize: 10.5, italic: true, color: C.muted });

  // Cycle de traitement
  card(s, M, 4.80, 5.95, 1.62, C.tealLt);
  txt(s, "Cycle de traitement", { x: M + 0.25, y: 4.92, w: 5.45, h: 0.28,
    fontSize: 12.5, bold: true, color: C.teal });
  const cyc = ["TelemetryEvent", "AnomalyEngine", "13 règles", "Anomalie", "Risque / Alerte"];
  cyc.forEach((t, i) => {
    const x = M + 0.25 + i * 1.12;
    s.addShape(pres.ShapeType.roundRect, { x, y: 5.34, w: 1.00, h: 0.60, rectRadius: 0.08,
      fill: { color: C.white }, line: { color: C.white } });
    txt(s, t, { x: x + 0.03, y: 5.34, w: 0.94, h: 0.60, align: "center", valign: "middle",
      fontSize: 8.8, bold: true, color: C.ink });
    if (i < cyc.length - 1) arrowR(s, x + 1.01, 5.56, 0.10, C.teal);
  });

  // Mécanismes
  txt(s, "Les mécanismes qui rendent les alertes exploitables", {
    x: M + 6.30, y: 1.58, w: 5.8, h: 0.3, fontSize: 15, bold: true, color: C.ink });

  const mec = [
    [C.teal,  "État par appareil",
      "Fenêtres glissantes : 500 derniers événements, 200 dernières vitesses."],
    [C.amber, "Cooldown anti-spam",
      "Une règle ne peut ré-émettre qu'après 120 s (900 s pour la batterie faible)."],
    [C.amber, "Gestion par épisode",
      "Hors ligne et immobilité n'émettent qu'une fois, le drapeau se réarme au retour."],
    [C.mint,  "Curseur durable",
      "Fondé sur l'heure d'arrivée serveur : ni rejeu, ni perte, même si l'horloge dérive."],
    [C.mint,  "Isolation des défaillances",
      "Une règle en erreur est journalisée ; elle ne fait jamais tomber le moteur."],
  ];
  mec.forEach((m, i) => {
    const y = 2.02 + i * 0.90;
    card(s, M + 6.30, y, 5.78, 0.78, C.surf);
    badge(s, M + 6.50, y + 0.19, 0.40, m[0], "✓", 11);
    txt(s, m[1], { x: M + 7.03, y: y + 0.07, w: 5.0, h: 0.28, fontSize: 12, bold: true, color: C.ink });
    txt(s, m[2], { x: M + 7.03, y: y + 0.36, w: 5.0, h: 0.36, fontSize: 10.5, color: C.muted });
  });

  s.addNotes(
`Le moteur repose sur une architecture hexagonale, autrement dit un patron ports et adaptateurs.

Le cœur — les règles, la gestion d'état, la géométrie — est un module Python pur, sans aucune entrée-sortie. Il ne connaît ni MongoDB, ni Redis. Il communique uniquement à travers deux ports : une source de télémétrie et un dépôt d'anomalies.

Chaque port possède deux adaptateurs : un en mémoire pour les tests et la démonstration, un MongoDB pour la production. Concrètement, cela signifie que toute la suite de tests s'exécute sans lancer la moindre base de données.

À droite, les mécanismes qui rendent les alertes réellement exploitables. Le plus important est le cooldown : sans lui, un appareil en défaut génèrerait une alerte à chaque heartbeat. Avec la gestion par épisode, un appareil hors ligne pendant une heure produit une seule anomalie, pas cent vingt.

TRANSITION : Voyons quelles anomalies ce moteur détecte.

[Durée : 2 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 11 — Les 13 règles
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "04", "Les 13 règles, en 5 familles", "Chaque règle porte un seuil explicite, documenté et testé");

  const fams = [
    [C.teal, "CONNECTIVITÉ", [
      ["DEVICE_OFFLINE", "silence ≥ 360 s", "Haut"],
      ["SIGNAL_LOSS", "écart ≥ 180 s", "Moyen"],
      ["MISSING_DATA", "champ attendu absent", "Bas"],
    ]],
    [C.mint, "MOUVEMENT", [
      ["ABNORMAL_IMMOBILITY", "immobile ≥ 15 min", "Moyen"],
      ["ABNORMAL_SPEED", "3 < v ≤ 10 m/s", "Haut"],
      ["SHARP_TURN", "virage ≥ 100°", "Bas"],
    ]],
    [C.red, "ZONES", [
      ["ZONE_EXIT", "hors zone autorisée", "Haut"],
      ["FORBIDDEN_ZONE", "dans zone interdite", "Critique"],
    ]],
    [C.amber, "QUALITÉ DES DONNÉES", [
      ["POSITION_JUMP", "v > 10 m/s", "Moyen"],
      ["SENSOR_FAULT", "statut ou T > 80 °C", "Moyen"],
      ["DATA_INCONSISTENCY", "horloge / batterie", "Moyen"],
      ["LOW_BATTERY", "batterie < 15 %", "Bas"],
    ]],
    [C.navy3, "COMPORTEMENT", [
      ["UNUSUAL_BEHAVIOR", "|z| ≥ 3 vs baseline", "Moyen"],
    ]],
  ];

  const fx = [M, M + 2.53, M + 5.06, M + 7.59, M + 10.12];
  const fw = 2.36;
  fams.forEach((f, i) => {
    const x = fx[i];
    card(s, x, 1.52, fw, 0.44, C.surf);
    txt(s, f[1], { x, y: 1.52, w: fw, h: 0.44, align: "center", valign: "middle",
      fontSize: 10.5, bold: true, color: f[0], charSpacing: 0.4 });

    f[2].forEach((r, j) => {
      const y = 2.04 + j * 0.96;
      card(s, x, y, fw, 0.86, C.surf);
      badge(s, x + 0.12, y + 0.11, 0.24, f[0], "", 8);
      txt(s, r[0], { x: x + 0.10, y: y + 0.08, w: fw - 0.2, h: 0.28, align: "center",
        fontSize: 8.6, bold: true, color: C.ink, fontFace: "Consolas" });
      txt(s, r[1], { x: x + 0.10, y: y + 0.36, w: fw - 0.2, h: 0.24, align: "center",
        fontSize: 9.5, color: C.muted });
      txt(s, r[2], { x: x + 0.10, y: y + 0.60, w: fw - 0.2, h: 0.22, align: "center",
        fontSize: 8.5, bold: true, color: f[0] });
    });
  });

  card(s, M, 5.96, CW, 0.72, C.tealLt);
  txt(s, "6 règles spatiales sont câblées mais dormantes : elles s'activeront automatiquement dès que le firmware enverra la position continue.", {
    x: M + 0.4, y: 5.96, w: CW - 0.8, h: 0.72, valign: "middle", align: "center",
    fontSize: 12, color: C.teal, bold: true });

  s.addNotes(
`Les treize règles se répartissent en cinq familles.

La connectivité surveille la présence de l'appareil sur le réseau — par exemple, DEVICE_OFFLINE se déclenche après 360 secondes de silence.

Le mouvement et les zones exploitent la position : vitesse anormale au-delà de 3 mètres par seconde, sortie de zone autorisée, ou entrée en zone interdite, qui est la seule règle de niveau critique.

La qualité des données protège la confiance dans la donnée elle-même : capteur en défaut, température supérieure à 80 degrés, batterie sous 15 %.

Enfin le comportement : c'est la seule règle adaptative du socle, fondée sur un z-score de la vitesse par rapport à l'historique de l'appareil.

Un point d'honnêteté important : six de ces règles dépendent de la position continue, que le firmware n'envoie pas encore. Elles sont écrites, testées, et s'activeront automatiquement le jour où la donnée arrivera.

TRANSITION : Ces règles s'appuient sur une couche analytique que je vais maintenant détailler.

[Durée : 1 min 30]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 12 — Plateforme Analytics
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "05", "Plateforme Analytics", "Transformer chaque événement en connaissance sur l'appareil");

  // Le vecteur de 20 features
  card(s, M, 1.52, 6.05, 2.62, C.surf);
  txt(s, "Vecteur de 20 caractéristiques", {
    x: M + 0.25, y: 1.66, w: 5.5, h: 0.3, fontSize: 14, bold: true, color: C.ink });
  txt(s, "Extrait à chaque événement, dans un ordre canonique vérifié au chargement des modèles", {
    x: M + 0.25, y: 1.96, w: 5.55, h: 0.3, fontSize: 10.5, color: C.muted });

  const groups = [
    [C.teal,  "6", "Mouvement", "vitesse, accélération, virage, écart, distance, immobilité"],
    [C.mint,  "6", "Santé",     "batterie, delta, température, CPU, statuts sain et SDR"],
    [C.amber, "3", "Spatial",   "position présente, zone autorisée, zone interdite"],
    [C.navy3, "5", "Contexte",  "moyenne et écart-type glissants, z-score, heure cyclique"],
  ];
  groups.forEach((g, i) => {
    const y = 2.36 + i * 0.44;
    badge(s, M + 0.25, y + 0.03, 0.32, g[0], g[1], 10);
    txt(s, g[2], { x: M + 0.68, y, w: 1.15, h: 0.38, valign: "middle",
      fontSize: 11.5, bold: true, color: C.ink });
    txt(s, g[3], { x: M + 1.85, y, w: 3.95, h: 0.38, valign: "middle",
      fontSize: 10, color: C.muted });
  });

  // Welford
  card(s, M, 4.32, 6.05, 2.10, C.tealLt);
  txt(s, "Profil comportemental — algorithme de Welford", {
    x: M + 0.25, y: 4.44, w: 5.55, h: 0.3, fontSize: 14, bold: true, color: C.teal });
  txt(s, "Moyenne et écart-type mis à jour en ligne sur 9 caractéristiques, en mémoire constante :\nun profil couvrant des millions d'événements tient en quelques centaines d'octets.", {
    x: M + 0.25, y: 4.76, w: 5.55, h: 0.62, fontSize: 11, color: C.ink });

  const wf = [
    ["Mémoire", "O(1) par caractéristique"],
    ["Persistance", "{ n, moyenne, M₂ } en base"],
    ["Maturité", "≥ 30 événements avant usage"],
  ];
  wf.forEach((w2, i) => {
    const x = M + 0.25 + i * 1.88;
    s.addShape(pres.ShapeType.roundRect, { x, y: 5.44, w: 1.76, h: 0.80, rectRadius: 0.08,
      fill: { color: C.white }, line: { color: C.white } });
    txt(s, w2[0], { x: x + 0.10, y: 5.54, w: 1.56, h: 0.26, align: "center",
      fontSize: 10, bold: true, color: C.teal });
    txt(s, w2[1], { x: x + 0.10, y: 5.80, w: 1.56, h: 0.40, align: "center",
      fontSize: 9.5, color: C.muted });
  });

  // Vues dérivées + capture timeline
  txt(s, "Vues dérivées par appareil", {
    x: M + 6.40, y: 1.56, w: 5.7, h: 0.3, fontSize: 14, bold: true, color: C.ink });

  const vues = [
    ["Chronologie", "Télémétrie, anomalies, transitions de santé et de niveau de risque fusionnées."],
    ["Trajectoire", "Segments de déplacement ; un silence > 180 s coupe le segment plutôt que d'interpoler."],
  ];
  vues.forEach((v, i) => {
    const y = 1.98 + i * 0.86;
    card(s, M + 6.40, y, 5.68, 0.74, C.surf);
    txt(s, v[0], { x: M + 6.62, y: y + 0.06, w: 5.2, h: 0.26, fontSize: 12, bold: true, color: C.ink });
    txt(s, v[1], { x: M + 6.62, y: y + 0.32, w: 5.2, h: 0.38, fontSize: 10.5, color: C.muted });
  });

  s.addImage({ path: img("application/demo-timeline.png"), x: M + 6.40, y: 3.80, w: 5.68, h: 2.13 });
  txt(s, "Chronologie réelle d'un appareil : montée du niveau de risque après entrée en zone interdite (données simulées).", {
    x: M + 6.40, y: 5.98, w: 5.68, h: 0.4, fontSize: 9.5, color: C.muted, italic: true });

  s.addNotes(
`La plateforme analytique transforme chaque événement brut en connaissance.

Premier étage : l'extraction d'un vecteur de vingt caractéristiques numériques, regroupées en quatre familles — mouvement, santé de l'appareil, spatial, et contexte comportemental. L'ordre de ce vecteur est canonique : il est vérifié au chargement de tout modèle, ce qui empêche un décalage entre l'entraînement et l'inférence.

Deuxième étage : le profil comportemental. J'utilise l'algorithme de Welford, qui met à jour moyenne et écart-type en ligne, en mémoire constante. C'est ce qui permet de tenir des milliers d'appareils : un profil couvrant des millions d'événements pèse quelques centaines d'octets, et il est restauré au redémarrage.

Point important : les écarts ne sont exploités qu'à partir de trente événements, pour éviter de juger un appareil sur trop peu d'historique.

À droite, une chronologie réelle produite par le système — je précise que les données de position sont ici simulées.

TRANSITION : Ces trois signaux convergent vers un score unique.

[Durée : 1 min 45]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 13 — Risk Score
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "05", "Risk Score : 0 – 100", "Un indicateur unique, toujours décomposable en ses causes");

  // Formule
  card(s, M, 1.50, CW, 0.66, C.navy);
  txt(s, "risque  =  min ( 100 ,   composante Règles  +  composante ML  +  composante Profil )", {
    x: M, y: 1.50, w: CW, h: 0.66, align: "center", valign: "middle",
    fontFace: HEAD, fontSize: 17, bold: true, color: C.white });

  // 3 composantes
  const comp = [
    [C.teal, "RÈGLES", "Poids par gravité", "6  ·  14  ·  28  ·  45",
      "bas · moyen · haut · critique, décrus dans le temps"],
    [C.mint, "MACHINE LEARNING", "Plafonné à", "30 points",
      "le ML ne peut jamais dominer le socle déterministe"],
    [C.amber, "PROFIL", "Plafonné à", "20 points",
      "moyenne des 3 écarts dominants, saturée à |z| = 6"],
  ];
  comp.forEach((c, i) => {
    const x = M + i * (3.98 + 0.28);
    card(s, x, 2.34, 3.98, 1.78, C.surf);
    txt(s, c[1], { x: x + 0.22, y: 2.46, w: 3.54, h: 0.26, fontSize: 11, bold: true, color: c[0], charSpacing: 0.6 });
    txt(s, c[2], { x: x + 0.22, y: 2.74, w: 3.54, h: 0.24, fontSize: 10, color: C.muted });
    txt(s, c[3], { x: x + 0.22, y: 2.96, w: 3.54, h: 0.46, fontFace: HEAD, fontSize: 20, bold: true, color: C.ink });
    txt(s, c[4], { x: x + 0.22, y: 3.44, w: 3.54, h: 0.56, fontSize: 10.5, color: C.muted });
  });

  // Échelle de niveaux
  txt(s, "Quatre niveaux d'alerte", {
    x: M, y: 4.32, w: 5, h: 0.28, fontSize: 13, bold: true, color: C.ink });
  const lv = [
    [C.mint,  "normal",   "0 – 29",  2.00],
    ["C9A227","elevated", "30 – 59", 1.42],
    [C.amber, "high",     "60 – 84", 1.28],
    [C.red,   "critical", "85 – 100",1.28],
  ];
  let lx = M;
  lv.forEach((l) => {
    s.addShape(pres.ShapeType.roundRect, { x: lx, y: 4.68, w: l[3], h: 0.62, rectRadius: 0.08,
      fill: { color: l[0] }, line: { color: l[0] } });
    txt(s, l[1], { x: lx, y: 4.72, w: l[3], h: 0.28, align: "center", fontSize: 11.5, bold: true, color: C.white });
    txt(s, l[2], { x: lx, y: 4.98, w: l[3], h: 0.26, align: "center", fontSize: 10, color: "FFFFFF" });
    lx += l[3] + 0.08;
  });

  // Deux propriétés clés
  const props = [
    ["Décroissance temporelle", "Le poids d'une anomalie est divisé par 2 toutes les 10 min ; au-delà d'une heure elle disparaît : le score s'auto-guérit."],
    ["Anti double comptage", "Une anomalie ML alimente la composante ML, jamais celle des règles ; score continu et anomalie sont combinés par un maximum."],
  ];
  props.forEach((p, i) => {
    const y = 5.52 + i * 0.76;
    card(s, M, y, 6.02, 0.66, i === 1 ? C.amberLt : C.surf);
    txt(s, p[0], { x: M + 0.20, y, w: 1.78, h: 0.66, valign: "middle", fontSize: 10.5, bold: true, color: C.ink });
    txt(s, p[1], { x: M + 2.02, y, w: 3.84, h: 0.66, valign: "middle", fontSize: 9.5, color: C.muted });
  });

  // Graphique de décroissance (natif)
  s.addChart(pres.ChartType.line, [
    { name: "critical (45)", labels: ["0", "10", "20", "30", "40", "50", "60"],
      values: [45, 22.5, 11.3, 5.6, 2.8, 1.4, 0.7] },
    { name: "high (28)", labels: ["0", "10", "20", "30", "40", "50", "60"],
      values: [28, 14, 7, 3.5, 1.8, 0.9, 0.4] },
    { name: "medium (14)", labels: ["0", "10", "20", "30", "40", "50", "60"],
      values: [14, 7, 3.5, 1.8, 0.9, 0.4, 0.2] },
  ], {
    x: M + 6.86, y: 4.32, w: 5.22, h: 2.30,
    showTitle: true, title: "Décroissance du poids (demi-vie 10 min)", titleFontSize: 11,
    titleColor: C.ink, titleFontFace: BODY,
    chartColors: [C.red, C.amber, C.teal],
    lineSize: 2, lineSmooth: true,
    showLegend: true, legendPos: "b", legendFontSize: 9, legendColor: C.muted,
    catAxisLabelColor: C.muted, catAxisLabelFontSize: 9,
    valAxisLabelColor: C.muted, valAxisLabelFontSize: 9,
    valGridLine: { color: C.line, size: 1 },
    catGridLine: { style: "none" },
    valAxisTitle: "", catAxisTitle: "minutes", catAxisTitleFontSize: 9, showCatAxisTitle: true,
    catAxisTitleColor: C.muted,
  });

  s.addNotes(
`Le score de risque agrège trois composantes en une seule valeur entre 0 et 100.

La composante règles additionne des poids fonction de la gravité : 6 pour une anomalie basse, jusqu'à 45 pour une critique.

La composante machine learning est plafonnée à 30 points, et celle du profil à 20. Ce plafonnement est un choix de conception : le machine learning ne peut jamais dominer le socle déterministe.

Deux propriétés méritent l'attention.

D'abord la décroissance temporelle, illustrée par le graphique : le poids d'une anomalie est divisé par deux toutes les dix minutes. Au bout d'une heure, elle est retirée. Autrement dit, un appareil qui redevient normal voit son score redescendre tout seul.

Ensuite la prévention du double comptage. Une anomalie détectée par un modèle pourrait être comptée deux fois — comme anomalie et comme score continu. J'ai résolu cela en routant les détections ML exclusivement vers leur composante, et en les combinant par un maximum plutôt qu'une somme. Cette propriété est verrouillée par un test de non-régression.

TRANSITION : Voyons justement ces modèles.

[Durée : 2 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 14 — Machine Learning
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "05", "Machine Learning", "Quatre modèles de détection de nouveauté, en apprentissage non supervisé");

  const models = [
    [C.teal,  "Isolation Forest", "200 arbres",
      "Isole les points par partitions aléatoires : une anomalie s'isole en peu de coupes."],
    [C.mint,  "Local Outlier Factor", "20 voisins",
      "Compare la densité locale d'un point à celle de ses voisins."],
    [C.amber, "One-Class SVM", "noyau RBF, ν = 0,05",
      "Apprend une frontière englobant le support de la distribution normale."],
    [C.navy3, "Auto-encodeur", "20 → 16 → 8 → 16 → 20",
      "Reconstruit l'entrée normale ; l'erreur de reconstruction fait office de score."],
  ];
  models.forEach((m, i) => {
    const x = M + i * (2.98 + 0.24);
    card(s, x, 1.52, 2.98, 2.30, C.surf);
    badge(s, x + 0.22, 1.72, 0.42, m[0], String(i + 1), 12);
    txt(s, m[1], { x: x + 0.20, y: 2.26, w: 2.58, h: 0.52, fontSize: 12.5, bold: true, color: C.ink });
    txt(s, m[2], { x: x + 0.20, y: 2.76, w: 2.58, h: 0.26, fontSize: 9.5, color: m[0], bold: true, fontFace: "Consolas" });
    txt(s, m[3], { x: x + 0.20, y: 3.04, w: 2.58, h: 0.70, fontSize: 10.5, color: C.muted });
  });

  // Chaîne d'entraînement
  txt(s, "De l'entraînement à la mise en service", {
    x: M, y: 4.02, w: 6, h: 0.3, fontSize: 14, bold: true, color: C.ink });

  const pipe = [
    ["Jeu de données", "CSV : contexte + 20 features + étiquettes"],
    ["Régime une-classe", "seules les lignes sans règle déclenchée"],
    ["Entraînement", "StandardScaler + estimateur"],
    ["Calibration", "fonction de répartition empirique"],
    ["Mise en service", "montage d'un répertoire de modèles"],
  ];
  pipe.forEach((p, i) => {
    const x = M + i * (2.32 + 0.14);
    card(s, x, 4.44, 2.32, 1.06, C.surf);
    txt(s, p[0], { x: x + 0.14, y: 4.56, w: 2.04, h: 0.30, fontSize: 11, bold: true, color: C.teal });
    txt(s, p[1], { x: x + 0.14, y: 4.86, w: 2.04, h: 0.54, fontSize: 9.5, color: C.muted });
    if (i < pipe.length - 1) arrowR(s, x + 2.33, 4.90, 0.12, C.muted2);
  });

  // Encadré calibration + honnêteté
  card(s, M, 5.68, 6.05, 1.02, C.tealLt);
  txt(s, "Calibration : pourquoi ?", { x: M + 0.22, y: 5.78, w: 5.6, h: 0.26,
    fontSize: 11.5, bold: true, color: C.teal });
  txt(s, "Les scores bruts des quatre familles ne sont pas comparables. Chacun est converti en rang empirique : un score de 0,97 signifie « plus anormal que 97 % des données d'entraînement ».", {
    x: M + 0.22, y: 6.04, w: 5.6, h: 0.58, fontSize: 10, color: C.ink });

  card(s, M + 6.28, 5.68, 5.80, 1.02, C.amberLt);
  txt(s, "Portée des résultats — à dire honnêtement", { x: M + 6.50, y: 5.78, w: 5.4, h: 0.26,
    fontSize: 11.5, bold: true, color: C.amber });
  txt(s, "Les étiquettes sont dérivées des règles et les positions sont simulées : les métriques obtenues sont des contrôles de cohérence, pas des performances terrain.", {
    x: M + 6.50, y: 6.04, w: 5.4, h: 0.58, fontSize: 10, color: C.ink });

  s.addNotes(
`J'ai implémenté quatre modèles de détection de nouveauté, tous issus de scikit-learn : Isolation Forest, Local Outlier Factor, One-Class SVM et un auto-encodeur.

Le régime est non supervisé, plus précisément une-classe : on n'apprend que sur le comportement normal, et tout ce qui s'en écarte est signalé. C'est un choix imposé par le contexte — nous n'avons pas de base de fraudes étiquetées.

Un point technique dont je suis satisfait : la calibration. Les scores bruts de ces quatre familles vivent sur des échelles totalement différentes, donc incomparables. Je les convertis en rang empirique par rapport aux données d'entraînement. Un score de 0,97 veut alors dire « plus anormal que 97 % de ce que le modèle a vu », quel que soit le modèle. C'est ce qui permet de les fusionner dans le score de risque.

Enfin, je tiens à être clair sur la portée : les étiquettes viennent des règles et les données de position sont simulées. Les métriques que j'obtiens sont des contrôles de cohérence, pas des performances mesurées sur le terrain. Je ne revendique aucun pourcentage de précision.

TRANSITION : Reste la question la plus importante pour un jury institutionnel : pourquoi cette alerte ?

[Durée : 2 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 15 — Explicabilité (XAI)
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "05", "Explicabilité des alertes", "« Pourquoi cette anomalie a-t-elle été générée ? »");

  // Capture réelle XAI
  s.addImage({ path: img("application/demo-xai.png"), x: M, y: 1.52, w: 5.45, h: 4.55 });
  txt(s, "Explication réelle produite par le système, dépliée au clic sur une anomalie.", {
    x: M, y: 6.12, w: 5.45, h: 0.3, fontSize: 9.5, color: C.muted, italic: true });

  // Sources d'évidence
  txt(s, "Deux sources d'évidence combinées", {
    x: M + 5.85, y: 1.56, w: 6.2, h: 0.3, fontSize: 15, bold: true, color: C.ink });

  const ev = [
    [C.teal, "Évidence de la règle", "poids 1,0 et 0,7",
      "Le message de l'anomalie et chacun de ses détails chiffrés : seuil franchi, valeur mesurée."],
    [C.mint, "Évidence du profil", "poids selon |z|",
      "Chaque écart significatif à l'habitude de l'appareil, verbalisé en français."],
  ];
  ev.forEach((e, i) => {
    const y = 2.00 + i * 1.30;
    card(s, M + 5.85, y, 6.22, 1.16, C.surf);
    badge(s, M + 6.07, y + 0.22, 0.44, e[0], String(i + 1), 12);
    txt(s, e[1], { x: M + 6.63, y: y + 0.14, w: 3.3, h: 0.28, fontSize: 12.5, bold: true, color: C.ink });
    txt(s, e[2], { x: M + 9.95, y: y + 0.14, w: 2.0, h: 0.28, align: "right", fontSize: 10, color: e[0], bold: true });
    txt(s, e[3], { x: M + 6.63, y: y + 0.46, w: 5.3, h: 0.58, fontSize: 10.5, color: C.muted });
  });

  // Exemple concret
  card(s, M + 5.85, 4.62, 6.22, 1.00, C.tealLt);
  txt(s, "Exemple verbalisé", { x: M + 6.07, y: 4.72, w: 5.8, h: 0.26, fontSize: 11, bold: true, color: C.teal });
  txt(s, "« Vitesse 2,57 m/s inhabituelle pour cet appareil (baseline 0,44 ± 0,10 m/s, z = 20,7) »", {
    x: M + 6.07, y: 4.98, w: 5.78, h: 0.54, fontSize: 11, italic: true, color: C.ink });

  // Avertissement SHAP/LIME
  card(s, M + 5.85, 5.78, 6.22, 0.86, C.amberLt);
  txt(s, "À ne pas confondre : SHAP et LIME ne sont pas implémentés — ils figurent dans les perspectives. L'attribution mesure ici les écarts au profil, pas la contribution au score du modèle.", {
    x: M + 6.07, y: 5.78, w: 5.78, h: 0.86, valign: "middle", fontSize: 10, color: C.ink });

  s.addNotes(
`Voici, à gauche, une explication réelle produite par le système.

Quand une anomalie est détectée, le moteur lui attache des facteurs explicatifs, issus de deux sources.

La première, c'est l'évidence de la règle : le message et les détails chiffrés — le seuil franchi et la valeur mesurée.

La seconde, c'est l'évidence du profil : chaque écart significatif à l'habitude de l'appareil, pondéré par l'ampleur de cet écart et verbalisé en français. Par exemple : « vitesse 2,57 mètres par seconde, inhabituelle pour cet appareil, dont la baseline est 0,44 plus ou moins 0,10 ».

Ce résumé est ensuite publié avec l'anomalie, donc visible directement dans le tableau de bord.

Je souhaite être précis sur un point, car c'est une question classique : je n'ai pas implémenté SHAP ni LIME. Mon attribution mesure l'écart au profil de l'appareil, pas la contribution de chaque caractéristique au score du modèle. SHAP et LIME figurent dans mes perspectives.

TRANSITION : Voyons comment cette alerte parvient au superviseur.

[Durée : 1 min 30]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 16 — Intégration et temps réel
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "06", "Intégration et temps réel", "Le chemin d'une télémétrie jusqu'à l'alerte du superviseur");

  const rt = [
    [C.navy3, "Dispositif",  "POST heartbeat"],
    [C.navy3, "API",         "validation, 202"],
    [C.teal,  "MongoDB",     "persistance"],
    [C.teal,  "Worker",      "toutes les 30 s"],
    [C.teal,  "Moteur",      "règles + ML"],
    [C.amber, "Redis",       "Pub/Sub"],
    [C.amber, "WebSocket",   "fan-out ciblé"],
    [C.mint,  "Dashboard",   "alerte affichée"],
  ];
  const rw = 1.38, rg = 0.16;
  rt.forEach((r, i) => {
    const x = M + i * (rw + rg);
    card(s, x, 1.62, rw, 1.54, C.surf);
    badge(s, x + (rw - 0.42) / 2, 1.82, 0.42, r[0], String(i + 1), 11);
    txt(s, r[1], { x: x + 0.06, y: 2.34, w: rw - 0.12, h: 0.36, align: "center",
      fontSize: 11, bold: true, color: C.ink });
    txt(s, r[2], { x: x + 0.06, y: 2.70, w: rw - 0.12, h: 0.36, align: "center",
      fontSize: 9, color: C.muted });
    if (i < rt.length - 1) arrowR(s, x + rw + 0.01, 2.30, rg - 0.02, C.muted2);
  });

  // Canaux et événements
  txt(s, "Canaux Redis et événements diffusés", {
    x: M, y: 3.42, w: 6, h: 0.3, fontSize: 14, bold: true, color: C.ink });

  const ch = [
    ["devices:{client}", "device.online · device.offline · device.anomaly"],
    ["analyses:{client}:{unité}", "analysis.new"],
    ["sessions:{client}", "session.update"],
    ["notifications:{client}:{user}", "notification.new"],
  ];
  ch.forEach((c, i) => {
    const y = 3.86 + i * 0.58;
    card(s, M, y, 6.05, 0.48, i === 0 ? C.tealLt : C.surf);
    txt(s, c[0], { x: M + 0.18, y, w: 2.55, h: 0.48, valign: "middle",
      fontSize: 9.5, bold: true, color: i === 0 ? C.teal : C.ink, fontFace: "Consolas" });
    txt(s, c[1], { x: M + 2.78, y, w: 3.15, h: 0.48, valign: "middle",
      fontSize: 9.5, color: C.muted, fontFace: "Consolas" });
  });

  // Choix de conception
  txt(s, "Choix de conception", {
    x: M + 6.40, y: 3.42, w: 5.7, h: 0.3, fontSize: 14, bold: true, color: C.ink });

  const dc = [
    ["Réutilisation du canal existant",
      "L'anomalie emprunte le canal des appareils : elle hérite du cloisonnement par client et par périmètre, sans code supplémentaire."],
    ["Un abonnement par serveur",
      "Chaque serveur WebSocket s'abonne une seule fois et distribue localement aux connexions éligibles."],
    ["Explication embarquée",
      "Le résumé explicatif voyage avec l'anomalie : le superviseur voit la cause en même temps que l'alerte."],
  ];
  dc.forEach((d, i) => {
    const y = 3.86 + i * 0.90;
    card(s, M + 6.40, y, 5.68, 0.78, C.surf);
    txt(s, d[0], { x: M + 6.62, y: y + 0.06, w: 5.2, h: 0.26, fontSize: 11.5, bold: true, color: C.teal });
    txt(s, d[1], { x: M + 6.62, y: y + 0.32, w: 5.2, h: 0.42, fontSize: 10, color: C.muted });
  });

  foot(s, "Chaque connexion est authentifiée par jeton ; un message n'est délivré qu'aux superviseurs dont le périmètre contient l'unité concernée.");

  s.addNotes(
`Voici le chemin complet d'une télémétrie.

Le dispositif envoie un heartbeat, l'API le valide et répond immédiatement, la donnée est stockée. Toutes les trente secondes, le worker consomme les nouveaux événements, applique le moteur, calcule le risque, puis publie l'anomalie sur Redis. Le serveur WebSocket la distribue, et le superviseur la voit apparaître dans son tableau de bord.

Un choix de conception dont je suis particulièrement satisfait : j'ai fait passer les anomalies par le canal Redis déjà utilisé pour les appareils. Résultat, elles héritent automatiquement du cloisonnement par client et par périmètre organisationnel, sans que j'aie eu à réécrire la logique de filtrage.

Et l'explication voyage avec l'anomalie : le superviseur reçoit la cause en même temps que l'alerte.

TRANSITION : Passons à la démonstration du système en fonctionnement.

[Durée : 1 min 15]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 17 — Démonstration
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "06", "Démonstration — T3-Shield", "Captures réelles du système en fonctionnement");

  // Dashboard production
  s.addImage({ path: img("slides/prod-dashboard-top.png"), x: M, y: 1.50, w: 7.35, h: 4.74 });
  card(s, M, 6.30, 7.35, 0.62, C.tealLt);
  txt(s, "Tableau de bord superviseur — indicateurs, état du parc, anomalies détectées, risques et flux temps réel.", {
    x: M + 0.20, y: 6.30, w: 6.95, h: 0.62, valign: "middle", fontSize: 10.5, color: C.ink });

  // Panneau de droite : points à regarder
  txt(s, "À observer", {
    x: M + 7.70, y: 1.52, w: 4.4, h: 0.3, fontSize: 14, bold: true, color: C.ink });

  const obs = [
    [C.red,   "Risque max : 100", "L'appareil entré en zone interdite atteint le niveau critique."],
    [C.amber, "Appareil en défaut", "Capteur signalé à 88 °C par la règle SENSOR_FAULT."],
    [C.teal,  "156 anomalies", "Détectées par le moteur sur la session de démonstration."],
    [C.mint,  "Flux temps réel", "Les événements WebSocket arrivent en direct."],
  ];
  obs.forEach((o, i) => {
    const y = 1.94 + i * 0.80;
    card(s, M + 7.70, y, 4.38, 0.68, C.surf);
    badge(s, M + 7.88, y + 0.17, 0.34, o[0], "", 9);
    txt(s, o[1], { x: M + 8.32, y: y + 0.04, w: 3.6, h: 0.26, fontSize: 11, bold: true, color: C.ink });
    txt(s, o[2], { x: M + 8.32, y: y + 0.30, w: 3.6, h: 0.34, fontSize: 9.5, color: C.muted });
  });

  // Vignette plan de salle
  s.addImage({ path: img("application/demo-plan-salle.png"), x: M + 7.70, y: 5.22, w: 4.38, h: 2.57 * 0.5 * 2 * 0.5 });
  txt(s, "Plan de salle : zones autorisée / interdite et trajectoires (données simulées).", {
    x: M + 7.70, y: 6.52, w: 4.38, h: 0.4, fontSize: 9, color: C.muted, italic: true });

  s.addNotes(
`Voici le système en fonctionnement. Ces captures sont réelles : elles proviennent de la plateforme complète lancée en local — MongoDB, Redis, les trois services et le worker — alimentée par le simulateur de trafic et par des scénarios rejoués à travers l'API réelle.

À gauche, le tableau de bord du superviseur. Ce que je vous invite à regarder : en haut à droite, le risque maximal est à 100, en niveau critique — c'est l'appareil entré en zone interdite. Dans la liste des appareils, un dispositif apparaît en défaut avec une température de 88 degrés, détecté par la règle capteur défaillant. Et en bas à droite, le flux WebSocket qui défile en direct.

En bas à droite de la slide, le plan de salle de l'environnement de démonstration, avec la zone autorisée en vert et la zone interdite en rouge — je rappelle que les positions sont ici simulées.

Si vous le souhaitez, je peux faire une démonstration en direct après la présentation.

TRANSITION : Passons maintenant à la validation chiffrée.

[Durée : 2 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 18 — Tests et résultats
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "07", "Tests et résultats", "Chaque comportement promis est verrouillé par un test");

  // Grandes cartes de chiffres
  const stats = [
    [C.teal,  "13", "RÈGLES",    "en 5 familles"],
    [C.mint,  "20", "FEATURES",  "par événement"],
    [C.amber, "14", "SCÉNARIOS", "étiquetés"],
    [C.navy3, "60", "TESTS",     "automatisés"],
  ];
  stats.forEach((st, i) => {
    const x = M + i * (2.95 + 0.25);
    card(s, x, 1.52, 2.95, 1.70, C.surf);
    txt(s, st[1], { x, y: 1.66, w: 2.95, h: 0.80, align: "center",
      fontFace: HEAD, fontSize: 48, bold: true, color: st[0] });
    txt(s, st[2], { x, y: 2.46, w: 2.95, h: 0.30, align: "center",
      fontSize: 13, bold: true, color: C.ink, charSpacing: 1 });
    txt(s, st[3], { x, y: 2.76, w: 2.95, h: 0.28, align: "center",
      fontSize: 10.5, color: C.muted });
  });

  // Résultats de validation
  txt(s, "Résultats de validation", {
    x: M, y: 3.42, w: 6, h: 0.3, fontSize: 14, bold: true, color: C.ink });

  const res = [
    ["Suite de tests", "60 / 60 réussis en 15,8 s", "exécutée avec les services démarrés"],
    ["Test bout-en-bout", "19 / 19 étapes réussies", "authentification, ingestion, WebSocket, risque"],
    ["Scénarios-contrats", "14 / 14 PASS", "chaque scénario déclenche exactement ses règles"],
    ["Rejeu via l'API réelle", "PASS", "batterie faible et capteur défaillant, de bout en bout"],
  ];
  res.forEach((r, i) => {
    const y = 3.86 + i * 0.66;
    card(s, M, y, 7.35, 0.56, C.mintLt);
    badge(s, M + 0.18, y + 0.12, 0.32, C.mint, "✓", 10);
    txt(s, r[0], { x: M + 0.62, y, w: 2.05, h: 0.56, valign: "middle", fontSize: 11.5, bold: true, color: C.ink });
    txt(s, r[1], { x: M + 2.70, y, w: 1.95, h: 0.56, valign: "middle", fontSize: 11.5, bold: true, color: C.mint });
    txt(s, r[2], { x: M + 4.70, y, w: 2.50, h: 0.56, valign: "middle", fontSize: 9.5, color: C.muted });
  });

  // Capture scénarios + note
  s.addImage({ path: img("application/demo-resultats-scenarios.png"), x: M + 7.70, y: 3.72, w: 4.38, h: 0.70 });
  card(s, M + 7.70, 4.58, 4.38, 1.94, C.surf);
  txt(s, "Le contrat des scénarios", { x: M + 7.92, y: 4.70, w: 3.95, h: 0.28,
    fontSize: 12, bold: true, color: C.ink });
  txt(s, "Chacun des 14 scénarios doit déclencher exactement l'ensemble de règles attendu — ni plus, ni moins. Le scénario « patrouille normale » ne doit déclencher aucune règle : c'est mon contrôle du taux de faux positifs.\n\nToute modification de seuil qui casse ce contrat fait échouer la suite avant d'atteindre la production.", {
    x: M + 7.92, y: 5.00, w: 3.95, h: 1.42, fontSize: 10, color: C.muted });

  card(s, M, 6.52, 7.35, 0.50, C.amberLt);
  txt(s, "Aucun pourcentage de précision « terrain » n'est revendiqué : les données de position restent simulées.", {
    x: M + 0.20, y: 6.52, w: 6.95, h: 0.50, valign: "middle", fontSize: 10, color: C.ink });

  s.addNotes(
`Quelques chiffres clés : treize règles, vingt caractéristiques, quatorze scénarios étiquetés, soixante tests automatisés.

Les résultats de validation. La suite complète passe à soixante sur soixante, en un peu moins de seize secondes. Le test d'intégration bout-en-bout valide dix-neuf étapes contre les services réels — authentification, ingestion, réception WebSocket, calcul du risque.

Le plus important, à mes yeux, ce sont les quatorze scénarios-contrats. Chacun doit déclencher exactement les règles attendues, ni plus ni moins. Et le scénario « patrouille normale » ne doit en déclencher aucune : c'est mon garde-fou contre les faux positifs. Si je modifie un seuil et que je casse un contrat, la suite échoue avant que le code n'atteigne la production.

Enfin, deux scénarios ont été rejoués à travers l'API d'ingestion réelle, jusqu'au tableau de bord : batterie faible et capteur défaillant, tous deux validés.

Je précise que je ne revendique aucun pourcentage de précision terrain, puisque les données de position restent simulées.

TRANSITION : Ce qui m'amène naturellement aux difficultés et aux limites.

[Durée : 1 min 30]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 19 — Difficultés, limites, perspectives
// ══════════════════════════════════════════════════════════════
{
  const s = lightSlide();
  head(s, "08", "Difficultés, limites et perspectives", "Ce que j'ai résolu, ce qui reste ouvert, et la suite");

  const cols = [
    [C.amber, C.amberLt, "DIFFICULTÉS RÉSOLUES", [
      ["Faux positifs SHARP_TURN", "Un demi-tour normal déclenchait la règle → seuil de vitesse minimale 0,5 m/s et intervalle minimal de calcul."],
      ["Enveloppe ML trop étroite", "Le modèle signalait le trafic normal → diversification des données et seuil relevé à 0,995."],
      ["Double comptage règles + ML", "→ routage exclusif vers la composante ML et combinaison par maximum."],
      ["Reprise du traitement", "→ curseur durable fondé sur l'heure d'arrivée serveur, insensible aux dérives d'horloge."],
    ]],
    [C.red, C.redLt, "LIMITES ASSUMÉES", [
      ["Position non émise par le firmware", "6 règles spatiales restent dormantes ; les positions exercées sont simulées."],
      ["Étiquettes faibles", "Les modèles n'ont été entraînés que sur des données simulées, étiquetées par les règles."],
      ["Explicabilité agnostique", "L'attribution mesure l'écart au profil, pas la contribution au score du modèle."],
      ["Corrélation mono-appareil", "Pas encore de détection de cascades entre plusieurs dispositifs."],
    ]],
    [C.mint, C.mintLt, "PERSPECTIVES", [
      ["Données réelles", "Constituer un jeu réel dès l'activation du positionnement, avec étiquetage humain."],
      ["Localisation", "Filtrage de Kalman en amont des règles spatiales pour absorber le bruit de mesure."],
      ["Modèles séquentiels", "Auto-encodeur LSTM pour capturer les motifs temporels."],
      ["XAI et MLOps", "Attribution SHAP ou LIME, versionnage des modèles et détection de dérive."],
    ]],
  ];

  cols.forEach((c, i) => {
    const x = M + i * (3.96 + 0.26);
    card(s, x, 1.52, 3.96, 0.46, c[1]);
    txt(s, c[2], { x, y: 1.52, w: 3.96, h: 0.46, align: "center", valign: "middle",
      fontSize: 11, bold: true, color: c[0], charSpacing: 0.6 });

    c[3].forEach((item, j) => {
      const y = 2.10 + j * 1.18;
      card(s, x, y, 3.96, 1.06, C.surf);
      txt(s, item[0], { x: x + 0.20, y: y + 0.10, w: 3.56, h: 0.28, fontSize: 11.5, bold: true, color: C.ink });
      txt(s, item[1], { x: x + 0.20, y: y + 0.38, w: 3.56, h: 0.60, fontSize: 10, color: C.muted });
    });
  });

  foot(s, "Aucune perspective n'est présentée comme réalisée : Kalman, LSTM, SHAP/LIME et la boucle MLOps restent à construire.");

  s.addNotes(
`Trois colonnes : ce que j'ai résolu, ce qui reste limité, et ce qui viendra ensuite.

À gauche, les difficultés. La plus instructive : la règle du virage brusque. Une patrouille normale, qui fait demi-tour au bout d'un couloir, déclenchait un virage de 180 degrés — donc une fausse alerte sur un comportement parfaitement normal. J'ai ajouté un seuil de vitesse minimale : sous 0,5 mètre par seconde, les changements de cap sont ignorés. Cela règle aussi le bruit d'orientation à l'arrêt.

Au centre, les limites, que j'assume. La principale : le firmware n'envoie pas encore la position continue. Six règles sont donc écrites et testées, mais dormantes. Et les modèles n'ont vu que des données simulées.

À droite, les perspectives. La clé de voûte, c'est la collecte de données réelles : elle permettra de recalibrer les seuils et d'entraîner les modèles sur le comportement effectif du parc. Viennent ensuite le filtrage de Kalman pour la localisation, un auto-encodeur LSTM pour les motifs temporels, et SHAP ou LIME pour une explicabilité fidèle au modèle.

Je précise que rien de cette colonne n'est implémenté aujourd'hui.

TRANSITION : Pour conclure.

[Durée : 1 min 30]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 20 — Conclusion
// ══════════════════════════════════════════════════════════════
{
  const s = darkSlide();
  s.addShape(pres.ShapeType.ellipse, {
    x: -1.6, y: 4.4, w: 5.4, h: 5.4, fill: { color: C.teal, transparency: 90 }, line: { color: C.navy } });

  badge(s, M, 0.52, 0.62, C.teal, "08", 18);
  txt(s, "Conclusion", {
    x: M + 0.85, y: 0.48, w: 8, h: 0.5, fontFace: HEAD, fontSize: 30, bold: true, color: C.white, valign: "middle" });
  s.addShape(pres.ShapeType.roundRect, {
    x: W - M - 1.05, y: 0.56, w: 1.05, h: 0.36, rectRadius: 0.18,
    fill: { color: C.navy2 }, line: { color: C.navy3, width: 1 }, hyperlink: { slide: 2 } });
  txt(s, "Plan", { x: W - M - 1.05, y: 0.56, w: 1.05, h: 0.36, align: "center", valign: "middle",
    fontSize: 11, bold: true, color: "9FD4E8", hyperlink: { slide: 2 } });

  const qa = [
    ["Quel était le problème ?",
      "Une plateforme qui collectait et diffusait la télémétrie de milliers de dispositifs, mais ne l'interprétait pas : aucune détection automatique, aucune mémoire du comportement, aucune hiérarchisation du risque."],
    ["Qu'ai-je développé ?",
      "Un moteur de 13 règles en architecture hexagonale, une plateforme analytique de 20 caractéristiques avec profils comportementaux, un score de risque 0–100 décomposable, 4 modèles de détection de nouveauté calibrés, et une explicabilité factuelle — le tout intégré au backend et diffusé en temps réel."],
    ["Quelle valeur apportée ?",
      "Le superviseur ne lit plus des événements bruts : il voit une liste d'appareils hiérarchisée par risque, avec pour chaque alerte la règle franchie et l'écart à l'habitude de l'appareil. Une décision peut être justifiée."],
  ];
  qa.forEach((q, i) => {
    const y = 1.36 + i * 1.42;
    card(s, M, y, CW, 1.26, C.navy2);
    badge(s, M + 0.28, y + 0.26, 0.48, C.teal, String(i + 1), 13);
    txt(s, q[0], { x: M + 0.92, y: y + 0.16, w: 3.6, h: 0.44, valign: "middle",
      fontSize: 15, bold: true, color: "9FD4E8" });
    txt(s, q[1], { x: M + 0.92, y: y + 0.56, w: 11.0, h: 0.62, fontSize: 11.5, color: "D5E0EA" });
  });

  card(s, M, 5.70, CW, 0.96, C.teal);
  txt(s, "« Une couche d'intelligence analytique qui transforme la télémétrie IoT en détection d'anomalies,\nanalyse comportementale et évaluation du risque — explicable et auditable. »", {
    x: M + 0.4, y: 5.70, w: CW - 0.8, h: 0.96, valign: "middle", align: "center",
    fontFace: HEAD, fontSize: 15, italic: true, bold: true, color: C.white });

  s.addNotes(
`Pour conclure, je réponds à trois questions.

Le problème : une plateforme qui transportait parfaitement la donnée mais ne l'interprétait pas.

Ce que j'ai développé : un moteur de treize règles sur une architecture hexagonale, une plateforme analytique avec profils comportementaux, un score de risque décomposable, quatre modèles de détection de nouveauté, et une explicabilité factuelle — le tout intégré au backend de production et diffusé en temps réel.

La valeur apportée : le superviseur ne lit plus une succession d'événements bruts. Il voit une liste d'appareils hiérarchisée par risque, et pour chaque alerte, la règle franchie et l'écart à l'habitude de l'appareil. Autrement dit, il peut justifier sa décision.

Sur le plan personnel, ce stage m'a appris à verrouiller chaque comportement par un test, et à documenter honnêtement la frontière entre ce qui est démontré et ce qui est encore simulé.

TRANSITION : Je vous remercie de votre attention et je suis à votre disposition pour vos questions.

[Durée : 1 min]`);
}

// ══════════════════════════════════════════════════════════════
// SLIDE 21 — Merci / Questions
// ══════════════════════════════════════════════════════════════
{
  const s = darkSlide();
  s.addShape(pres.ShapeType.ellipse, {
    x: 8.9, y: -2.2, w: 7.0, h: 7.0, fill: { color: C.teal, transparency: 88 }, line: { color: C.navy } });
  s.addShape(pres.ShapeType.ellipse, {
    x: 10.4, y: -0.8, w: 4.0, h: 4.0, fill: { color: C.mint, transparency: 90 }, line: { color: C.navy } });

  txt(s, "Merci pour votre attention", {
    x: M, y: 2.35, w: 9.4, h: 0.95, fontFace: HEAD, fontSize: 44, bold: true, color: C.white });
  txt(s, "Questions ?", {
    x: M, y: 3.35, w: 9.4, h: 0.7, fontFace: HEAD, fontSize: 30, color: "6FC3DF" });

  card(s, M, 4.62, 6.6, 1.34, C.navy2);
  txt(s, "Ayoub ZITOUNI", { x: M + 0.38, y: 4.82, w: 5.9, h: 0.36, fontSize: 19, bold: true, color: C.white });
  txt(s, "Stagiaire AI & Data — SensThings  ·  EMSI  ·  2025-2026", {
    x: M + 0.38, y: 5.20, w: 5.9, h: 0.5, fontSize: 12, color: "9FB3C4" });

  // Rappels de navigation
  const nav = [
    ["Architecture", 9], ["Les 13 règles", 11], ["Risk Score", 13], ["Démonstration", 17], ["Résultats", 18],
  ];
  txt(s, "Accès direct", { x: M + 7.15, y: 4.62, w: 4.9, h: 0.28, fontSize: 11, color: C.muted2 });
  nav.forEach((n, i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = M + 7.15 + col * 2.50, y = 4.94 + row * 0.46;
    s.addShape(pres.ShapeType.roundRect, { x, y, w: 2.34, h: 0.38, rectRadius: 0.19,
      fill: { color: C.navy2 }, line: { color: C.navy3, width: 1 }, hyperlink: { slide: n[1] } });
    txt(s, n[0], { x, y, w: 2.34, h: 0.38, align: "center", valign: "middle",
      fontSize: 10.5, bold: true, color: "9FD4E8", hyperlink: { slide: n[1] } });
  });

  s.addNotes(
`Merci pour votre attention. Je suis à votre disposition pour vos questions, et je peux également faire une démonstration en direct du système si vous le souhaitez.

Les boutons en bas à droite permettent de revenir directement aux slides les plus susceptibles d'être discutées : l'architecture, les règles, le score de risque, la démonstration et les résultats.

[Durée : reste du temps en questions]`);
}

// ─────────────────────────────────────────── Écriture
const out = path.resolve(__dirname, "T3-Shield_Soutenance_Ayoub_Zitouni.pptx");
pres.writeFile({ fileName: out }).then(() => console.log("OK →", out));
