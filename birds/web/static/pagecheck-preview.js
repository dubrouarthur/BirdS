import { b64ToBytes, h, icon, t } from "./core.js";
import { shotLabel } from "./pagecheck.js";

// Bounded JPEGs only.
function jpeg(raw) {
  if (typeof raw !== "string" || raw.length > 300000 || raw.length % 4 || !/^\/9j\/[a-zA-Z0-9+/]+={0,2}$/.test(raw)) return;
  let b;
  try { b = b64ToBytes(raw); } catch { return; }
  if (b.at(-2) !== 255 || b.at(-1) !== 217) return;
  const word = i => b[i] * 256 + b[i + 1];
  let frame = false;
  for (let i = 2; i + 9 < b.length && b[i] === 255;) {
    const tag = b[i + 1], size = word(i + 2);
    if (size < 2 || i + 2 + size >= b.length - 2) return;
    if (tag === 218) return frame && size >= 8 && new Blob([b], { type: "image/jpeg" });
    if ([192, 193, 194].includes(tag)) {
      const w = word(i + 7), h = word(i + 5);
      if (frame || size < 11 || !w || !h || w > 1280 || h > 1600) return;
      frame = true;
    } else if (tag < 219 && tag !== 196) return;
    i += size + 2;
  }
}

export function captures(list) {
  const valid = new Map();
  for (const p of Array.isArray(list) ? list.slice(0, 4) : []) {
    if (![360, 1280].includes(p?.width) || !["light", "dark"].includes(p.scheme)) continue;
    let key = String(p.width) + (p.scheme === "dark" ? "-dark" : "");
    if (p.phase !== undefined) {
      if (p.phase !== "after" || key !== "1280") continue;
      key += "-after";
    }
    const blob = jpeg(p.jpeg);
    if (blob) valid.set(key, { key, blob, label: shotLabel(key) });
  }
  return [...valid.values()];
}

function picture(shot, failed) {
  const src = URL.createObjectURL(shot.blob);
  const release = () => URL.revokeObjectURL(src);
  return h("img", { alt: shot.label, src, onload: release, onerror: () => { release(); failed(); } });
}

export function activity(v, shots, measurements, visual) {
  const title = h("span");
  const strip = h("div", { class: "pc-strip" });
  const count = () => {
    // Reviewed images may outnumber thumbnails.
    const viewed = v.looked.length;
    const key = viewed ? (viewed === 1 ? "pc.one" : "pc.viewed") : (shots.length === 1 ? "pc.capture" : "pc.shots");
    title.textContent = shots.length ? t(key, { n: viewed || shots.length }) : t("pc.details");
  };
  count();
  for (const shot of shots) {
    const button = h("button", {
      type: "button", class: "pc-thumb" + (shot.key.startsWith("1280") ? " pc-wide" : ""),
      title: shot.label, "aria-haspopup": "dialog", "aria-label": t("pc.open", { shot: shot.label }),
      onclick: () => zoom(shot, button),
    });
    button.append(picture(shot, () => {
      button.remove();
      shots = shots.filter(s => s !== shot);
      count();
    }));
    if (shot.key === "1280-after") {
      button.classList.add("pc-after");
      button.append(shot.label);
    }
    strip.append(button);
  }
  const alert = v.defects?.length || v.status === "issues";
  return h("details", { class: "pc-activity", open: true },
    h("summary", {}, icon("image"), title, icon("chevron")),
    h("div", { class: "pc-thread" }, strip,
      h("details", { class: "pc-info" },
        h("summary", {}, alert && icon("alert"), v.status === "issues" ? v.title : t(alert ? "pc.title.issues" : "pc.details"), icon("chevron")),
        h("strong", { text: t("pc.visual") }),
        v.seen && h("p", { text: v.seen }), visual,
        h("strong", { text: t("pc.measures") }), measurements,
      ),
    ),
  );
}

function zoom(shot, back) {
  const dialog = h("dialog", { class: "pc-zoom", "aria-label": shot.label });
  const img = picture(shot, () => dialog.close());
  const pane = h("div", { class: "pc-pane", tabindex: 0, role: "region", "aria-label": shot.label }, img);
  const step = (key, name, delta) => h("button", {
    type: "button", "aria-label": t(key), title: t(key), onclick: () => scale(delta),
  }, icon(name));
  const less = step("pc.out", "minus", -1), more = step("pc.in", "plus", 1);
  const close = h("button", { type: "button", "aria-label": t("pc.close"), onclick: () => dialog.close() }, icon("cross"));
  function scale(delta) {
    const fit = Math.min(img.naturalWidth, pane.clientWidth), max = img.naturalWidth * 2;
    const previous = img.width;
    const width = Math.min(max, Math.max(fit, previous + delta * Math.ceil(img.naturalWidth / 2)));
    if (!fit || !previous) return;
    const x = pane.scrollLeft + Math.min(previous, pane.clientWidth) / 2;
    const y = pane.scrollTop + Math.min(img.height, pane.clientHeight) / 2;
    img.width = width;
    pane.scrollTo(x * width / previous - pane.clientWidth / 2, y * width / previous - pane.clientHeight / 2);
    less.disabled = width === fit;
    more.disabled = width === max;
  }
  const reset = () => { img.width = Math.min(img.naturalWidth, pane.clientWidth); scale(0); };
  dialog.addEventListener("keydown", e => {
    if (["+", "=", "-", "0"].includes(e.key) && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      if (e.key === "0") reset();
      else scale(e.key === "-" ? -1 : 1);
    }
  });
  dialog.addEventListener("click", e => { if (e.target === dialog) dialog.close(); });
  dialog.addEventListener("close", () => {
    window.removeEventListener("resize", reset);
    dialog.remove();
    if (back.isConnected && document.activeElement === document.body) back.focus({ preventScroll: true });
  });
  dialog.append(h("div", { class: "pc-bar" }, h("span", { text: shot.label }), less, more, close), pane);
  img.addEventListener("load", reset);
  window.addEventListener("resize", reset);
  document.body.append(dialog);
  dialog.showModal();
  pane.focus();
}
