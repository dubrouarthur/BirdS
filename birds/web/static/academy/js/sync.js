// The server's cookie selects the account. Never select one from browser storage, the URL or an OAuth result.
import * as P from "./progress.js";

export const submissionId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join("");

export async function request(url, method = "GET", data) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), method === "GET" ? 4500 : 15000);
  try {
    const response = await fetch(url, {
      method, credentials: "same-origin", redirect: "error", cache: "no-store", signal: controller.signal,
      headers: data ? { "Content-Type": "application/json" } : {},
      body: data ? JSON.stringify(data) : undefined,
    });
    const body = await response.json().catch(() => null);
    return { status: response.status, body };
  } catch {
    return { status: 0 };
  } finally {
    clearTimeout(timer);
  }
}

const API = "/api/academy/progress";
const key = (account) => `bird.academy.user:${account}`;
const valid = (value) => value?.signed_in === true && typeof value.account === "string" && value.account.length > 0 &&
  Number.isSafeInteger(value.rev) && Number.isSafeInteger(value.epoch) && value.progress?.v === 1;
const hasWork = (p) => !!(Object.keys(p.seen).length || p.done.length || Object.keys(p.receipts).length);

/** Serialize requests. A pending edit is attached to one opaque account and reset epoch, even after a reload.
 *  notify() updates status only. notify(true) means the visible page should pick up a new snapshot. */
export class ProgressSync {
  constructor(kv, notify, call = request) {
    this.kv = kv;
    this.call = call;
    this.notify = notify;
    this.progress = P.read(kv);
    this.options = {};
    this.session = null;
    this.pending = this.offline = this.busy = this.localError = false;
  }

  get scope() {
    return this.session ? `${this.session.account}:${this.session.epoch}` : "";
  }

  get hasGuest() {
    return !!this.session && hasWork(P.read(this.kv));
  }

  cache() {
    if (!this.session) {
      this.localError = !P.save(this.kv, this.progress);
      return;
    }
    const { account, epoch } = this.session;
    try {
      this.kv.set(key(account), JSON.stringify({ epoch, pending: this.pending, data: P.serialize(this.progress) }));
      this.localError = false;
    } catch {
      this.localError = true;
    }
  }

  apply(body, replay) {
    const { account, rev, epoch } = body;
    if (this.session?.account !== account || this.session.epoch !== epoch) {
      let cached;
      try { cached = JSON.parse(this.kv.get(key(account))); } catch { /* empty or unavailable */ }
      this.progress = cached?.epoch === epoch ? P.parse(cached.data) : P.empty();
      replay = cached?.epoch === epoch && cached.pending === true;
    }
    this.session = { account, rev, epoch };
    this.pending = replay;
    // A second interaction can occur while a conflict or an in-flight edit is retried.
    // Keep references held by the active lesson live until the whole batch has completed.
    Object.assign(this.progress, P.reconcile(this.progress, body.progress, replay, account));
    this.cache();
  }

  guest(options) {
    if (this.session) {
      this.session = null;
      this.progress = P.read(this.kv);
      this.pending = this.localError = false;
    }
    this.options = options;
  }

  async load() {
    const { status, body } = await this.call(API);
    this.offline = status !== 200;
    if (status === 200 && valid(body)) this.apply(body, this.pending);
    else if (status === 200 && body?.signed_in === false) this.guest(body);
    else this.offline = true;
  }

  finish(changed) {
    this.busy = false;
    this.notify(changed);
    if (this.followUp) {
      const done = this.followUp.resolve;
      this.followUp = null;
      this.refresh().then(done);
    }
  }

  async refresh() {
    if (this.busy) {
      if (!this.followUp) {
        this.followUp = {};
        this.followUp.promise = new Promise((resolve) => { this.followUp.resolve = resolve; });
      }
      return this.followUp.promise;
    }
    const before = P.serialize(this.progress), scope = this.scope;
    const available = !this.offline && this.options.enabled;
    this.busy = true;
    await this.load();
    this.finish(before !== P.serialize(this.progress) || scope !== this.scope ||
      available !== (!this.offline && this.options.enabled));
    if (!this.offline && this.pending) await this.flush();
  }

  save() {
    this.pending = !!this.session;
    this.cache();
    this.notify();
    return this.flush();
  }

  async write(method) {
    const data = { ...this.session };
    if (method === "PUT") data.progress = P.shared(this.progress);
    const { status, body } = await this.call(API, method, data);
    if (status === 401 || status === 403) {
      this.guest({});
      this.notify(true); // stop showing the previous account before asking who is signed in now
      await this.load();
      return "changed";
    }
    if (![200, 409].includes(status) || !valid(body) || body.account !== data.account) {
      this.offline = true;
      return "failed";
    }
    this.offline = false;
    const reset = data.epoch !== body.epoch;
    // The local state can change while the request is in flight. Replay those edits only on the same epoch.
    this.apply(body, (method === "PUT" && status === 409) || this.pending);
    if (reset) return method === "DELETE" && status === 200 ? "ok" : "changed";
    return status === 409 ? "conflict" : "ok";
  }

  async flush() {
    if (!this.pending || this.busy) return;
    this.busy = true;
    let redraw = false, conflicts = 0;
    while (this.pending) {
      this.pending = false;
      const result = await this.write("PUT");
      if (result === "changed") { redraw = true; break; }
      if (result === "failed") {
        this.pending = true;
        this.cache();
        break;
      }
      if (result === "conflict") {
        redraw = true;
        if (++conflicts >= 3) { this.offline = true; break; }
      }
    }
    this.finish(redraw);
  }

  // This device may be shared. Import is always requested explicitly after sign-in.
  async importGuest() {
    if (this.busy || !this.hasGuest) return false;
    const scope = this.scope;
    const guest = P.read(this.kv);
    this.progress = P.reconcile({
      ...guest, ...this.progress, check: { ...guest.check, ...this.progress.check },
      pledges: this.progress.pledges.length ? this.progress.pledges : guest.pledges,
      cert: this.progress.cert || guest.cert, award: this.progress.award,
      certificates: { ...guest.certificates, ...this.progress.certificates },
    }, guest, true, this.session.account);
    await this.save();
    if (this.scope !== scope || this.pending || this.offline || this.localError) return false;
    if (P.serialize(P.read(this.kv)) !== P.serialize(guest) || !P.clear(this.kv)) return false;
    this.notify(true);
    return true;
  }

  async reset() {
    if (this.busy) return false;
    if (!this.session) {
      if (!P.clear(this.kv)) return false;
      this.progress = P.empty();
      this.localError = false;
      this.notify(true);
      return true;
    }
    this.busy = true;
    const result = await this.write("DELETE");
    this.finish(result !== "failed");
    return result === "ok" && !this.localError;
  }
}
