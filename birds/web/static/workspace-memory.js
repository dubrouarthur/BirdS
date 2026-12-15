// Editor loaded when account settings open. The chat can refresh memory independently.
import { $, announce, button, h, icon, state, t, toast } from "./core.js";
import * as D from "./sync-data.js";

export function memoryEditor({ ws, api, refreshMemory, provenanceText }) {
  let memEditing = null; // id being edited, or "new"
  let memError = "";

  async function loadMemory() {
    const { ok, data } = await api("/api/workspace/memory");
    if (ok) ws.memory = data;
    paintMemory();
  }

  function paintMemory(el = $("settings-memory")) {
    if (!el) return;
    const info = ws.info?.memory || {};
    const mem = ws.memory || { items: [], ...info };
    const on = !!info.on;
    const items = on ? mem.items || [] : [];
    const sw = h("input", {
      type: "checkbox",
      id: "mem-on",
      role: "switch",
      checked: on,
      "aria-describedby": "ws-mem-switch-hint",
      onchange: async (e) => {
        const yes = e.target.checked;
        if (!yes && items.length) {
          // never a silent erase (audit 02/12): ask inline, with « pause » as the gentler way out
          e.target.checked = true;
          memEditing = "off";
          paintMemory();
          $("ws-mem-off-go")?.focus();
          return;
        }
        if (!yes) return turnMemoryOff();
        // switched back on while the erase is still waiting: that is an « Annuler », not a new consent (else the
        // waiting erase would land 8 s later and turn memory off behind the person's back)
        if (offUndo) return offUndo();
        const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { memory: true, v: 1 } });
        if (!ok) return toast(t("ws.err"), "error");
        ws.info = { ...ws.info, ...data };
        ws.memory = null;
        loadMemory();
        paintMemory();
        $("mem-on")?.focus();
      },
    });
    const parts = [
      h("h3", { id: "ws-mem-title", text: t("ws.mem.title") }),
      h("label", { class: "check ws-switch" }, sw, h("span", null, h("span", { class: "check-title", text: t("ws.mem.switch") }), h("span", { class: "hint", id: "ws-mem-switch-hint", text: t(on ? "ws.mem.switch.hint" : "ws.mem.switch.off") }))),
    ]; // prettier-ignore
    if (memEditing === "off" && on)
      parts.push(
        h(
          "div",
          { class: "ws-inline", role: "group", "aria-labelledby": "ws-mem-off-q" },
          h("p", { id: "ws-mem-off-q", class: "ws-inline-q", text: t(items.length === 1 ? "ws.mem.off.ask.one" : "ws.mem.off.ask", { n: items.length }) }),
          button("btn-danger-solid", "", t("ws.mem.off.go"), () => turnMemoryOff(), { id: "ws-mem-off-go", "data-act": "mem-off-go" }),
          mem.paused ? null : button("btn-outline", "pause", t("ws.mem.off.pause"), () => ((memEditing = null), pauseAll(true)), { "data-act": "mem-off-pause" }),
          button("btn-quiet", "", t("ws.cancel"), () => ((memEditing = null), paintMemory(), $("mem-on")?.focus()), { "data-act": "mem-off-cancel" }),
        ),
      ); // prettier-ignore
    if (on) {
      const c = D.memoryCounts(items);
      const days = D.ageDays(mem.last_run);
      const when = days === null ? "" : days === 0 ? t("ws.now.min") : days === 1 ? t("ws.now.day") : t("ws.now.days", { n: days });
      const status = mem.paused
        ? t("ws.mem.paused.banner")
        : !items.length
          ? t("ws.mem.empty")
          : t(c.n === 1 ? "ws.mem.status.one" : "ws.mem.status", { when: when || t("ws.now.min"), n: c.n });
      parts.push(h("p", { class: `ws-status${mem.paused ? " is-paused" : ""}`, role: "status", text: status }));
      if (items.length)
        parts.push(
          h(
            "div",
            { class: `ws-list${mem.paused ? " is-paused" : ""}` },
            h("h4", { class: "ws-sub", text: t("ws.mem.list") }),
            h("p", { class: "hint ws-list-hint", text: t("ws.mem.list.hint") }),
            ...D.memoryGroups(items).map(groupBlock),
          ),
        ); // prettier-ignore
      if (memEditing === "new") parts.push(noteForm(null));
      const manualOk = info.manual_ok !== false && !mem.paused;
      const why = mem.paused ? "ws.mem.now.paused" : !manualOk ? "ws.mem.now.wait" : "ws.mem.now.once";
      parts.push(
        h(
          "div",
          { class: "ws-mem-actions" },
          memEditing !== "new" && items.length < D.MEMORY_MAX.items
            ? button("btn-outline btn-small", "plus", t("ws.mem.add"), () => ((memEditing = "new"), (memError = ""), paintMemory(), $("ws-note-text")?.focus()), { "data-act": "mem-add" })
            : null,
          button(`${items.length ? "btn-outline" : "btn-primary"} btn-small`, "retry", t(ws.memBusy ? "ws.mem.now.running" : "ws.mem.now"), () => refreshMemory(true), { disabled: !manualOk || ws.memBusy, "aria-describedby": "ws-mem-wait", "data-act": "mem-now" }),
          items.length || mem.paused
            ? button("btn-quiet btn-small", mem.paused ? "play" : "pause", t(mem.paused ? "ws.mem.resume.all" : "ws.mem.pause.all"), () => pauseAll(), { "aria-pressed": String(!!mem.paused), "data-act": "mem-pause" })
            : null,
          items.length ? button("btn-quiet btn-small btn-danger", "trash", t("ws.mem.clear"), () => ((memEditing = "clear"), paintMemory(), $("ws-mem-clear-go")?.focus()), { "data-act": "mem-clear" }) : null,
        ),
        h("p", { class: "hint", id: "ws-mem-wait", text: t(why) }),
      ); // prettier-ignore
      if (memEditing === "clear")
        parts.push(
          h(
            "div",
            { class: "ws-inline", role: "group", "aria-labelledby": "ws-mem-clear-q" },
            h("p", { id: "ws-mem-clear-q", class: "ws-inline-q", text: t("ws.mem.clear.ask") }),
            button("btn-danger-solid", "", t("ws.mem.clear"), clearMemory, { id: "ws-mem-clear-go" }),
            button("btn-outline", "", t("ws.cancel"), () => ((memEditing = null), paintMemory())),
          ),
        ); // prettier-ignore
    }
    parts.push(h("p", { class: "pz-safe" }, icon("shield"), h("span", { text: t("ws.mem.safe") })));
    el.replaceChildren(...parts.filter(Boolean));
  }

  // Delay erasure for undo, flushing on exit.
  let offPending = null;
  let offUndo = null;
  function turnMemoryOff() {
    const before = { info: ws.info?.memory, memory: ws.memory };
    memEditing = null;
    ws.info = { ...ws.info, memory: { ...(ws.info?.memory || {}), on: false } };
    ws.memory = { items: [] };
    paintMemory();
    $("mem-on")?.focus();
    const send = async () => {
      if (offPending !== send) return;
      offPending = offUndo = null;
      window.removeEventListener("pagehide", send);
      const { ok, data } = await api("/api/workspace/consent", { method: "POST", body: { memory: false, v: 1 }, keepalive: true });
      if (ok && data) ws.info = { ...ws.info, ...data };
      else {
        ws.info = { ...ws.info, memory: before.info };
        ws.memory = before.memory;
        toast(t("ws.err"), "error");
      }
      paintMemory();
    };
    offPending = send;
    window.addEventListener("pagehide", send);
    const timer = setTimeout(send, 8000);
    const undo = () => {
      if (offPending !== send) return;
      offPending = offUndo = null;
      clearTimeout(timer);
      window.removeEventListener("pagehide", send);
      ws.info = { ...ws.info, memory: before.info };
      ws.memory = before.memory;
      paintMemory();
      $("mem-on")?.focus();
    };
    offUndo = undo;
    toast(t("ws.mem.off.done"), "ok", { ms: 8000, action: { label: t("act.undo"), run: undo } });
  }

  function groupBlock(g) {
    return h(
      "div",
      { class: "ws-group" },
      h("h5", { class: "ws-group-title", text: t(`ws.mem.kind.${g.kind}`) }),
      h("ul", { class: "ws-notes" }, g.items.map((it) => (memEditing === it.id ? h("li", { class: "ws-note ws-note-editing" }, noteForm(it)) : noteRow(it)))),
    );
  }

  function noteRow(it) {
    const paused = it.status === "paused";
    return h(
      "li",
      { class: `ws-note${paused ? " is-paused" : ""}`, "data-note": it.id },
      h(
        "div",
        { class: "ws-note-text" },
        h("span", { class: "ws-note-body", text: it.text }),
        paused ? h("span", { class: "ws-chip ws-chip-paused", text: t("ws.mem.chip.paused") }) : null,
        it.source === "you" ? h("span", { class: "ws-chip ws-chip-you", text: t("ws.mem.by.you") }) : null,
        provenanceText(it) ? h("span", { class: "ws-note-prov", text: provenanceText(it) }) : null,
      ),
      h(
        "div",
        { class: "ws-note-acts" },
        button("btn-quiet btn-icon btn-small", "edit", t("ws.mem.edit.aria", { text: it.text }), () => ((memEditing = it.id), (memError = ""), paintMemory(), $("ws-note-text")?.focus())),
        button("btn-quiet btn-icon btn-small", paused ? "play" : "pause", t(paused ? "ws.mem.resume.aria" : "ws.mem.pause.aria", { text: it.text }), () => saveNote({ ...it, status: paused ? "on" : "paused" }), { "aria-pressed": String(paused) }),
        button("btn-quiet btn-icon btn-small btn-danger", "trash", t("ws.mem.delete.aria", { text: it.text }), () => deleteNote(it)),
      ),
    ); // prettier-ignore
  }

  function noteForm(it) {
    const kind = h(
      "select",
      { id: "ws-note-kind" },
      D.MEMORY_KINDS.map((k) => h("option", { value: k, selected: (it?.kind || "role") === k }, t(`ws.mem.kind.${k}`))),
    );
    const count = h("span", { class: "ws-count num", "aria-hidden": "true" });
    const text = h("input", {
      id: "ws-note-text",
      type: "text",
      maxlength: String(D.MEMORY_MAX.text),
      placeholder: t("ws.mem.add.ph"),
      value: it?.text || "",
      "aria-invalid": memError ? "true" : null,
      "aria-describedby": memError ? "ws-note-error" : null,
    });
    const sync = () => (count.textContent = `${text.value.length} / ${D.MEMORY_MAX.text}`);
    text.addEventListener("input", sync);
    sync();
    const save = () => text.value.trim() && saveNote({ id: it?.id || D.newNoteId(), kind: kind.value, text: text.value.trim(), status: it?.status || "on" });
    text.addEventListener("keydown", (e) => {
      if (e.key === "Enter") (e.preventDefault(), save());
      if (e.key === "Escape") (e.preventDefault(), e.stopPropagation(), (memEditing = null), (memError = ""), paintMemory());
    });
    return h(
      "div",
      { class: "ws-note-form" },
      h("label", { class: "ws-field ws-field-kind" }, h("span", { class: "ws-field-label", text: t("ws.mem.add.kind") }), kind),
      h(
        "div",
        { class: "ws-field ws-field-text" },
        h("label", { class: "ws-field-label", for: "ws-note-text", text: t("ws.mem.add.text") }),
        h("div", { class: "ws-note-input" }, text, count),
        memError ? h("p", { class: "ws-error", id: "ws-note-error", role: "alert", text: t(memError) }) : null,
      ),
      h(
        "div",
        { class: "ws-note-form-acts" },
        button("btn-primary btn-small", "", t("ws.mem.save"), save, { "data-act": "mem-save" }),
        button("btn-quiet btn-small", "", t("ws.cancel"), () => ((memEditing = null), (memError = ""), paintMemory())),
      ),
    );
  }

  async function saveNote(it) {
    const { ok, status, data } = await api(`/api/workspace/memory/items/${encodeURIComponent(it.id)}`, {
      method: "PUT",
      body: { kind: it.kind, text: it.text, status: it.status, lang: state.prefs.lang === "en" ? "en" : "fr" },
    });
    if (!ok) {
      const code = data?.detail?.code;
      memError = status === 422 && ["sensitive", "instruction", "too_long"].includes(code) ? `ws.mem.${code}` : status === 409 ? "ws.mem.limit" : "ws.err";
      if (memEditing === null) memEditing = it.id; // a row action that failed shows its form with the reason
      paintMemory();
      $("ws-note-text")?.focus();
      return false;
    }
    memEditing = null;
    memError = "";
    const items = (ws.memory?.items || []).filter((x) => x.id !== it.id);
    ws.memory = { ...(ws.memory || {}), items: [...items, data.item] };
    paintMemory();
    document.querySelector(`[data-note="${CSS.escape(it.id)}"] button`)?.focus();
    return true;
  }

  async function deleteNote(it) {
    const rows = [...document.querySelectorAll("#settings-memory [data-note]")].map((x) => x.dataset.note);
    const at = rows.indexOf(it.id);
    const next = rows[at + 1] || rows[at - 1] || null;
    const { ok } = await api(`/api/workspace/memory/items/${encodeURIComponent(it.id)}`, { method: "DELETE" });
    if (!ok) return toast(t("ws.err"), "error");
    ws.memory = { ...ws.memory, items: (ws.memory?.items || []).filter((x) => x.id !== it.id) };
    paintMemory();
    const target = next && document.querySelector(`[data-note="${CSS.escape(next)}"] button`);
    (target || $("mem-on"))?.focus();
    toast(t("ws.mem.deleted"), "ok", { ms: 8000, action: { label: t("act.undo"), run: () => saveNote(it) } });
  }

  async function pauseAll(force) {
    const paused = force === undefined ? !ws.memory?.paused : force;
    const { ok, data } = await api("/api/workspace/memory/pause", { method: "POST", body: { paused } });
    if (!ok) return toast(t("ws.err"), "error");
    ws.memory = { ...ws.memory, paused: data.paused };
    ws.info = { ...ws.info, memory: { ...ws.info.memory, paused: data.paused } };
    paintMemory();
    if (force) toast(t("ws.mem.paused.done"), "ok");
    document.querySelector('[data-act="mem-pause"]')?.focus();
  }

  async function clearMemory() {
    const { ok } = await api("/api/workspace/memory", { method: "DELETE" });
    if (!ok) return toast(t("ws.err"), "error");
    memEditing = null;
    ws.memory = { ...ws.memory, items: [] };
    announce(t("ws.mem.cleared"));
    paintMemory();
    $("mem-on")?.focus();
  }

  return { loadMemory, paintMemory };
}
