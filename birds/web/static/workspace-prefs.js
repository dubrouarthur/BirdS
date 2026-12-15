// Hosted accounts start from their own settings. The browser's previous
// values are a baseline, never a payload. Rebase only actual edits on 409.
const path = "/api/workspace/prefs";
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const changes = (before, after) => Object.keys({ ...before, ...after }).filter(k => !same(before[k], after[k]));

// Only monotonically increasing counters, no ledger, identifiers or message
// metadata. Rebase this tab's increments when another device saves first.
function totals(now, base, remote) {
  if (!now?.totals?.since) return;
  const out = { v: 1, since: Math.min(now.totals.since, remote?.totals?.since || Infinity) };
  for (const group of ["real", "demo"]) {
    out[group] = {};
    for (const k of ["n", "energyN", "wh", "low", "high", "tokensIn", "tokensOut", "gpuS"]) {
      const n = obj => Number(obj?.totals?.[group]?.[k]) || 0;
      out[group][k] = n(remote) + Math.max(0, n(now) - n(base));
    }
  }
  return { totals: out };
}

export function preferences({ initial, read, apply, api, active, notify, metering }) {
  let base = initial, remote = {}, rev = null, queue = Promise.resolve();
  async function pull() {
    const r = await api(path);
    if (!active() || !r.ok || !Number.isInteger(r.data?.rev)) return false;
    const server = r.data.prefs || {}, patch = {};
    const dirty = changes(base, read());
    for (const k of changes(remote, server))
      if (!dirty.includes(k) && (k !== "footprint" || metering())) patch[k] = server[k] ?? null;
    if (Object.keys(patch).length) apply(patch);
    const after = read();
    for (const k of dirty) after[k] = base[k];
    base = after;
    rev = r.data.rev;
    remote = server;
    return true;
  }
  async function push(retry = true) {
    if (!changes(base, read()).length) return true;
    if (rev === null && !await pull()) return false;
    if (!active()) return;
    const before = read(), keys = changes(base, before);
    if (!keys.length) return;
    const prefs = { ...remote };
    for (const k of keys) {
      if (before[k] === undefined) delete prefs[k];
      else prefs[k] = before[k];
    }
    const counters = metering() && totals(before.footprint, base.footprint, remote.footprint);
    if (counters) prefs.footprint = counters;
    else delete prefs.footprint;
    const r = await api(path, { method: "PUT", keepalive: true, body: { base_rev: rev, updated: Date.now(), prefs } });
    if (!active()) return;
    if (r.status === 409 && retry && await pull()) return push(false);
    if (!r.ok || !Number.isInteger(r.data?.rev)) return false;
    remote = r.data.prefs || prefs;
    rev = r.data.rev;
    base = before;
    notify();
    return !changes(base, read()).length;
  }
  // Serialize loads and writes, including the final flush before sign-out.
  const run = fn => queue = queue.then(() => active() && fn()).catch(() => false);
  return { pull: () => run(pull), push: () => run(push) };
}
