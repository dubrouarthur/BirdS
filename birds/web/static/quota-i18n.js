// Strings of the daily quota without an account (quota.js), French first with English parity. A visitor's limit is
// said in credits, never as a number of messages (« quota.left.many / .one » serve an account's daily cap on an
// installation without monthly credits: no figure either).
// (tests/js/quota.test.mjs). Kept apart from i18n.js and merged into its STRINGS at load, under the quota.* prefix.
// Calm and positive: what happens, when it comes back, the ways on. Never a reproach.

export const QUOTA_STRINGS = {
  fr: {
    "quota.left.credits": "Encore {n} % de vos crédits du jour.",
    "quota.left.many": "Vous approchez de la limite du jour.",
    "quota.left.one": "Vous approchez de la limite du jour.",
    "quota.title": "C'est tout pour aujourd'hui en ligne",
    "quota.body": "Vous avez utilisé vos crédits du jour sans compte. Ils reviennent {when}.",
    "quota.body.address":
      "Les crédits du jour de votre réseau sont utilisés. Bird en ligne revient {when}.",
    "quota.kept": "Votre message reste dans la zone de saisie.",
    "quota.dock": "Bird en ligne revient {when}.",
    "quota.dock.kept": "Votre message reste dans la zone de saisie.",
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
    "quota.back": "Vos crédits sont de retour.",
  },
  en: {
    "quota.left.credits": "{n}% of today's credits left.",
    "quota.left.many": "You are close to today's limit.",
    "quota.left.one": "You are close to today's limit.",
    "quota.title": "That's all for today online",
    "quota.body": "You have used today's credits without an account. They come back {when}.",
    "quota.body.address": "Today's credits for your network are used up. Bird online comes back {when}.",
    "quota.kept": "Your message stays in the box.",
    "quota.dock": "Bird online comes back {when}.",
    "quota.dock.kept": "Your message stays in the box.",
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
    "quota.back": "Your credits are back.",
  },
};
