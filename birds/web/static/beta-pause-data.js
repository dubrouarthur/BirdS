export const BETA_FILM = { src: "/films/une-journee-avec-bird-v1.mp4", poster: "media/une-journee-avec-bird.jpg", seconds: 104 };

export const BETA_STRINGS = {
  fr: {
    title: "Les serveurs de Bird sont éteints pour préserver l’environnement.",
    down: "Bird est momentanément indisponible.",
    about: "À propos",
    academy: "Visiter l’Académie",
    newTab: "S’ouvre dans un nouvel onglet.",
    close: "Fermer",
    back: "Retour",
    film: "Une journée avec Bird",
    play: "Voir le film",
    unavailable: "Lecture impossible. Réessayez dans un instant.",
  },
  en: {
    title: "Bird’s servers are switched off to protect the environment.",
    down: "Bird is temporarily unavailable.",
    about: "About",
    academy: "Visit the Academy",
    newTab: "Opens in a new tab.",
    close: "Close",
    back: "Back",
    film: "A day with Bird",
    play: "Watch in French",
    unavailable: "We couldn’t play the film. Please try again.",
  },
};

export const betaText = lang => BETA_STRINGS[lang === "en" ? "en" : "fr"];
