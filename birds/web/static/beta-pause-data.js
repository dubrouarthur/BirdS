// « Bird est en bêta »: every hosted model switched off by the owner in the console (/admin « Modèles »,
// birds/web/model_switch.py, docs/MODELS.md « Activer les modèles »). /api/health says so (``models_off: true``,
// ``model_state: "off"``) and a turn is refused with ``models_disabled``: the page shows a calm dialog with the brand
// film and « Nous écrire », a contact form in the same dialog (POST /api/contact, birds/web/contact.py: stored for the
// owner's console and e-mailed to him; his address is never in the page). The message box stays visible with Send
// held. Logic and words, without the DOM (tests/js/beta-pause.test.mjs); the dialog: beta-pause.js, its styles:
// beta-pause.css (loaded with it).

// the brand film (104 s, French captions in the picture, no sound), served from Bird's own origin (static/media):
// fetched only when the dialog opens (preload="none"), never with the chat
export const BETA_FILM = { src: "media/bird-beta.mp4", poster: "media/bird-beta.jpg", seconds: 104 };

export const BETA_STRINGS = {
  fr: {
    title: "Bird est en bêta",
    lead: "Nos modèles reviennent très vite.",
    ask: "Une question, une idée ? Écrivez-nous : nous lisons chaque message.",
    write: "Nous écrire",
    close: "Fermer",
    formTitle: "Nous écrire",
    formLead: "Une question, une idée, un retour sur Bird ? Nous lisons chaque message.",
    message: "Votre message",
    messageHint: "10 caractères au moins.",
    count: "{n} / {max}",
    email: "Votre e-mail",
    emailHint: "Pour que nous puissions vous répondre.",
    name: "Votre nom",
    optional: "facultatif",
    consent: "En envoyant, vous acceptez que Bird conserve ce message un an pour y répondre, puis l'efface. Rien d'autre n'est joint : ni votre conversation, ni votre adresse IP.",
    privacy: "Confidentialité",
    send: "Envoyer",
    sending: "Envoi…",
    back: "Retour",
    errShort: "Écrivez au moins 10 caractères.",
    errLong: "4 000 caractères au plus.",
    errEmail: "Cette adresse e-mail ne semble pas valide.",
    errCheck: "Vérifiez le formulaire : {what}",
    errRate: "Plusieurs envois d'un coup : réessayez dans une minute. Votre texte est conservé.",
    errClosed: "Les messages ne sont pas ouverts sur ce serveur pour le moment.",
    errFailed: "L'envoi n'a pas abouti. Réessayez dans un instant : votre texte est conservé.",
    errNetwork: "Pas de connexion. Réessayez quand vous serez en ligne : votre texte est conservé.",
    doneTitle: "Message envoyé",
    doneLead: "Merci, nous l'avons bien reçu.",
    doneReply: "Nous vous répondrons à {email}.",
    doneNoReply: "Nous le lirons avec attention.",
    film: "Film Bird",
    filmDesc:
      "Le film de Bird, 1 min 44, sans son, sous-titré dans l'image : chaque journée commence par une question, et Bird va là où l'énergie est disponible.",
    play: "Lire le film",
    credit: "Film Bird, © Bird",
  },
  en: {
    title: "Bird is in beta",
    lead: "Our models will be back very soon.",
    ask: "A question, an idea? Write to us: we read every message.",
    write: "Write to us",
    close: "Close",
    formTitle: "Write to us",
    formLead: "A question, an idea, feedback on Bird? We read every message.",
    message: "Your message",
    messageHint: "10 characters at least.",
    count: "{n} / {max}",
    email: "Your e-mail",
    emailHint: "So that we can reply to you.",
    name: "Your name",
    optional: "optional",
    consent: "By sending, you agree that Bird keeps this message for a year to reply to it, then deletes it. Nothing else is attached: neither your conversation nor your IP address.",
    privacy: "Privacy",
    send: "Send",
    sending: "Sending…",
    back: "Back",
    errShort: "Write 10 characters at least.",
    errLong: "4,000 characters at most.",
    errEmail: "This e-mail address does not look valid.",
    errCheck: "Check the form: {what}",
    errRate: "Several sends at once: try again in a minute. Your text is kept.",
    errClosed: "Messages are not open on this server right now.",
    errFailed: "The message did not go through. Try again in a moment: your text is kept.",
    errNetwork: "No connection. Try again once you are online: your text is kept.",
    doneTitle: "Message sent",
    doneLead: "Thank you, we received it.",
    doneReply: "We will reply to {email}.",
    doneNoReply: "We will read it carefully.",
    film: "Bird film",
    filmDesc:
      "Bird's film, 1 min 44, no sound, French captions in the picture: every day starts with a question, and Bird goes where energy is available.",
    play: "Play the film",
    credit: "Bird film, © Bird",
  },
};

/** The words in the page's language (French first). */
export const betaText = (lang) => BETA_STRINGS[lang === "en" ? "en" : "fr"];

export const CONTACT = { min: 10, max: 4000, name: 120, email: 254 };
const EMAIL = /^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/; // the server's own check (birds/web/webinar.py EMAIL)
// controls (but the line break), invisible and direction-changing characters: removed, as the server does
const CONTROL = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad]/g;

/** The message as the server will keep it: plain text, line breaks kept, at most two blank lines in a row. */
export function cleanMessage(text) {
  return String(text || "")
    .replace(/\r\n?/g, "\n")
    .replace(/\t/g, " ")
    .replace(CONTROL, "")
    .split("\n")
    .map((l) => l.trimEnd())
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** The fields checked before sending: {errors: {message?, email?} (string keys of BETA_STRINGS), body}. */
export function checkContact({ message, email, name, website } = {}, lang = "fr") {
  const text = cleanMessage(message);
  const mail = String(email || "").trim().toLowerCase();
  const errors = {};
  if (text.length < CONTACT.min) errors.message = "errShort";
  else if (text.length > CONTACT.max) errors.message = "errLong";
  if (mail && (mail.length > CONTACT.email || !EMAIL.test(mail))) errors.email = "errEmail";
  const who = String(name || "").replace(CONTROL, " ").replace(/\s+/g, " ").trim().slice(0, CONTACT.name);
  const body = { message: text, lang: lang === "en" ? "en" : "fr" };
  if (mail) body.email = mail;
  if (who) body.name = who;
  if (website) body.website = String(website).slice(0, 200); // the hidden field: only a bot fills it
  return { errors, body };
}

/** The words for a failed send, from the server's answer (status, detail.code) or a network failure (status 0). */
export function contactErrorKey(status, code) {
  if (status === 0) return "errNetwork";
  if (status === 429) return "errRate";
  if (code === "message_short") return "errShort";
  if (code === "message_long") return "errLong";
  if (code === "bad_email") return "errEmail";
  if (status === 503 && code === "closed") return "errClosed";
  return "errFailed";
}

/** « 1 234 / 4 000 » in the page's language. */
export function contactCount(lang, n) {
  const nf = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR");
  return betaText(lang).count.replace("{n}", nf.format(n)).replace("{max}", nf.format(CONTACT.max));
}

/** The film plays on its own, muted, unless the person asked for less motion: then its poster and a play button. */
export const filmAutoplay = (reducedMotion) => !reducedMotion;

