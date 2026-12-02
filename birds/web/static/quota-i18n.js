// Strings of the daily quota without an account (quota.js), French first with English parity
// (tests/js/quota.test.mjs). Kept apart from i18n.js and merged into its STRINGS at load, under the quota.* prefix.
// Calm and positive: what happens, when it comes back, the ways on. Never a reproach.

export const QUOTA_STRINGS = {
  fr: {
    "quota.left.many": "Encore {n} messages aujourd'hui.",
    "quota.left.one": "Encore 1 message aujourd'hui.",
    "quota.title": "C'est tout pour aujourd'hui en ligne",
    "quota.body": "Sans compte, Bird en ligne offre {n} messages par jour. Ils reviennent {when}.",
    "quota.body.one": "Sans compte, Bird en ligne offre 1 message par jour. Il revient {when}.",
    "quota.body.address":
      "Beaucoup de messages sont partis de votre réseau aujourd'hui. Bird en ligne revient {when}.",
    "quota.kept": "Votre message reste dans la zone de saisie.",
    "quota.dock": "Bird en ligne revient {when}.",
    "quota.dock.kept": "Votre message reste dans la zone de saisie · Bird en ligne revient {when}.",
    "quota.local": "Bird local n'a aucune limite : le modèle s'installe sur votre ordinateur.",
    "quota.when.midnight": "à minuit",
    "quota.when.time": "à {time}",
    "quota.agent.title": "Le Mode Agent a rempli ses missions du jour",
    "quota.agent.body":
      "Sans compte, {n} missions par jour. Elles reviennent {when} ; d'ici là, Bird répond en mode simple.",
    "quota.agent.body.one":
      "Sans compte, 1 mission par jour. Elle revient {when} ; d'ici là, Bird répond en mode simple.",
    "quota.agent.line": "Mode Agent de retour {when} : Bird répond en mode simple.",
    "quota.agent.simple": "Envoyer en mode simple",
    "quota.back": "Vos messages sont de retour.",
  },
  en: {
    "quota.left.many": "{n} messages left today.",
    "quota.left.one": "1 message left today.",
    "quota.title": "That's all for today online",
    "quota.body": "Without an account, Bird online gives you {n} messages a day. They come back {when}.",
    "quota.body.one": "Without an account, Bird online gives you 1 message a day. It comes back {when}.",
    "quota.body.address": "Many messages came from your network today. Bird online comes back {when}.",
    "quota.kept": "Your message stays in the box.",
    "quota.dock": "Bird online comes back {when}.",
    "quota.dock.kept": "Your message stays in the box · Bird online comes back {when}.",
    "quota.local": "Bird local has no limit: the model installs on your computer.",
    "quota.when.midnight": "at midnight",
    "quota.when.time": "at {time}",
    "quota.agent.title": "Agent Mode has done its missions for today",
    "quota.agent.body":
      "Without an account, {n} missions a day. They come back {when}; until then, Bird answers in simple mode.",
    "quota.agent.body.one":
      "Without an account, 1 mission a day. It comes back {when}; until then, Bird answers in simple mode.",
    "quota.agent.line": "Agent Mode is back {when}: Bird answers in simple mode.",
    "quota.agent.simple": "Send in simple mode",
    "quota.back": "Your messages are back.",
  },
};
