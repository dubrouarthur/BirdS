// « Bird est en bêta »: every hosted model switched off by the owner in the console (/admin « Modèles »,
// birds/web/model_switch.py, docs/MODELS.md « Activer les modèles »). /api/health says so (``models_off: true``,
// ``model_state: "off"``) and a turn is refused with ``models_disabled``: the page shows a calm dialog with the brand
// film, the message box stays visible with Send held. Logic and words, without the DOM
// (tests/js/beta-pause.test.mjs); the dialog: beta-pause.js, its styles: beta-pause.css (loaded with it).

// no address in the page (owner, 10/12/2026): the « Nous écrire » form comes with the contact block

// the brand film (104 s, French captions in the picture, no sound), served from Bird's own origin (static/media):
// fetched only when the dialog opens (preload="none"), never with the chat
export const BETA_FILM = { src: "media/bird-beta.mp4", poster: "media/bird-beta.jpg", seconds: 104 };

export const BETA_STRINGS = {
  fr: {
    title: "Bird est en bêta",
    lead: "Nos modèles reviennent très vite.",
    close: "Fermer",
    film: "Film Bird",
    filmDesc:
      "Le film de Bird, 1 min 44, sans son, sous-titré dans l'image : chaque journée commence par une question, et Bird va là où l'énergie est disponible.",
    play: "Lire le film",
    credit: "Film Bird, © Bird",
  },
  en: {
    title: "Bird is in beta",
    lead: "Our models will be back very soon.",
    close: "Close",
    film: "Bird film",
    filmDesc:
      "Bird's film, 1 min 44, no sound, French captions in the picture: every day starts with a question, and Bird goes where energy is available.",
    play: "Play the film",
    credit: "Bird film, © Bird",
  },
};

/** The words in the page's language (French first). */
export const betaText = (lang) => BETA_STRINGS[lang === "en" ? "en" : "fr"];

/** The film plays on its own, muted, unless the person asked for less motion: then its poster and a play button. */
export const filmAutoplay = (reducedMotion) => !reducedMotion;

