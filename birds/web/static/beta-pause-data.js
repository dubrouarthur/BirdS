// Same-origin contact form. The chat and any attachments stay out of the request.
export const BETA_FILM = { src: "/films/petits-robots-hd-v1.mp4", poster: "media/petits-robots.jpg", seconds: 66 };

export const BETA_STRINGS = {
  fr: {
    title: "Les serveurs de Bird sont éteints pour préserver l’environnement.",
    down: "Bird est momentanément indisponible.",
    lead: "Laissez votre e-mail pour être recontacté au retour de Bird.",
    email: "Votre adresse e-mail",
    submit: "Me prévenir",
    sending: "Envoi…",
    sent: "Merci, votre demande a été transmise à l’équipe Bird.",
    newsletter: "J’accepte aussi d’être contacté par Bird et de recevoir sa newsletter.",
    privacy: "Confidentialité",
    consent: "Données conservées un an.",
    errEmail: "Vérifiez votre adresse e-mail.",
    errRate: "Trop de demandes. Réessayez dans une minute.",
    errClosed: "Les demandes de rappel sont momentanément fermées.",
    errFailed: "Envoi impossible. Vérifiez votre connexion et réessayez.",
    close: "Fermer",
    back: "Retour",
    film: "Les petits robots",
    play: "Voir le film",
    unavailable: "Lecture impossible. Réessayez dans un instant.",
  },
  en: {
    title: "Bird’s servers are switched off to protect the environment.",
    down: "Bird is temporarily unavailable.",
    lead: "Leave your email and we’ll get in touch when Bird is back.",
    email: "Your email address",
    submit: "Notify me",
    sending: "Sending…",
    sent: "Thank you. The Bird team has received your request.",
    newsletter: "I also agree to be contacted by Bird and receive its newsletter.",
    privacy: "Privacy",
    consent: "Data kept for one year.",
    errEmail: "Check your email address.",
    errRate: "Too many requests. Please try again in a minute.",
    errClosed: "Notification requests are currently closed.",
    errFailed: "We couldn’t send your request. Check your connection and try again.",
    close: "Close",
    back: "Back",
    film: "The little robots",
    play: "Watch in French",
    unavailable: "We couldn’t play the film. Please try again.",
  },
};

export const betaText = lang => BETA_STRINGS[lang === "en" ? "en" : "fr"];

export function reminderBody(email, lang, newsletter, website) {
  const address = String(email || "").trim().toLowerCase();
  if (address.length > 254 || !/^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/.test(address)) return null;
  const body = { kind: "reminder", email: address, lang: lang === "en" ? "en" : "fr", newsletter: newsletter === true };
  if (website) body.website = String(website).slice(0, 200);
  return body;
}

export function contactErrorKey(status, code) {
  if (status === 429) return "errRate";
  if (code === "bad_email") return "errEmail";
  if (status === 503 && code === "closed") return "errClosed";
  return "errFailed";
}
