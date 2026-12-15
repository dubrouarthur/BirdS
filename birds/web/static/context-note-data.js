// « Contexte résumé »: what the server did with a long conversation's earliest turns (birds/harness/history.py,
// birds/harness/compaction.py), read from the turn's usage event: counts only, never a text written by the model.
// Pure (no DOM), tested by tests/js/context-note.test.mjs. FR first, EN parity.

export const CONTEXT_STRINGS = {
  fr: {
    "cn.badge": "Contexte résumé",
    "cn.aria": "Pourquoi le début de la conversation est résumé",
    "cn.turns.one": "Bird a résumé le premier échange.",
    "cn.turns": "Bird a résumé les {n} premiers échanges.",
    "cn.facts.one": "1 fait retenu par Bird, vérifié dans la conversation.",
    "cn.facts": "{n} faits retenus par Bird (chiffres, noms, dates), vérifiés dans la conversation.",
    "cn.extract": "Le résumé reprend vos demandes et les références utiles au projet.",
    "cn.saved": "Le résumé a réduit l’historique envoyé d’environ {n} jetons pour cette réponse.",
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
    "cn.turns.one": "Bird summarised the first exchange.",
    "cn.turns": "Bird summarised the first {n} exchanges.",
    "cn.facts.one": "1 fact kept by Bird, checked against the conversation.",
    "cn.facts": "{n} facts kept by Bird (figures, names, dates), checked against the conversation.",
    "cn.extract": "The summary includes your requests and relevant project references.",
    "cn.saved": "The summary reduced the history sent for this reply by about {n} tokens.",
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
 * summarised. {turns, facts, saved}: dropped turns, facts kept by the model, estimated net history reduction for this reply (rounded). */
export function contextInfo(usage) {
  const hist = usage && typeof usage === "object" ? usage.history : null;
  if (!hist || typeof hist !== "object") return null;
  const turns = int(hist.dropped_turns);
  if (!turns) return null;
  const facts = hist.summary === "facts" ? int(hist.facts) : 0;
  const full = int(hist.full_tokens_est);
  const kept = int(hist.history_tokens_est);
  // The summary is included in the system message, outside the history meter.
  // Older receipts did not measure it. Never claim the whole dropped text as a saving.
  const summary = int(hist.summary_tokens_est);
  const raw = summary && kept ? Math.max(0, full - kept - summary) : 0;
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
