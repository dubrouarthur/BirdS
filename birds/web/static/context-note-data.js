// « Contexte résumé »: what the server did with a long conversation's earliest turns (birds/harness/history.py,
// birds/harness/compaction.py), read from the turn's usage event: counts only, never a text written by the model.
// Pure (no DOM), tested by tests/js/context-note.test.mjs. FR first, EN parity.

export const CONTEXT_STRINGS = {
  fr: {
    "cn.badge": "Contexte résumé",
    "cn.aria": "Pourquoi le début de la conversation est résumé",
    "cn.title": "Contexte résumé",
    "cn.turns.one": "Le premier échange est résumé pour que Bird reste rapide.",
    "cn.turns": "Les {n} premiers échanges sont résumés pour que Bird reste rapide.",
    "cn.facts.one": "1 fait retenu par Bird, vérifié dans la conversation.",
    "cn.facts": "{n} faits retenus par Bird (chiffres, noms, dates), vérifiés dans la conversation.",
    "cn.extract": "Bird garde l'essentiel de chaque échange : vos demandes, les fichiers, les sources et les chiffres.",
    "cn.saved": "Environ {n} jetons de moins à chaque message : moins d'énergie, des réponses plus rapides.",
    "cn.kept": "Tous les échanges restent affichés ici, en entier.",
    "cn.close": "Fermer",
    "cn.meter.name": "Mémoire de la conversation",
    "cn.meter.pct": "\u202f%",
    "cn.meter.label": "Conversation longue : les premiers échanges seront résumés",
    "cn.meter.label.done": "Conversation longue : les premiers échanges sont résumés",
    "cn.meter.value": "{p}\u202f% de la mémoire de conversation utilisée",
    "cn.meter.soon": "Au-delà, Bird résume les premiers échanges pour rester rapide et dans le contexte du modèle.",
  },
  en: {
    "cn.badge": "Context summarised",
    "cn.aria": "Why the start of the conversation is summarised",
    "cn.title": "Context summarised",
    "cn.turns.one": "The first exchange is summarised so Bird stays fast.",
    "cn.turns": "The first {n} exchanges are summarised so Bird stays fast.",
    "cn.facts.one": "1 fact kept by Bird, checked against the conversation.",
    "cn.facts": "{n} facts kept by Bird (figures, names, dates), checked against the conversation.",
    "cn.extract": "Bird keeps the essentials of each exchange: your requests, the files, the sources and the figures.",
    "cn.saved": "About {n} fewer tokens with each message: less energy, faster answers.",
    "cn.kept": "Every exchange stays shown here, in full.",
    "cn.close": "Close",
    "cn.meter.name": "Conversation memory",
    "cn.meter.pct": "%",
    "cn.meter.label": "Long conversation: the earliest exchanges will be summarised",
    "cn.meter.label.done": "Long conversation: the earliest exchanges are summarised",
    "cn.meter.value": "{p}% of the conversation memory used",
    "cn.meter.soon": "Beyond that, Bird summarises the earliest exchanges to stay fast and within the model's context.",
  },
};

const int = (v) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Math.floor(Number(v)) : 0);

/** What the note says about a turn, from its usage event's ``history`` (server stats), or null when nothing was
 * summarised. {turns, facts, saved}: dropped turns, facts kept by the model, tokens saved per message (rounded). */
export function contextInfo(usage) {
  const hist = usage && typeof usage === "object" ? usage.history : null;
  if (!hist || typeof hist !== "object") return null;
  const turns = int(hist.dropped_turns);
  if (!turns) return null;
  const facts = hist.summary === "facts" ? int(hist.facts) : 0;
  const full = int(hist.full_tokens_est);
  const kept = int(hist.history_tokens_est);
  const raw = full > kept ? full - kept : 0;
  const saved = raw >= 1000 ? Math.round(raw / 100) * 100 : raw >= 100 ? Math.round(raw / 10) * 10 : 0;
  return { turns, facts, saved };
}

/** The popover's lines, in order: what was summarised, what was kept, what it saves, that nothing is hidden. */
export function contextLines(info, tr, num = String) {
  if (!info) return [];
  const out = [info.turns === 1 ? tr("cn.turns.one") : tr("cn.turns", { n: num(info.turns) })];
  if (info.facts) out.push(info.facts === 1 ? tr("cn.facts.one") : tr("cn.facts", { n: num(info.facts) }));
  else out.push(tr("cn.extract"));
  if (info.saved) out.push(tr("cn.saved", { n: num(info.saved) }));
  out.push(tr("cn.kept"));
  return out;
}

/** The composer's context meter shows from this share of the history budget on, never below (a sober screen). */
export const METER_FROM = 0.6;

/** The share of the history budget the conversation uses, from the last turn's usage event (``history``: the
 * server's ``history_tokens_est`` and ``budget``, birds/harness/history.py), or null below METER_FROM or without
 * them. {pct: 0-100 (capped), share: the raw ratio, summarised: earliest turns already summarised}. */
export function contextMeter(usage) {
  const hist = usage && typeof usage === "object" ? usage.history : null;
  if (!hist || typeof hist !== "object") return null;
  const budget = int(hist.budget);
  if (!budget) return null;
  const share = int(hist.history_tokens_est) / budget;
  if (!(share >= METER_FROM)) return null;
  return { pct: Math.min(100, Math.round(share * 100)), share, summarised: int(hist.dropped_turns) > 0 };
}

/** What the meter says: its accessible name, its label (title and panel heading), its value line, and the panel's
 * lines (what was summarised when it was, else what happens next), in the page's language through ``tr``. */
export function meterText(m, tr, info = null, num = String) {
  if (!m) return null;
  const value = tr("cn.meter.value", { p: num(m.pct) });
  const lines = info ? contextLines(info, tr, num) : [tr("cn.meter.soon"), tr("cn.extract"), tr("cn.kept")];
  return { name: tr("cn.meter.name"), label: tr(m.summarised ? "cn.meter.label.done" : "cn.meter.label"), value, lines };
}
