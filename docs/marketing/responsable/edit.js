// Bird responsable (LinkedIn campaign): the edit of the five films. Shots on the soundtrack's grid, what each one
// shows of which capture, the camera, the words (French and English). Read by film.html (window.EDIT, with
// window.META = the captures' meta.json of the film's language) and by render.js (module.exports).
//
// The soundtrack (audio.py) is generated on a fixed grid of 120 BPM: a beat = 0.5 s, a bar = 2 s. Every cut is on a
// downbeat (a whole number of bars). Times in a shot's `map` and `cam` are seconds from the shot's start; `map` maps
// film time to capture time (seconds from the start of that scene's capture); `cam` is the part of the 1440 x 900
// capture to show (CSS px), eased from key to key, fitted to each format's window by film.html.
//
// One motif across the series: two lines. The DEMAND, a thin glowing azure line that rises; the RESOURCES, a calm
// cobalt band. The demand overtakes the resources, bends, settles under them and runs parallel: matching the need
// with the resources. No axis, no scale, no figure: an image, not data. Every film ends on the same end card.
(function (root) {
  const BAR = 2.0;
  const at = (bars) => bars * BAR;
  const T = (fr, en) => ({ fr, en });

  // capture time of a mark (seconds from the start of that scene's capture)
  const m = (scene, name, dt = 0) => {
    const meta = root.META && root.META[scene];
    if (!meta) return 0;
    const k = meta.marks[name];
    if (!k) throw new Error(`no mark ${scene}.${name}`);
    return k.t + dt;
  };
  const rect = (scene, name) => root.META && root.META[scene] && root.META[scene].marks[name] && root.META[scene].marks[name].rect;
  const banded = (k) => ({ ...k, band: true });
  const TOP = [455, 57, 796, 420]; // the top of a conversation: the request, Bird's header and live line

  // ------------------------------------------------------------------ the words used by several films
  const NOTE = {
    scripted: T("contenu d’exemple scripté", "scripted sample content"),
    fictional: T("pages et acteurs fictifs", "fictional pages and players"),
    hidden: T("valeurs de démonstration masquées", "demo values hidden"),
    values: T("valeurs masquées", "values hidden"),
    blurred: T("titres d’exemple floutés", "sample headlines blurred"),
    osm: T("données OpenStreetMap enregistrées", "recorded OpenStreetMap data"),
    beta: T("bêta · commande d’installation masquée", "beta · install command hidden"),
  };
  const PLACES = [
    ["laptop", T("Chez vous", "At home")],
    ["server", T("Votre serveur", "Your server")],
    ["sun", T("Solaire", "Solar")],
    ["hydro", T("Hydraulique", "Hydro")],
    ["wind", T("Éolien", "Wind")],
  ];

  // ------------------------------------------------------------------ the app scenes, as shots of any length
  // Each returns the shot's fields (map, cam, note, …) for a shot of `dur` seconds.
  const SC = {
    menu(dur) {
      const r = rect("menu", "open") || [624, 394, 336, 396];
      return {
        scene: "menu",
        // the menu opens, the pointer goes down the five birds, then rests on « Auto »
        map: [[0, m("menu", "open", -0.6)], [dur - 0.6, m("menu", "auto", 0.1)], [dur, m("menu", "auto", 0.6)]],
        cam: { all: [{ t: 0, r: [r[0] - 70, r[1] - 40, r[2] + 140, r[3] + 120] }] },
      };
    },
    colibri(dur) {
      // the request sent, the live line « Bird prend son vol en Colibri… »; cut before the answer's words
      return {
        scene: "colibri",
        map: [[0, m("colibri", "sent", 0.3)], [Math.min(0.7, dur * 0.3), m("colibri", "flying", 0.05)], [dur, m("colibri", "writing", -0.08)]],
        cam: { all: [banded({ t: 0, r: [455, 57, 796, 330] })] },
      };
    },
    hirondelle(dur) {
      const c = rect("hirondelle", "draft") || [500, 600, 706, 40];
      const k = dur / 4;
      return {
        scene: "hirondelle",
        note: NOTE.scripted,
        // the live line names the bird while Bird reasons, then the draft and « Rien n'a été envoyé »
        map: [[0, m("hirondelle", "sent", 0.3)], [0.35 * k, m("hirondelle", "flying", 0.1)], [1.7 * k, m("hirondelle", "done", -0.3)],
          [2.0 * k, m("hirondelle", "done", 0.3)], [dur, m("hirondelle", "draft", 0.9)]],
        cam: { all: [banded({ t: 0, r: [455, 57, 796, 330] }), banded({ t: 2.2 * k, r: [462, c[1] - 360, 782, 420], d: 0.5 * k })] },
      };
    },
    faucon(dur) {
      const h = rect("faucon", "checks") || [484, 190, 736, 300];
      const k = dur / 4;
      return {
        scene: "faucon",
        // « Bird a pris son vol en Faucon · Précis », then its checks, opened
        map: [[0, m("faucon", "sent", 0.3)], [0.5 * k, m("faucon", "flying", 0.2)], [1.4 * k, m("faucon", "done", 0.1)],
          [dur, m("faucon", "checks", 1.0)]],
        noPointer: dur < 3,
        cam: { all: [banded({ t: 0, r: [455, 57, 796, 330] }), banded({ t: 1.6 * k, r: [462, h[1] - 120, 780, Math.min(560, h[3] + 220)], d: 0.5 * k })] },
      };
    },
    agent(dur) {
      const b = rect("agent", "board") || [484, 260, 736, 500];
      return {
        scene: "agent",
        note: NOTE.fictional,
        noPointer: true,
        // the board while the team works (sped up), cut before it folds into its summary line (it states a duration)
        map: [[0, m("agent", "sent", 0.35)], [0.4, m("agent", "board")], [dur, m("agent", "folded", -0.3)]],
        cam: {
          all: [banded({ t: 0, r: [455, 57, 796, 520] }), banded({ t: 1.0, r: [455, b[1] - 10, 796, 600], d: 0.8 })],
          "9x16": [banded({ t: 0, r: [455, 57, 796, 520] }), { t: 1.0, r: [468, 120, 772, 780], d: 0.8 }],
        },
      };
    },
    receipt(dur) {
      const r = rect("fp", "receipt") || [485, 520, 736, 170];
      return {
        scene: "fp",
        note: NOTE.hidden,
        // the receipt under the answer, opened: every value blurred (capture.js)
        map: [[0, m("fp", "receipt", -1.5)], [dur, m("fp", "receipt", 1.3)]],
        cam: { all: [banded({ t: 0, r: [r[0] - 14, r[1] - 170, r[2] + 28, r[3] + 200] })] },
      };
    },
    page(dur) {
      return {
        scene: "fp",
        note: NOTE.hidden,
        // the Empreinte page: « Ce que vos réponses ont coûté, sans chiffre inventé. », its values blurred
        map: [[0, m("fp", "page", 0.25)], [dur, m("fp", "page", 0.25 + Math.min(dur, 2.4))]],
        cam: { all: [banded({ t: 0, r: [500, 80, 706, 480] })] },
        noPointer: true,
      };
    },
    table(dur) {
      const b = rect("fp", "tablebox") || [517, 200, 672, 900];
      const r = rect("fp", "table") || [517, 260, 672, 70];
      return {
        scene: "fp",
        note: NOTE.values,
        // the method table on its grid rows (RTE, Ember): the values blurred, the sources and licences legible
        map: [[0, m("fp", "table", -0.3)], [dur, m("fp", "table", 1.6)]],
        cam: { all: [banded({ t: 0, r: [b[0] - 10, r[1] - 150, b[2] + 20, 330] })] },
        noPointer: true,
      };
    },
    fr(dur) {
      const r = rect("fp", "fr") || [517, 400, 672, 100];
      return {
        scene: "fp",
        // « Conçu en France » in « Pourquoi les petits modèles sont l'avenir »
        map: [[0, m("fp", "fr", -0.2)], [dur, m("fp", "fr", 1.5)]],
        cam: { all: [banded({ t: 0, r: [r[0] - 12, r[1] - 40, r[2] + 24, r[3] + 80] })] },
        noPointer: true,
      };
    },
    local(dur) {
      const tl = rect("local", "tile") || [857, 194, 307, 108];
      const o = rect("local", "open") || [541, 324, 624, 392];
      const x0 = o[0] - 24, w0 = o[2] + 48;
      return {
        scene: "local",
        note: NOTE.beta,
        // the model settings: « Bird local · bêta », chosen; its panel: install in one command
        map: [[0, m("local", "tile", -0.3)], [dur, m("local", "open", Math.min(2.2, dur - 1.6))]],
        cam: { all: [{ t: 0, r: [x0, tl[1] - 120, w0, 300] }, { t: 1.9, r: [x0, tl[1] - 70, w0, o[1] + o[3] - tl[1] + 80], d: 0.9 }] },
      };
    },
    welcome(dur) {
      const r = rect("welcome", "dialog") || [432, 176, 576, 548];
      return {
        scene: "welcome",
        map: [[0, m("welcome", "dialog", 0)], [dur, m("welcome", "end", -0.2)]],
        cam: { all: [{ t: 0, r: [r[0] - 30, r[1] - 30, r[2] + 60, r[3] + 60] }] },
      };
    },
    plan(dur) {
      const d = rect("plan", "draft") || [36, 700, 706, 40];
      return {
        scene: "plan",
        note: NOTE.scripted,
        noPointer: true,
        // the checklist ticking (« Étapes demandées »), then, cut on the canvas opening, the deck's card and the mail
        map: [[0, m("plan", "sent", 0.35)], [0.3, m("plan", "plan")], [2.9, m("plan", "canvas", 0.4)], [3.0, m("plan", "done", 0.2)],
          [dur, m("plan", "draft", 0.9)]],
        cam: { all: [banded({ t: 0, r: [455, 57, 796, 520] }), { t: 3.0, r: [0, d[1] - 470, 778, 540], d: 0.001 }] },
      };
    },
    brief(dur) {
      return {
        scene: "brief",
        note: NOTE.blurred,
        map: [[0, m("brief", "sent", 0.35)], [0.6, m("brief", "done")], [0.9, m("brief", "card", -1.0)], [1.6, m("brief", "card")],
          [2.5, m("brief", "card", 1.1)], [3.5, m("brief", "news")], [dur, m("brief", "news", 0.5)]],
        cam: { all: [banded({ t: 0, r: TOP }), banded({ t: 1.5, r: [476, 57, 752, 600], d: 0.8 })] },
      };
    },
    chart(dur) {
      const c = rect("chart", "chart") || [484, 308, 736, 400];
      return {
        scene: "chart",
        noPointer: true,
        map: [[0, m("chart", "sent", 0.35)], [0.5, m("chart", "done")], [1.2, m("chart", "chart", -0.2)], [dur, m("chart", "end", -0.3)]],
        cam: { all: [banded({ t: 0, r: TOP }), banded({ t: 1.3, r: [c[0] - 16, c[1] - 30, c[2] + 32, c[3] + 50], d: 0.7 })] },
      };
    },
    route(dur) {
      const c = rect("route", "card") || [484, 120, 736, 500];
      return {
        scene: "route",
        note: NOTE.osm,
        noPointer: true,
        map: [[0, m("route", "sent", 0.35)], [0.5, m("route", "done")], [1.3, m("route", "card")], [dur, m("route", "end", -0.1)]],
        cam: { all: [banded({ t: 0, r: TOP }), banded({ t: 1.3, r: [c[0] - 16, c[1] - 20, c[2] + 32, c[3] + 40], d: 0.8 })] },
      };
    },
    slides(dur) {
      return {
        scene: "slides",
        note: NOTE.scripted,
        noPointer: true,
        map: [[0, m("slides", "sent", 0.35)], [0.35, m("slides", "canvas")], [2.35, m("slides", "done")], [2.6, m("slides", "built")],
          [3.5, m("slides", "mid")], [dur, m("slides", "mid", 0.6)]],
        // opens wide on the chat and the canvas beside it, below the header (its model badge is never in the frame)
        cam: {
          "4x5": [{ t: 0, r: [473, 48, 967, 852] }, { t: 0.9, r: [779, 62, 661, 500], d: 0.6 }],
          "9x16": [{ t: 0, r: [462, 48, 838, 852] }, { t: 0.9, r: [779, 62, 661, 500], d: 0.6 }],
          "16x9": [{ t: 0, r: [298, 48, 1142, 852] }, { t: 0.9, r: [779, 62, 661, 500], d: 0.6 }],
        },
      };
    },
  };
  const app = (S, name, bar0, bar1, o) => {
    const start = at(bar0), end = at(bar1);
    S.push({ type: "app", start, end, ...SC[name](end - start), ...o });
  };

  // ------------------------------------------------------------------ the shots shared by the films
  // the end card, identical on the whole series: the two lines become the wing of Bird's mark
  const END = (S, bar0, dur = 4) =>
    S.push({
      type: "end", start: at(bar0), end: at(bar0) + dur,
      line: T("Bird. <em>L’IA responsable.</em>", "Bird. <em>Responsible AI.</em>"),
      sub: T("Aligner le besoin avec les ressources.", "Matching the need with the resources."),
    });
  // the lines settle, then run parallel (a click on the alignment), one closing sentence
  const ALIGN = (S, bar0, html) =>
    S.push({
      type: "motif", start: at(bar0), end: at(bar0 + 1),
      keys: [{ t: 0, shape: "settle" }, { t: 1.0, shape: "align", d: 0.8 }],
      band: -1, reveal: [1, 1], click: 1.0,
      beats: [{ at: 0.1, lines: [{ html }] }],
    });

  // ------------------------------------------------------------------ the five films
  const FILMS = {
    // Film 1 · « Bird responsable », the manifesto (48 s): the six ideas of the brief, in its order
    manifeste: {
      title: T("Bird responsable", "Responsible Bird"),
      duration: 48,
      scenes: ["menu", "colibri", "hirondelle", "faucon", "agent", "fp"],
      shots() {
        const S = [];
        // 0-16 s: the motif tells the idea, one line of text a bar (the first one whole from the first frame)
        S.push({
          type: "motif", start: 0, end: at(8),
          keys: [{ t: 0, shape: "rise" }, { t: 5.6, shape: "over", d: 1.8 }, { t: 10.2, shape: "settle", d: 2.0 }, { t: 13.0, shape: "align", d: 1.0 }],
          reveal: [0.55, 3.4], band: 4.1, click: 13.0, collapse: 14.6, labels: true,
          beats: [
            { at: 0, out: 3.65, instant: true, lines: [{ html: T("Une nouvelle consommation <em>est née.</em>", "A new kind of demand <em>is here.</em>") }] },
            { at: 4.0, out: 7.65, lines: [{ html: T("L’IA consomme. <em>Il faut la maîtriser.</em>", "AI consumes. <em>It must be mastered.</em>") }] },
            { at: 8.0, out: 11.65, lines: [{ html: T("Maîtriser, c’est bien.", "Mastering it is good.") },
              { at: 10.0, html: T("Être responsable, <em>c’est mieux.</em>", "Being responsible <em>is better.</em>") }] },
            { at: 12.0, out: 14.5, lines: [{ html: T("Aligner le besoin <em>avec les ressources.</em>", "Matching the need <em>with the resources.</em>") }] },
          ],
        });
        // 16-34 s: the app
        app(S, "menu", 8, 10, { enter: true, revealFrom: 15.2,
          eyebrow: T("Mode Réflexion", "Reasoning"), title: T("La juste réflexion, <em>pour chaque demande.</em>", "The right thinking, <em>for every request.</em>") });
        const auto = { eyebrow: T("Auto · Bird choisit", "Auto · Bird chooses"), title: T("Le juste calcul. <em>Ni plus, ni moins.</em>", "Just the compute it takes. <em>No more, no less.</em>") };
        app(S, "colibri", 10, 11, { ...auto });
        app(S, "hirondelle", 11, 12, { ...auto, capStatic: true });
        app(S, "faucon", 12, 13, { ...auto, capStatic: true });
        app(S, "agent", 13, 15, { eyebrow: T("Mode Agent", "Agent mode"), title: T("L’endurance, <em>seulement quand il le faut.</em>", "Endurance, <em>only when it’s needed.</em>") });
        app(S, "page", 15, 17, { eyebrow: T("Empreinte", "Footprint"), title: T("Chaque réponse, <em>son empreinte affichée.</em>", "Every answer, <em>its footprint shown.</em>") });
        // 34-40 s: the places; 40-44 s: the ambition; 44-48 s: the end card
        S.push({
          type: "places", start: at(17), end: at(20), pops: [1.0, 1.5, 2.0, 2.5, 3.0],
          text: T("Des modèles à la taille des ressources d’aujourd’hui. <em>Installés où l’énergie vous convient.</em>",
            "Models built for today’s resources. <em>Installed wherever the energy suits you.</em>"),
        });
        S.push({ type: "horizon", start: at(20), end: at(22),
          text: T("À terme : <em>investir dans une énergie renouvelable.</em>", "In time: <em>investing in renewable energy.</em>") });
        END(S, 22);
        return S;
      },
    },

    // Film 2 · « Le juste oiseau », Mode Réflexion in Auto (30 s)
    oiseau: {
      title: T("Le juste oiseau", "The right bird"),
      duration: 30,
      scenes: ["menu", "colibri", "hirondelle", "faucon", "agent"],
      shots() {
        const S = [];
        S.push({
          type: "motif", start: 0, end: at(2),
          keys: [{ t: 0, shape: "over" }], band: -1, reveal: [0.82, 1.4], collapse: 3.0, labels: true,
          beats: [{ at: 0, out: 2.95, instant: true, lines: [{ html: T("Une IA ne devrait pas réfléchir <em>plus qu’il ne faut.</em>", "An AI shouldn’t think <em>harder than it needs to.</em>") }] }],
        });
        app(S, "menu", 2, 4, { enter: true, revealFrom: 3.4,
          eyebrow: T("Mode Réflexion", "Reasoning"), title: T("Cinq niveaux de réflexion. <em>Bird choisit.</em>", "Five levels of thinking. <em>Bird chooses.</em>") });
        app(S, "colibri", 4, 6, { eyebrow: T("Auto", "Auto"), gauge: { n: 1, label: T("Colibri · Instantané", "Hummingbird · Instant") },
          title: T("Un merci ? <em>Le plus léger des oiseaux.</em>", "A thank-you? <em>The lightest bird.</em>") });
        app(S, "hirondelle", 6, 8, { eyebrow: T("Auto", "Auto"), gauge: { n: 2, label: T("Hirondelle · Rapide", "Swallow · Quick") },
          title: T("Un mail ? <em>Une réflexion courte.</em>", "An email? <em>Quick thinking.</em>") });
        app(S, "faucon", 8, 10, { eyebrow: T("Auto", "Auto"), gauge: { n: 3, label: T("Faucon · Précis", "Falcon · Precise") },
          title: T("Un calcul ? <em>Vérifié avant de répondre.</em>", "A calculation? <em>Checked before answering.</em>") });
        app(S, "agent", 10, 12, { eyebrow: T("Auto", "Auto"), gauge: { n: 5, label: T("Endurance · Mode Agent", "Endurance · Agent mode") },
          title: T("Une grande recherche ? <em>L’endurance, là où elle sert.</em>", "Deep research? <em>Endurance, where it counts.</em>") });
        ALIGN(S, 12, T("Le juste calcul, <em>pour chaque demande.</em>", "Just the compute it takes, <em>for every request.</em>"));
        END(S, 13);
        return S;
      },
    },

    // Film 3 · « Maîtriser, c'est mesurer », the footprint (26 s)
    mesurer: {
      title: T("Maîtriser, c’est mesurer", "Mastery starts with measuring"),
      duration: 26,
      scenes: ["fp"],
      shots() {
        const S = [];
        S.push({
          type: "motif", start: 0, end: at(2),
          keys: [{ t: 0, shape: "over" }, { t: 1.3, shape: "settle", d: 1.6 }], band: -1, reveal: [0.9, 1.0], collapse: 3.0, labels: true,
          beats: [{ at: 0, out: 2.95, instant: true, lines: [{ html: T("Maîtriser, c’est d’abord <em>mesurer.</em>", "Mastery starts <em>with measuring.</em>") }] }],
        });
        app(S, "receipt", 2, 4, { enter: true, revealFrom: 3.4,
          eyebrow: T("Empreinte", "Footprint"), title: T("L’impact de chaque réponse, <em>sous vos yeux.</em>", "The impact of every answer, <em>right there.</em>") });
        app(S, "page", 4, 6, { eyebrow: T("Empreinte", "Footprint"), title: T("Ce que coûtent vos réponses, <em>sans chiffre inventé.</em>", "What your answers cost, <em>no invented figures.</em>") });
        app(S, "table", 6, 8, { eyebrow: T("Méthode", "Method"), title: T("Sourcé, <em>licence comprise.</em>", "Sourced, <em>licence included.</em>") });
        app(S, "fr", 8, 10, { eyebrow: T("Petits modèles", "Small models"), title: T("Un petit modèle <em>calcule moins à chaque mot.</em>", "A small model <em>computes less per word.</em>") });
        ALIGN(S, 10, T("La maîtrise, <em>en transparence.</em>", "Mastery, <em>in the open.</em>"));
        END(S, 11);
        return S;
      },
    },

    // Film 4 · « Là où l'énergie vous convient », lightness, freedom, ambition (28 s)
    energie: {
      title: T("Là où l’énergie vous convient", "Wherever the energy suits you"),
      duration: 28,
      scenes: ["local", "welcome"],
      shots() {
        const S = [];
        S.push({ type: "scale", start: 0, end: at(2),
          text: T("Des modèles construits <em>pour les ressources d’aujourd’hui.</em>", "Models built <em>for today’s resources.</em>") });
        S.push({ type: "places", start: at(2), end: at(5), pops: [1.0, 1.5, 2.0, 2.5, 3.0], toApp: true,
          text: T("Léger, Bird s’installe <em>où l’on veut.</em>", "Light, Bird runs <em>wherever you want.</em>"),
          sub: T("Chez vous, sur votre serveur, sur des sources d’énergie variées.", "At home, on your server, on a variety of energy sources.") });
        app(S, "local", 5, 7, { enter: true, revealFrom: 9.2,
          eyebrow: T("Bird local", "Bird local"), title: T("Sur votre ordinateur, <em>toutes les fonctions.</em>", "On your computer, <em>every feature.</em>") });
        app(S, "welcome", 7, 9, { eyebrow: T("Conçu en France", "Designed in France"), flag: true, title: T("<em>Léger par conviction.</em>", "<em>Light by conviction.</em>") });
        S.push({ type: "horizon", start: at(9), end: at(11),
          text: T("À terme : investir dans <em>une énergie renouvelable.</em>", "In time: investing in <em>renewable energy.</em>") });
        ALIGN(S, 11, T("Une stratégie qui va <em>dans le bon sens.</em>", "A strategy heading <em>the right way.</em>"));
        END(S, 12);
        return S;
      },
    },

    // Film 5 · « Le quotidien, sans mobiliser un géant », a montage of the app (32 s)
    quotidien: {
      title: T("Le quotidien, sans géant", "Everyday work, no giant"),
      duration: 32,
      scenes: ["plan", "brief", "chart", "route", "slides"],
      shots() {
        const S = [];
        S.push({ type: "scale", start: 0, end: at(2), toApp: true,
          text: T("Le travail du quotidien <em>n’a pas besoin d’un géant.</em>", "Everyday work <em>doesn’t need a giant.</em>") });
        app(S, "plan", 2, 5, { enter: true, revealFrom: 3.2,
          eyebrow: T("Plan de tâches", "Task plan"), title: T("Une demande, <em>deux livrables. Rien de plus.</em>", "One request, <em>two deliverables. Nothing more.</em>") });
        app(S, "brief", 5, 7, { eyebrow: T("Brief du matin", "Morning brief"), title: T("Votre journée, <em>en une fiche.</em>", "Your day, <em>on one card.</em>") });
        app(S, "chart", 7, 9, { eyebrow: T("Graphiques", "Charts"), title: T("Votre fichier, <em>mis en graphique.</em>", "Your file, <em>charted.</em>") });
        app(S, "route", 9, 11, { eyebrow: T("Itinéraires", "Routes"), title: T("Le trajet, <em>sur données ouvertes.</em>", "The route, <em>on open data.</em>") });
        app(S, "slides", 11, 13, { eyebrow: T("Présentations", "Decks"), title: T("Une présentation, <em>construite sous vos yeux.</em>", "A deck, <em>built before your eyes.</em>") });
        ALIGN(S, 13, T("Utile, <em>sobrement.</em>", "Useful, <em>frugally.</em>"));
        END(S, 14);
        return S;
      },
    },
  };

  // ------------------------------------------------------------------ the sound cues of a film, from its shots
  // pulse: the app montage (a felt kick on every beat); soft: drawn shots after the montage (a kick a bar);
  // ticks: a bell on each caption change; pops: a bell on each drawn thing that appears (lines of text, places);
  // clicks: the alignment of the two lines; hits: a low boom and a bell chord on the big transitions
  function audio(film) {
    const S = film.shots();
    const apps = S.filter((s) => s.type === "app");
    const pulse = apps.length ? [[apps[0].start, apps[apps.length - 1].end]] : [];
    const end = S.find((s) => s.type === "end").start;
    const soft = [[pulse.length ? pulse[0][1] : at(2), end]];
    const ticks = [], pops = [], clicks = [], hits = [];
    let prev = null;
    for (const s of S) {
      if (s.type === "app") {
        if (s !== apps[0] && !s.capStatic) ticks.push(s.start);
        else if (s.capStatic) ticks.push(s.start + 0.0001); // a lighter cut: still a bell, the caption stays
      }
      if (s.type === "motif") {
        for (const b of s.beats) for (const l of b.lines) { const x = s.start + (l.at ?? b.at); if (x > 0.2) pops.push(x); }
        if (s.click != null) clicks.push(s.start + s.click);
      }
      if (s.type === "places") for (const p of s.pops) pops.push(s.start + p);
      if (s.type === "horizon") pops.push(s.start + 0.5);
      if (s.type === "end" || (s.type === "app" && s.enter) || s.type === "horizon") hits.push(s.start);
      prev = s;
    }
    return { duration: film.duration, bpm: 120, pulse, soft, end, ticks, pops, clicks, hits };
  }

  // ------------------------------------------------------------------ subtitles (.srt): every word on screen, timed
  const plain = (h) => h.replace(/<br>/g, " ").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
  function subtitles(film, lang) {
    const S = film.shots();
    const out = [];
    // French typography in the French file: a no-break space before « : », a narrow one before « ? ! ; »
    const typo = (t) => (lang === "fr" ? t.replace(/ :/g, "\u00a0:").replace(/ ([?!;»])/g, "\u202f$1") : t);
    const add = (a, b, html) => { if (html) out.push([a, b, typo(plain(typeof html === "string" ? html : html[lang]))]); };
    for (const s of S) {
      if (s.type === "motif") for (const b of s.beats) {
        const txt = b.lines.map((l) => (typeof l.html === "string" ? l.html : l.html[lang])).join(" ");
        add(s.start + b.at, s.start + (b.out ?? s.end - s.start), txt);
      }
      if (s.type === "app" && !s.capStatic) {
        const span = S.filter((x) => x.type === "app" && x.start >= s.start && (x === s || x.capStatic));
        let e = s.end;
        for (const x of S) if (x.capStatic && x.start === e) e = x.end;
        add(s.start, e, s.title);
      }
      if (["places", "horizon", "scale"].includes(s.type)) add(s.start + 0.2, s.end, s.text);
      if (s.type === "end") add(s.start + 0.5, s.end, { fr: plain(s.line.fr) + " " + s.sub.fr, en: plain(s.line.en) + " " + s.sub.en });
    }
    const ts = (x) => {
      const ms = Math.round(x * 1000);
      const p = (n, k = 2) => String(n).padStart(k, "0");
      return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`;
    };
    return out.map(([a, b, t], i) => `${i + 1}\n${ts(a)} --> ${ts(b)}\n${t}\n`).join("\n");
  }

  const EDIT = { FILMS, audio, subtitles, BAR, PLACES };
  if (typeof module !== "undefined") module.exports = EDIT;
  else root.EDIT = EDIT;
})(typeof window !== "undefined" ? window : globalThis);
