// The few Studio strings the chat needs at once (sidebar entry, composer chip and menu, the answer's byline, the
// confirmation of an agent's MCP tool), French first with English parity (tests/js/studio.test.mjs). The page's
// and editor's strings (studio-i18n.js) load with the page: the chat stays light (docs/STUDIO.md « Performance »).

export const CHIP_STRINGS = {
  fr: {
    "studio.nav": "Studio et MCP",
    "studio.title": "Bird AI Studio",
    "studio.lead": "Créez vos propres agents sur Bird : des consignes, les bons outils, vos compétences et vos serveurs MCP.",
    "studio.untitled": "Agent sans nom",
    "studio.pick.label": "Agent",
    "studio.pick.none": "Bird",
    "studio.pick.none.hint": "L'assistant de Bird, sans consignes ajoutées",
    "studio.pick.manage": "Gérer mes agents",
    "studio.pick.aria": "Choisir un agent pour cette conversation",
    "studio.pick.with": "Avec {name}",
    "studio.pick.placeholder": "Écrire à {name}…",
    "studio.pick.hello": "Agent créé avec Bird AI Studio",
    "studio.byline.by": "agent Bird",
    "studio.confirm.allow": "Si vous autorisez : Bird appelle cet outil une fois, sur le serveur MCP, avec les valeurs ci-contre.",
    "studio.confirm.deny": "Si vous refusez : rien n'est envoyé au serveur et Bird vous le dit.",
  },
  en: {
    "studio.nav": "Studio & MCP",
    "studio.title": "Bird AI Studio",
    "studio.lead": "Build your own agents on Bird: instructions, the right tools, your skills and your MCP servers.",
    "studio.untitled": "Untitled agent",
    "studio.pick.label": "Agent",
    "studio.pick.none": "Bird",
    "studio.pick.none.hint": "Bird's assistant, with no added instructions",
    "studio.pick.manage": "Manage my agents",
    "studio.pick.aria": "Choose an agent for this conversation",
    "studio.pick.with": "With {name}",
    "studio.pick.placeholder": "Write to {name}…",
    "studio.pick.hello": "Agent made with Bird AI Studio",
    "studio.byline.by": "Bird agent",
    "studio.confirm.allow": "If you allow: Bird calls this tool once, on the MCP server, with the values shown.",
    "studio.confirm.deny": "If you deny: nothing is sent to the server and Bird tells you so.",
  },
};
