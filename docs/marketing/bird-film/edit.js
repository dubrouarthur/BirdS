// Bird film: the edit. Shots on the music's bar grid, what each one shows of which capture, and the camera.
// Read by film.html (window.EDIT, with window.META = the captures' meta.json) and by render.js (module.exports).
//
// Music: « Bright Tomorrow », John Bartmann (CC BY 4.0, docs/marketing/video2/music/LICENSE.txt), 122 BPM,
// one bar = 1.9672 s, downbeats at 1.968 + n x 1.9672 s in the track. The film starts 0.98 s before bar 65 (the
// re-entry after the track's break, near silence before it), plays bars 65-84, then 89 to the end: the breakdown
// (bar 93) lands on the end card, the final hit under the slogan. Every cut is on a downbeat.
(function (root) {
  const BAR = 1.9672;
  const P = 0.98; // pre-roll before the first downbeat
  const at = (bars) => +(P + bars * BAR).toFixed(3);
  const DURATION = 54.4;

  // capture time of a mark (seconds from the start of that scene's capture)
  const m = (scene, name, dt = 0) => {
    const meta = root.META && root.META[scene];
    if (!meta) return 0;
    const k = meta.marks[name];
    if (!k) throw new Error(`no mark ${scene}.${name}`);
    return k.t + dt;
  };
  const rect = (scene, name) => root.META && root.META[scene] && root.META[scene].marks[name] && root.META[scene].marks[name].rect;

  // The chat column of the desktop layout (CSS px of the 1440 x 900 capture) and its usual parts
  const COMPOSER = [470, 560, 766, 340]; // the message box and what sits just above it
  const TOP = [470, 57, 766, 460]; // the top of a conversation: the request, the steps, the start of the answer

  // A typed request: the typing (sped up to `type` s), sent, the answer (sped up to `wait` s), then real time
  // from the answer on. Returns [shotT, captureT] pairs.
  function flow(scene, { type = 1.1, lead = 0.25, wait = 0.9, after = 0, gap = 0.5 } = {}) {
    const t0 = m(scene, "typing", -lead);
    const t1 = m(scene, "typed");
    const s0 = m(scene, "sent", -0.35);
    const s1 = m(scene, "done");
    const a = lead + type;
    const b = a + (s0 - t1) * gap; // from the last key to the click on « send », at 2x
    const c = b + 0.35 + wait;
    return [[0, t0], [lead, m(scene, "typing")], [a, t1], [b, s0], [c, s1 + after]];
  }
  // The same exchange seen from the moment it is sent: the request already in its bubble at the top, the steps,
  // the answer (sped up to `wait` s). The empty chat is shown once (scene 2), never again at the start of a beat.
  function answer(scene, { wait = 0.7, from = 0.35 } = {}) {
    return [[0, m(scene, "sent", from)], [wait, m(scene, "done")]];
  }
  const shift = (map, dt) => map.map(([a, b]) => [a + dt, b]);
  const end = (map) => map[map.length - 1][0];
  // camera keys that stay in the chat column's free band (between the top bar and the dock: no half bar on screen)
  const banded = (keys) => keys.map((k) => ({ ...k, band: true }));

  function shots() {
    const S = [];
    const card = (name, start, end, extra = {}) => S.push({ type: "card", card: name, start, end, ...extra });
    const app = (scene, start, end, o) => S.push({ type: "app", scene, start, end, ...o });

    // the hook: the mission line whole from the first frame (it is the post's thumbnail), the product 3 s in
    card("mission", 0, at(1), { settled: true });

    // the empty chat, once: Bird's own promise (« Des petits modèles pour de vrais usages »), the starters
    app("home", at(1), at(2), {
      enter: true,
      cut: true, // a hard cut on the downbeat: the white mission line never ghosts over the light UI
      eyebrow: "Bird S 4B · conçu en France",
      title: "Un petit modèle. <em>De vrais usages.</em>",
      map: [[0, m("home", "start") + 0.9], [BAR, m("home", "start") + 0.9 + BAR * 1.5]],
      cam: { all: [{ t: 0, r: [440, 70, 820, 560] }, { t: BAR, r: [460, 130, 780, 520], d: BAR }] },
    });

    // the deck: typed, built in the canvas, presented
    {
      const f = flow("deck", { type: 1.2, wait: 1.3, lead: 0.2 });
      const t = end(f);
      const pres = m("deck", "present");
      const tPres = t + 0.9;
      const map = [...f, [t + 0.6, m("deck", "built")], [tPres, pres - 0.5], [tPres + 0.5, pres],
        [tPres + 1.3, m("deck", "slide3", 0.15)], [tPres + 2.2, m("deck", "slide4", 0.2)],
        [tPres + 3.1, m("deck", "slide5", 0.2)]];
      app("deck", at(2), at(6), {
        cut: true, // the same empty chat on both sides: a crossfade would double it, a cut on the downbeat does not
        eyebrow: "Présentations",
        title: "Une présentation, <em>construite sous vos yeux.</em>",
        map,
        cam: {
          all: [{ t: 0, r: COMPOSER }, { t: f[3][0] + 0.45, r: [0, 0, 1440, 900], d: 0.6 },
            { t: t + 0.4, r: [770, 0, 670, 600], d: 0.6 }, { t: tPres + 0.3, r: [0, 0, 1440, 900], d: 0.12 }],
          "9x16": [{ t: 0, r: COMPOSER }, { t: f[3][0] + 0.45, r: [780, 0, 660, 900], d: 0.6 },
            { t: t + 0.4, r: [780, 60, 660, 520], d: 0.6 }, { t: tPres + 0.3, r: [0, 0, 1440, 900], minW: 1440, d: 0.12 }],
          "4x5": [{ t: 0, r: COMPOSER }, { t: f[3][0] + 0.45, r: [700, 0, 740, 900], d: 0.6 },
            { t: t + 0.4, r: [780, 60, 660, 560], d: 0.6 }, { t: tPres + 0.3, r: [0, 0, 1440, 900], minW: 1440, d: 0.12 }],
        },
        bgAfter: tPres + 0.1,
      });
    }

    // a sourced answer: opens on the request sent
    {
      const w = 0.8;
      app("search", at(6), at(8), {
        eyebrow: "Recherche",
        title: "Des réponses sourcées, <em>liens à l’appui.</em>",
        note: "pages sources de démonstration",
        map: [...answer("search", { wait: w }), [w + 1.0, m("search", "cite")], [w + 1.6, m("search", "sources", -0.4)],
          [w + 2.4, m("search", "sources")]],
        cam: { all: banded([{ t: 0, r: TOP }, { t: w + 0.5, r: [470, 160, 766, 560], d: 0.8 }]) },
      });
    }

    // a chart from the user's file (attached, shown in the request's bubble): read, drawn in bars, quarters in order
    {
      const w = 0.6;
      const ch = rect("chart", "chart") || [484, 200, 736, 520];
      app("chart", at(8), at(10), {
        eyebrow: "Données",
        title: "Votre fichier, <em>mis en graphique.</em>",
        map: [...answer("chart", { wait: w }), [w + 0.9, m("chart", "card")], [w + 1.4, m("chart", "chart")]],
        cam: { all: banded([{ t: 0, r: TOP }, { t: w + 1.3, r: [ch[0] - 10, ch[1] - 10, ch[2] + 20, ch[3] + 20], d: 0.8 }]) },
      });
    }

    // a route on the map
    {
      const w = 0.6;
      const c = rect("route", "card") || [484, 57, 736, 1000];
      app("route", at(10), at(12), {
        eyebrow: "Cartes",
        title: "L’itinéraire, <em>sur données ouvertes.</em>",
        map: [...answer("route", { wait: w }), [w + 0.9, m("route", "card")], [w + 2.9, m("route", "end")]],
        cam: { all: banded([{ t: 0, r: TOP }, { t: w + 0.9, r: [c[0] - 10, Math.max(57, c[1]), c[2] + 20, 640], d: 0.8 }]) },
      });
    }

    // a mail draft
    {
      const w = 0.6;
      const c = rect("mail", "card") || [484, 300, 736, 340];
      app("mail", at(12), at(14), {
        eyebrow: "Mails",
        title: "Le brouillon est prêt. <em>Vous l’envoyez.</em>",
        map: [...answer("mail", { wait: w }), [w + 0.8, m("mail", "card")], [w + 2.8, m("mail", "end")]],
        cam: { all: banded([{ t: 0, r: TOP }, { t: w + 0.8, r: [c[0] - 10, c[1] - 30, c[2] + 20, c[3] + 60], d: 0.7 }]) },
      });
    }

    // Mode Réflexion: opens on the menu of the five birds, Faucon chosen, the checked calculation
    {
      const s = "reflexion";
      const menu = rect(s, "menu") || [480, 420, 360, 360];
      const g = shift(flow(s, { type: 0.7, wait: 0.6, lead: 0.1 }), 1.75);
      const t = end(g);
      const o = rect(s, "open") || [484, 200, 736, 400];
      app(s, at(14), at(17), {
        eyebrow: "Mode Réflexion",
        title: "Du Colibri à l’Albatros : <em>la réflexion qu’il faut.</em>",
        map: [[0, m(s, "start", 0.4)], [0.3, m(s, "menu", -0.2)], [1.75, m(s, "typing", -0.1)], ...g.slice(1),
          [t + 0.6, m(s, "open", -0.5)], [t + 1.1, m(s, "open")]],
        cam: { all: [{ t: 0, r: [470, menu[1] - 40, 766, menu[3] + 80] }, { t: 2.0, r: COMPOSER, d: 0.35 },
          { t: g[3][0] + 0.5, r: TOP, d: 0.5, band: true },
          { t: t + 0.5, r: [o[0] - 10, o[1] - 60, o[2] + 20, o[3] + 120], d: 0.6, band: true }] },
      });
    }

    // the morning brief: down the card, from the weather to the markets
    {
      const w = 0.6;
      const c = "brief";
      app(c, at(17), at(20), {
        eyebrow: "Brief du matin",
        title: "Météo, titres, jour férié, marchés : <em>l’essentiel du jour.</em>",
        note: "titres d’exemple floutés",
        map: [...answer(c, { wait: w }), [w + 0.9, m(c, "card")], [w + 2.5, m(c, "card", 1.6)],
          [w + 4.1, m(c, "markets")]],
        cam: { all: banded([{ t: 0, r: TOP }, { t: w + 0.9, r: [470, 57, 766, 713], d: 0.8 }]) },
      });
    }

    card("footprint", at(20), at(22));
    card("anywhere", at(22), at(24), { wordsAt: 0.25 });
    card("end", at(24), DURATION, { wordsAt: 0.55,
      foot: "Musique : « Bright Tomorrow », John Bartmann (johnbartmann.com) · CC BY 4.0, extrait" });
    return S;
  }

  const EDIT = {
    scenes: ["home", "deck", "search", "chart", "route", "mail", "reflexion", "brief"],
    duration: DURATION,
    transition: 0.36,
    get shots() {
      return shots();
    },
    // for docs/marketing/video2/audio.py: [video_t, track_t0, track_t1] clips, a fade-out, two soft whooshes
    audio: {
      clips: [[0, 129.84 - P, 169.18], [at(20), 177.05, 196.7]],
      fadeOut: [DURATION - 1.6, DURATION],
      whoosh: [at(1), at(20)],
      duration: DURATION,
    },
  };
  if (typeof module !== "undefined") module.exports = EDIT;
  else root.EDIT = EDIT;
})(typeof window !== "undefined" ? window : globalThis);
