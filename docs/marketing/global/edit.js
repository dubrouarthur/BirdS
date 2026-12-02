// Bird, global film: the edit. Shots on the soundtrack's grid, what each one shows of which capture, and the camera.
// Read by film.html (window.EDIT, with window.META = the captures' meta.json) and by render.js (module.exports).
//
// The soundtrack (audio.py) is generated on a fixed grid of 120 BPM: a beat = 0.5 s, a bar = 2 s. Every cut is on a
// downbeat (a whole number of bars): the opening (0-16 s, 8 bars), the app (16-46 s: the home, then seven shots of
// 4 s), trust (46-52 s), the end card (52-59 s). Times in a shot's `map` and `cam` are seconds from the shot's start.
(function (root) {
  const BAR = 2.0;
  const at = (bars) => bars * BAR;
  const DURATION = 59;

  // capture time of a mark (seconds from the start of that scene's capture)
  const m = (scene, name, dt = 0) => {
    const meta = root.META && root.META[scene];
    if (!meta) return 0;
    const k = meta.marks[name];
    if (!k) throw new Error(`no mark ${scene}.${name}`);
    return k.t + dt;
  };
  const rect = (scene, name) => root.META && root.META[scene] && root.META[scene].marks[name] && root.META[scene].marks[name].rect;

  // The chat column of the desktop layout (CSS px of the 1440 x 900 capture) and the canvas, when it is open
  const TOP = [470, 57, 766, 460]; // the top of a conversation: the request, the steps, the start of the answer
  const CANVAS = [779, 57, 661, 843];
  const CANVAS_TOP = [779, 62, 661, 500]; // its width: the camera adds height to the frame's aspect
  const banded = (k) => ({ ...k, band: true });
  // from the request already sent (its bubble at the top) to the answer, the wait shortened to `wait` s
  const sent = (scene, wait) => [[0, m(scene, "sent", 0.35)], [wait, m(scene, "done")]];

  function shots() {
    const S = [];
    const app = (scene, bar0, bar1, o) => S.push({ type: "app", scene, start: at(bar0), end: at(bar1), ...o });

    // 0-16 s: the idea, drawn (film.html renderIdea): the hook (whole from the first frame, the post's thumbnail),
    // the scale (a large circle, a dot a hundredth of its area), the freedom to install it anywhere, the wipe
    S.push({
      type: "idea", start: 0, end: at(8),
      pops: [5.0, 11.0, 11.5, 12.0, 12.5, 13.0],
      text: {
        hook: "L’IA dont nous avons besoin <em>n’a pas à être gigantesque.</em>",
        scaleEyebrow: "À l’échelle",
        scale: "Petit <em>par conviction.</em>",
        scaleSub: "Environ 100 fois plus petit qu’un grand modèle.",
        freeEyebrow: "Liberté",
        free: "Léger, Bird s’installe <em>où l’on veut.</em>",
        freeSub: "Sur votre ordinateur ou votre serveur, avec des sources d’énergie variées.",
      },
    });

    // 16-18 s: the empty chat, once: Bird's own promise, the starters
    app("home", 8, 9, {
      enter: true,
      eyebrow: "Bird S 4B · conçu en France",
      title: "Un petit modèle. <em>De vrais usages.</em>",
      map: [[0, m("home", "start", 0.2)], [BAR, m("home", "start", 0.2 + BAR)]],
      cam: { all: [{ t: 0, r: [460, 64, 790, 600] }, { t: BAR, r: [470, 90, 766, 560], d: BAR }] },
    });

    // 18-22 s: the morning brief, down the card (weather, then the headlines the card marks « Exemples fictifs »)
    {
      const s = "brief";
      app(s, 9, 11, {
        eyebrow: "Brief du matin",
        title: "Votre journée, <em>en une fiche.</em>",
        note: "titres fictifs",
        map: [...sent(s, 0.6), [0.9, m(s, "card", -1.0)], [1.6, m(s, "card")], [2.5, m(s, "card", 1.1)],
          [3.5, m(s, "news")], [4, m(s, "news", 0.5)]],
        cam: { all: [banded({ t: 0, r: TOP }), banded({ t: 1.5, r: [476, 57, 752, 600], d: 0.8 })] },
      });
    }

    // 22-26 s: a deck, the slides arriving one by one in the canvas, then a walk down them
    {
      const s = "deck";
      app(s, 11, 13, {
        eyebrow: "Présentations",
        title: "Une présentation, <em>diapositive après diapositive.</em>",
        note: "contenu d’exemple scripté",
        map: [[0, m(s, "sent", 0.35)], [0.35, m(s, "canvas")], [2.35, m(s, "done")], [2.6, m(s, "built")],
          [3.5, m(s, "mid")], [4, m(s, "mid", 0.6)]],
        noPointer: true, // the pointer only rests here (it left the send button): no hand on the canvas
        cam: { all: [{ t: 0, r: [0, 0, 1440, 900] }, { t: 0.9, r: CANVAS_TOP, d: 0.6 }] },
      });
    }

    // 26-30 s: a chart from the figures typed in the request, the pointer reading the last bar
    {
      const s = "chart";
      const c = rect(s, "chart") || [484, 308, 736, 468];
      app(s, 13, 15, {
        eyebrow: "Graphiques",
        title: "Vos chiffres, <em>en graphique.</em>",
        noPointer: true,
        map: [...sent(s, 0.5), [1.1, m(s, "chart", -0.2)], [4, m(s, "end")]],
        cam: { all: [banded({ t: 0, r: TOP }), banded({ t: 1.2, r: [c[0] - 12, c[1] - 12, c[2] + 24, c[3] + 24], d: 0.7 })] },
      });
    }

    // 30-34 s: an encyclopedia card, its Wikipedia extract and Wikidata facts, source and licence at its foot
    {
      const s = "wiki";
      const c = rect(s, "card") || [484, 351, 736, 418];
      app(s, 15, 17, {
        eyebrow: "Recherche",
        title: "Sourcé, <em>licence comprise.</em>",
        note: "fiche Wikipédia enregistrée",
        map: [...sent(s, 0.5), [0.9, m(s, "answer")], [1.8, m(s, "card")], [4, m(s, "end")]],
        cam: { all: [banded({ t: 0, r: TOP }), banded({ t: 1.8, r: [c[0] - 12, c[1] - 8, c[2] + 24, c[3] + 16], d: 0.9 })] },
      });
    }

    // 34-38 s: restaurants near a station, on the map (recorded OpenStreetMap data)
    {
      const s = "map";
      const c = rect(s, "card") || [499, 215, 640, 360];
      app(s, 17, 19, {
        eyebrow: "Cartes",
        title: "Les bonnes adresses, <em>sur la carte.</em>",
        note: "données OpenStreetMap enregistrées",
        map: [...sent(s, 0.5), [1.3, m(s, "card")], [4, m(s, "end", 0.15)]],
        cam: { all: [banded({ t: 0, r: TOP }), banded({ t: 1.3, r: [c[0] - 16, c[1] - 30, c[2] + 32, c[3] + 50], d: 0.8 })] },
      });
    }

    // 38-42 s: a Word document written in the canvas, then its card in the conversation (.docx, PDF)
    {
      const s = "doc";
      const c = rect(s, "built") || [20, 378, 722, 114];
      app(s, 19, 21, {
        eyebrow: "Documents",
        title: "Un document Word, <em>prêt à partager.</em>",
        note: "contenu d’exemple scripté",
        map: [[0, m(s, "sent", 0.35)], [0.3, m(s, "canvas")], [2.1, m(s, "done")], [2.5, m(s, "built")],
          [4, m(s, "table", 0.9)]], // late enough for the suggestion chips under the card to have their words
        noPointer: true,
        cam: {
          all: [{ t: 0, r: CANVAS_TOP }, { t: 2.9, r: [0, c[1] - 200, 770, c[3] + 300], d: 0.7 }],
        },
      });
    }

    // 42-46 s: Mode Agent, the team board of a deep research live (sub-questions, sources read, checks)
    {
      const s = "agent";
      const b = rect(s, "board") || [484, 260, 736, 500];
      app(s, 21, 23, {
        eyebrow: "Mode Agent",
        title: "Les grandes tâches, <em>étape par étape.</em>",
        note: "pages et acteurs fictifs",
        noPointer: true,
        // the board while the team works (sped up about 3x), cut before it folds into its summary line
        map: [[0, m(s, "sent", 0.35)], [0.4, m(s, "board")], [4, m(s, "folded", -0.3)]],
        cam: { all: [banded({ t: 0, r: [470, 57, 766, 560] }), banded({ t: 1.0, r: [470, b[1] - 10, 766, 600], d: 0.8 })] },
      });
    }

    // 46-52 s: trust, one line a bar
    S.push({
      type: "card", card: "trust", start: at(23), end: at(26),
      eyebrow: "Confiance",
      rowsAt: [0.15, 2.0, 4.0],
      rows: [
        ["source", "Les sources et les licences, <em>affichées.</em>"],
        ["mail", "Aucun mail envoyé <em>à votre place.</em>"],
        ["browser", "Vos conversations restent <em>dans votre navigateur.</em>"],
      ],
    });
    // 52-59 s: the end card
    S.push({ type: "card", card: "end", start: at(26), end: DURATION, wordsAt: 0.55,
      line: "Rapprocher la puissance <em>du besoin.</em>" });
    return S;
  }

  const EDIT = {
    scenes: ["home", "brief", "deck", "chart", "wiki", "map", "doc", "agent"],
    duration: DURATION,
    get shots() {
      return shots();
    },
    // for audio.py: the grid, its sections, a bell on each caption change, the drawn pops, three hits
    audio: {
      duration: DURATION,
      bpm: 120,
      montage: [at(8), at(23)],
      trust: [at(23), at(26)],
      end: at(26),
      ticks: [at(9), at(11), at(13), at(15), at(17), at(19), at(21), at(24), at(25)],
      pops: [5.0, 11.0, 11.5, 12.0, 12.5, 13.0],
      hits: [at(8), at(23), at(26)],
    },
  };
  if (typeof module !== "undefined") module.exports = EDIT;
  else root.EDIT = EDIT;
})(typeof window !== "undefined" ? window : globalThis);
