// Same-origin contact form. The chat and any attachments stay out of the request.
export const BETA_FILM = { src: "/films/une-journee-avec-bird-v1.mp4", poster: "media/une-journee-avec-bird.jpg", seconds: 104 };

export const BETA_STRINGS = {
  fr: {
    title: "Les serveurs de Bird sont éteints pour préserver l’environnement.",
    down: "Bird est momentanément indisponible.",
    contact: "Nous contacter",
    academy: "Visiter l’Académie",
    newTab: "S’ouvre dans un nouvel onglet.",
    message: "Votre message",
    hint: "10 caractères minimum",
    errMessage: "Écrivez entre 10 et 4 000 caractères.",
    email: "Votre adresse e-mail",
    submit: "Envoyer le message",
    sending: "Envoi…",
    sent: "Merci, l’équipe Bird a reçu votre message.",
    newsletter: "J’accepte aussi de recevoir la newsletter de Bird.",
    privacy: "Confidentialité",
    consent: "Bird utilise votre e-mail pour vous répondre. Données conservées un an.",
    errEmail: "Vérifiez votre adresse e-mail.",
    errRate: "Trop de demandes. Réessayez dans une minute.",
    errClosed: "Le formulaire est momentanément fermé.",
    errFailed: "Envoi impossible. Vérifiez votre connexion et réessayez.",
    close: "Fermer",
    back: "Retour",
    film: "Une journée avec Bird",
    play: "Voir le film",
    unavailable: "Lecture impossible. Réessayez dans un instant.",
  },
  en: {
    title: "Bird’s servers are switched off to protect the environment.",
    down: "Bird is temporarily unavailable.",
    contact: "Contact us",
    academy: "Visit the Academy",
    newTab: "Opens in a new tab.",
    message: "Your message",
    hint: "At least 10 characters",
    errMessage: "Write between 10 and 4,000 characters.",
    email: "Your email address",
    submit: "Send message",
    sending: "Sending…",
    sent: "Thank you. The Bird team has received your message.",
    newsletter: "I also agree to receive Bird’s newsletter.",
    privacy: "Privacy",
    consent: "Bird uses your email to reply. Data kept for one year.",
    errEmail: "Check your email address.",
    errRate: "Too many requests. Please try again in a minute.",
    errClosed: "The contact form is temporarily closed.",
    errFailed: "We couldn’t send your request. Check your connection and try again.",
    close: "Close",
    back: "Back",
    film: "A day with Bird",
    play: "Watch in French",
    unavailable: "We couldn’t play the film. Please try again.",
  },
};

export const betaText = lang => BETA_STRINGS[lang === "en" ? "en" : "fr"];

export function contactBody(message, email, lang, newsletter, website) {
  const text = String(message || "").trim();
  const length = [...text].length;
  if (length < 10 || length > 4000) return { error: "errMessage" };
  const address = String(email || "").trim().toLowerCase();
  if (address.length > 254 || !/^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/.test(address)) return { error: "errEmail" };
  const body = { message: text, email: address, lang: lang === "en" ? "en" : "fr", newsletter: newsletter === true };
  if (website) body.website = String(website).slice(0, 200);
  return { body };
}

export function contactErrorKey(status, code) {
  if (status === 429) return "errRate";
  if (code === "message_short" || code === "message_long") return "errMessage";
  if (code === "bad_email") return "errEmail";
  if (status === 503 && code === "closed") return "errClosed";
  return "errFailed";
}
