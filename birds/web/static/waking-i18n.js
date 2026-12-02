// Strings of the waiting sheet (waking.js) and its little game (waking-game.js), French first with English parity
// (tests/js/waking.test.mjs). Merged into i18n.js's STRINGS at load, under the wake.* prefix. Honest: the machines
// are switched off when idle to save energy, and one starts for the person; never a claim about traffic the server
// does not know.

export const WAKING_STRINGS = {
  fr: {
    "wake.title": "Bird démarre une machine pour vous",
    "wake.lead":
      "Bird est soucieux de son énergie : ses machines s'éteignent quand elles ne servent pas, et une nouvelle machine démarre pour répondre à la demande.",
    "wake.queued": "Votre message est gardé : il partira tout seul dès que Bird est prêt.",
    "wake.write": "Vous pouvez déjà écrire : le message partira dès que Bird est prêt.",
    "wake.bar": "Démarrage de la machine",
    "wake.bar.s": "{s} s",
    "wake.usual": "En général, une à quelques minutes.",
    "wake.over": "C'est un peu plus long que d'habitude, la machine termine de démarrer.",
    "wake.ready": "Prêt",
    "wake.ready.long": "Bird est prêt.",
    "wake.sent": "Bird est prêt : votre message est parti.",
    "wake.close": "Fermer",
    "wake.close.aria": "Fermer : le message reste gardé et partira tout seul",
    "wake.game": "En attendant, faites décoller Bird",
    "wake.game.aria": "Mini-jeu : faites voler Bird au-dessus des cheminées et sous les nuages de CO₂, ramassez les feuilles",
    "wake.game.hint": "Espace, ↑, clic ou toucher : battre des ailes (deux fois en l'air).",
    "wake.game.start": "Jouer",
    "wake.game.reduced": "Animations réduites : le jeu ne bouge que si vous le lancez, au ralenti.",
    "wake.game.score": "Score {n}",
    "wake.game.best": "Record {n}",
    "wake.game.over": "Touché ! {n} points. Espace ou toucher pour rejouer.",
    "wake.game.record": "Nouveau record : {n} points !",
  },
  en: {
    "wake.title": "Bird is starting a machine for you",
    "wake.lead":
      "Bird cares about its energy use: its machines switch off when they are idle, and a new machine is starting to meet the demand.",
    "wake.queued": "Your message is kept: it will go on its own as soon as Bird is ready.",
    "wake.write": "You can already write: the message will go as soon as Bird is ready.",
    "wake.bar": "Starting the machine",
    "wake.bar.s": "{s} s",
    "wake.usual": "Usually one to a few minutes.",
    "wake.over": "This is taking a little longer than usual, the machine is finishing its start.",
    "wake.ready": "Ready",
    "wake.ready.long": "Bird is ready.",
    "wake.sent": "Bird is ready: your message is on its way.",
    "wake.close": "Close",
    "wake.close.aria": "Close: the message stays kept and will go on its own",
    "wake.game": "Meanwhile, help Bird take off",
    "wake.game.aria": "Mini game: fly Bird over the smokestacks and under the CO₂ clouds, gather the leaves",
    "wake.game.hint": "Space, ↑, click or tap: flap (twice in the air).",
    "wake.game.start": "Play",
    "wake.game.reduced": "Reduced motion: the game only moves if you start it, in slow motion.",
    "wake.game.score": "Score {n}",
    "wake.game.best": "Best {n}",
    "wake.game.over": "Hit! {n} points. Space or tap to play again.",
    "wake.game.record": "New best: {n} points!",
  },
};
