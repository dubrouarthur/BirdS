// Learning widgets (docs/ACADEMY.md § 5): classifier, neural-toy, tokenizer, next-word, context-bucket, size-slider,
// bias-sort, calibration. Each one has a pure core exported for tests/js/academy-widgets.test.mjs; every figure that is
// not computed from the learner's own input is labelled illustrative.

import { FLOPS } from "../../footprint-data.js";
import { button, clamp, h, illustrative, live, num, prompt, s, sourceLine, strings, tr } from "./kit.js";

export const STR = {
  fr: {
    addAs: "Ajouter des exemples de la classe :", cursor: (x, y) => `Curseur : ${x}, ${y}`, reset: "Réinitialiser",
    mystery: (c) => `Le point mystère est classé : ${c}.`, added: (c, x, y) => `Exemple « ${c} » ajouté en ${x}, ${y}.`,
    counts: (a, b, c, d) => `${a} : ${b} exemple(s) ; ${c} : ${d} exemple(s).`, keys: "Flèches : déplacer le curseur · Entrée : ajouter",
    input: (x) => `Entrée : ${x}`, weight: (a, b) => `Poids ${a} → ${b}`, learned: "Poids appris", zero: "Tout à zéro",
    out: (p, x) => `${p} % : ${x}`, hidden: (i) => `Neurone caché ${i}`,
    text: "Votre texte", tokens: (n) => `${n} jeton(s)`, chars: (n) => `${n} caractère(s)`, ratio: (r) => `≈ ${r} caractères par jeton`,
    approx: "Approximation pédagogique : le découpage réel de Bird diffère.",
    temp: "Température", draw: "Tirer le mot suivant", drawn: (w) => `Mot tiré : ${w}`, history: "Tirages :", clear: "Effacer",
    prob: (w, p) => `${w} : ${p} %`,
    capacity: (u, c) => `${u} / ${c} jetons dans la fenêtre`, addMsg: "Ajouter un message", summarize: "Résumer les anciens",
    out_of: "Sorti de la fenêtre", summary: "Résumé des premiers échanges", full: "La conversation est complète.",
    params: "Taille du modèle (paramètres)", perWord: (x) => `≈ ${x} opérations par mot produit`, bn: (x) => `${x} milliards`,
    vs1: (r) => `${r} fois le calcul d'un modèle d'un milliard de paramètres, à chaque mot.`,
    include: "Dans le jeu d'entraînement", train: "Le « modèle » compte les candidatures retenues de chaque groupe",
    rate: (g, p) => `${g} : ${p} % retenu(e)s dans le jeu`, predict: (g, p) => `Prédiction pour ${g} : ${p} %`,
    balance: "Rééquilibrer le jeu", all: "Tout inclure", gap: (p) => `Écart entre groupes : ${p} points`,
    hired: "retenu(e)", rejected: "non retenu(e)",
    confidence: "Votre confiance", yes: "Vrai", no: "Faux", score: "Calculer mon score",
    brier: (b) => `Score de Brier : ${b} (0 = parfait, 0,25 = toujours 50 %)`,
    over: "Vous êtes plus sûr(e) de vous que vos réponses ne le justifient : c'est le piège des modèles trop assurés.",
    under: "Vous vous sous-estimez : vos réponses sont meilleures que votre confiance.",
    calibrated: "Votre confiance suit bien votre exactitude : vous êtes bien calibré(e).",
    acc: (a, c) => `Exactitude ${a} % · confiance moyenne ${c} %`,
  },
  en: {
    addAs: "Add examples of class:", cursor: (x, y) => `Cursor: ${x}, ${y}`, reset: "Reset",
    mystery: (c) => `The mystery point is classified: ${c}.`, added: (c, x, y) => `Example "${c}" added at ${x}, ${y}.`,
    counts: (a, b, c, d) => `${a}: ${b} example(s); ${c}: ${d} example(s).`, keys: "Arrows: move the cursor · Enter: add",
    input: (x) => `Input: ${x}`, weight: (a, b) => `Weight ${a} → ${b}`, learned: "Learned weights", zero: "All to zero",
    out: (p, x) => `${p} %: ${x}`, hidden: (i) => `Hidden neuron ${i}`,
    text: "Your text", tokens: (n) => `${n} token(s)`, chars: (n) => `${n} character(s)`, ratio: (r) => `≈ ${r} characters per token`,
    approx: "Teaching approximation: Bird's real tokenisation differs.",
    temp: "Temperature", draw: "Draw the next word", drawn: (w) => `Word drawn: ${w}`, history: "Draws:", clear: "Clear",
    prob: (w, p) => `${w}: ${p} %`,
    capacity: (u, c) => `${u} / ${c} tokens in the window`, addMsg: "Add a message", summarize: "Summarise the oldest",
    out_of: "Out of the window", summary: "Summary of the first exchanges", full: "The conversation is complete.",
    params: "Model size (parameters)", perWord: (x) => `≈ ${x} operations per word produced`, bn: (x) => `${x} billion`,
    vs1: (r) => `${r} times the computation of a one-billion-parameter model, for every word.`,
    include: "In the training set", train: "The \"model\" counts the accepted applications of each group",
    rate: (g, p) => `${g}: ${p} % accepted in the set`, predict: (g, p) => `Prediction for ${g}: ${p} %`,
    balance: "Rebalance the set", all: "Include everything", gap: (p) => `Gap between groups: ${p} points`,
    hired: "accepted", rejected: "not accepted",
    confidence: "Your confidence", yes: "True", no: "False", score: "Compute my score",
    brier: (b) => `Brier score: ${b} (0 = perfect, 0.25 = always 50 %)`,
    over: "You are more confident than your answers justify: the trap of overconfident models.",
    under: "You underestimate yourself: your answers are better than your confidence.",
    calibrated: "Your confidence follows your accuracy well: you are well calibrated.",
    acc: (a, c) => `Accuracy ${a} % · average confidence ${c} %`,
  },
};

// ------------------------------------------------------------------ classifier

/** Pure: the centre (mean position) of each class. */
export function centroids(points) {
  const acc = {};
  for (const [x, y, c] of points) {
    acc[c] = acc[c] || [0, 0, 0];
    acc[c][0] += x;
    acc[c][1] += y;
    acc[c][2] += 1;
  }
  return Object.fromEntries(Object.entries(acc).map(([c, [x, y, n]]) => [c, [x / n, y / n]]));
}

/** Pure: the class of the nearest centre, distances measured on axes scaled to [0, 1]. */
export function classify([x, y], cents, xMax = 1, yMax = 1) {
  let best = null;
  let bestD = Infinity;
  for (const [c, [cx, cy]] of Object.entries(cents)) {
    const d = ((x - cx) / xMax) ** 2 + ((y - cy) / yMax) ** 2;
    if (d < bestD) [best, bestD] = [c, d];
  }
  return best;
}

function classifier(el, props, ctx, t) {
  const lang = ctx.lang;
  const W = 320;
  const H = 220;
  const xMax = props.xMax || 10;
  const yMax = props.yMax || 100;
  const classes = props.classes || [{ id: "a", label: "A" }, { id: "b", label: "B" }];
  const name = Object.fromEntries(classes.map((c) => [c.id, tr(c.label, lang)]));
  const initial = (props.points || []).map((p) => [...p]);
  let points = initial.map((p) => [...p]);
  let current = classes[0].id;
  let cur = [Math.round(xMax / 2), Math.round(yMax / 2)];
  const mystery = props.mystery || [xMax / 2, yMax / 2];
  const say = live(el);
  const px = (x) => 30 + (x / xMax) * (W - 40);
  const py = (y) => H - 26 - (y / yMax) * (H - 36);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "aw-plane", tabindex: "0", role: "application",
    "aria-label": `${tr(props.x, lang)} / ${tr(props.y, lang)}. ${t("keys")}` });
  const status = h("p", { class: "aw-result" });
  const draw = () => {
    const cents = centroids(points);
    const cells = [];
    const N = 16;
    const M = 11;
    for (let i = 0; i < N; i++)
      for (let j = 0; j < M; j++) {
        const x = ((i + 0.5) / N) * xMax;
        const y = ((j + 0.5) / M) * yMax;
        const c = classify([x, y], cents, xMax, yMax);
        cells.push(s("rect", { x: px((i / N) * xMax), y: py(((j + 1) / M) * yMax), width: (W - 40) / N + 0.5, height: (H - 36) / M + 0.5,
          class: `aw-cell is-${classes.findIndex((k) => k.id === c)}` }));
      }
    const pred = classify(mystery, cents, xMax, yMax);
    svg.replaceChildren(s("g", {}, cells),
      s("path", { d: `M30 ${H - 26} H${W - 10} M30 ${H - 26} V10`, class: "aw-axis" }),
      s("text", { x: W - 10, y: H - 8, "text-anchor": "end", class: "aw-axis-label", text: tr(props.x, lang) }),
      s("text", { x: 34, y: 14, class: "aw-axis-label", text: tr(props.y, lang) }),
      ...points.map(([x, y, c]) => {
        const k = classes.findIndex((cl) => cl.id === c);
        return k === 0 ? s("circle", { cx: px(x), cy: py(y), r: 5, class: "aw-pt is-0" })
          : s("rect", { x: px(x) - 4.5, y: py(y) - 4.5, width: 9, height: 9, class: `aw-pt is-${k}` });
      }),
      ...Object.entries(cents).map(([c, [x, y]]) => s("path", { d: `M${px(x) - 7} ${py(y)} h14 M${px(x)} ${py(y) - 7} v14`,
        class: `aw-centre is-${classes.findIndex((k) => k.id === c)}` })),
      s("circle", { cx: px(mystery[0]), cy: py(mystery[1]), r: 9, class: "aw-mystery" }),
      s("text", { x: px(mystery[0]), y: py(mystery[1]) + 4, "text-anchor": "middle", class: "aw-mystery-q", text: "?" }),
      s("circle", { cx: px(cur[0]), cy: py(cur[1]), r: 11, class: "aw-cursor" }));
    const counts = classes.map((c) => points.filter((p) => p[2] === c.id).length);
    status.replaceChildren(h("strong", { text: t("mystery", name[pred] || "—") }), " ",
      h("span", { class: "aw-muted", text: t("counts", name[classes[0].id], counts[0], name[classes[1].id], counts[1]) }));
    return pred;
  };
  const add = (x, y) => {
    points.push([x, y, current]);
    const before = status.textContent;
    const pred = draw();
    say(`${t("added", name[current], num(x, lang, 1), num(y, lang, 0))} ${t("mystery", name[pred])}`);
    return before;
  };
  svg.addEventListener("click", (ev) => {
    const r = svg.getBoundingClientRect();
    const x = clamp((((ev.clientX - r.left) / r.width) * W - 30) / (W - 40) * xMax, 0, xMax);
    const y = clamp(((H - 26 - ((ev.clientY - r.top) / r.height) * H) / (H - 36)) * yMax, 0, yMax);
    cur = [Math.round(x * 10) / 10, Math.round(y)];
    add(cur[0], cur[1]);
  });
  svg.addEventListener("keydown", (ev) => {
    const step = { ArrowLeft: [-xMax / 20, 0], ArrowRight: [xMax / 20, 0], ArrowUp: [0, yMax / 20], ArrowDown: [0, -yMax / 20] }[ev.key];
    if (step) {
      ev.preventDefault();
      cur = [clamp(cur[0] + step[0], 0, xMax), clamp(cur[1] + step[1], 0, yMax)];
      draw();
      say(t("cursor", num(cur[0], lang, 1), num(cur[1], lang, 0)));
    } else if (ev.key === "Enter" || ev.key === " ") {
      ev.preventDefault();
      add(cur[0], cur[1]);
    }
  });
  const picker = h("div", { class: "aw-options", role: "group", "aria-label": t("addAs") });
  const drawPicker = () => picker.replaceChildren(...classes.map((c, k) => h("button", {
    type: "button", class: `aw-opt aw-swatch is-${k}`, "aria-pressed": String(c.id === current),
    on: { click: () => { current = c.id; drawPicker(); } } }, tr(c.label, lang))));
  drawPicker();
  el.append(prompt(tr(props.prompt, lang)), h("div", { class: "aw-row" }, h("span", { class: "aw-muted", text: t("addAs") }), picker),
    svg, status, h("p", { class: "aw-actions" }, button(t("reset"), () => { points = initial.map((p) => [...p]); draw(); }, { class: "ac-btn ac-btn-quiet" }),
      h("span", { class: "aw-muted", text: t("keys") })), illustrative(lang));
  draw();
}

// ------------------------------------------------------------------ neural toy

export const sigmoid = (z) => 1 / (1 + Math.exp(-z));

/** Pure: two inputs → hidden layer → one output, sigmoid everywhere. W = { w1: [[..]], b1: [..], w2: [..], b2 }. */
export function forward(x, W) {
  const hidden = W.w1.map((row, j) => sigmoid(row.reduce((a, w, i) => a + w * x[i], 0) + (W.b1?.[j] || 0)));
  const out = sigmoid(hidden.reduce((a, hv, j) => a + W.w2[j] * hv, 0) + (W.b2 || 0));
  return { hidden, out };
}

function neuralToy(el, props, ctx, t) {
  const lang = ctx.lang;
  const names = (props.inputs || [{ fr: "Entrée 1", en: "Input 1" }, { fr: "Entrée 2", en: "Input 2" }]).map((x) => tr(x, lang));
  const outName = tr(props.output || { fr: "Sortie", en: "Output" }, lang);
  const learned = props.learned || { w1: [[4, 1], [1, 5]], b1: [-2, -2], w2: [3, 5], b2: -3 };
  const zero = () => ({ w1: [[0, 0], [0, 0]], b1: [0, 0], w2: [0, 0], b2: 0 });
  let W = zero();
  const x = [0.8, 0.3];
  const say = live(el);
  const svg = s("svg", { viewBox: "0 0 320 170", class: "aw-net", "aria-hidden": "true" });
  const result = h("p", { class: "aw-result aw-big" });
  const sliders = h("div", { class: "aw-sliders" });
  const pos = { in: [[40, 50], [40, 120]], hid: [[160, 50], [160, 120]], out: [[280, 85]] };
  const link = (a, b, w) => s("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], class: `aw-link ${w >= 0 ? "is-pos" : "is-neg"}`,
    "stroke-width": 1 + Math.min(8, Math.abs(w) * 1.4), opacity: w === 0 ? 0.25 : 0.9 });
  const node = ([cx, cy], v, label) => s("g", {}, s("circle", { cx, cy, r: 17, class: "aw-node", style: { "--v": v } }),
    s("text", { x: cx, y: cy + 4, "text-anchor": "middle", class: "aw-node-v", text: `${Math.round(v * 100)}` }),
    label ? s("text", { x: cx, y: cy + 33, "text-anchor": "middle", class: "aw-node-label", text: label }) : null);
  const draw = () => {
    const { hidden, out } = forward(x, W);
    svg.replaceChildren(
      ...W.w1.flatMap((row, j) => row.map((w, i) => link(pos.in[i], pos.hid[j], w))),
      ...W.w2.map((w, j) => link(pos.hid[j], pos.out[0], w)),
      node(pos.in[0], x[0], names[0]), node(pos.in[1], x[1], names[1]),
      node(pos.hid[0], hidden[0]), node(pos.hid[1], hidden[1]), node(pos.out[0], out, outName));
    result.textContent = t("out", Math.round(out * 100), outName);
  };
  const slider = (label, min, max, step, get, set) => {
    const id = `aw-sl-${Math.random().toString(36).slice(2, 8)}`;
    const out = h("output", { for: id, text: num(get(), lang, 1) });
    const input = h("input", { type: "range", id, min, max, step, value: String(get()),
      on: { input: (ev) => { set(Number(ev.target.value)); out.textContent = num(get(), lang, 1); draw(); } } });
    return h("div", { class: "aw-slider" }, h("label", { for: id, text: label }), input, out);
  };
  const drawSliders = () => {
    sliders.replaceChildren(
      slider(t("input", names[0]), 0, 1, 0.05, () => x[0], (v) => (x[0] = v)),
      slider(t("input", names[1]), 0, 1, 0.05, () => x[1], (v) => (x[1] = v)),
      ...[0, 1].flatMap((j) => [0, 1].map((i) => slider(t("weight", names[i], t("hidden", j + 1)), -6, 6, 0.5, () => W.w1[j][i], (v) => (W.w1[j][i] = v)))),
      ...[0, 1].map((j) => slider(t("weight", t("hidden", j + 1), outName), -6, 6, 0.5, () => W.w2[j], (v) => (W.w2[j] = v))));
  };
  el.append(prompt(tr(props.prompt, lang)), svg, result, h("p", { class: "aw-actions" },
    button(t("learned"), () => { W = structuredClone(learned); drawSliders(); draw(); say(result.textContent); }, { class: "ac-btn" }),
    button(t("zero"), () => { W = zero(); drawSliders(); draw(); say(result.textContent); }, { class: "ac-btn ac-btn-quiet" })), sliders);
  drawSliders();
  draw();
}

// ------------------------------------------------------------------ tokenizer

const PREFIX = { fr: ["anti", "auto", "contre", "dé", "dés", "en", "entre", "ex", "extra", "hyper", "im", "in", "inter", "ir", "micro", "multi", "non", "para", "post", "pré", "pro", "re", "ré", "sous", "super", "sur", "télé", "trans", "tri", "ultra"],
  en: ["anti", "auto", "counter", "de", "dis", "en", "ex", "extra", "hyper", "il", "im", "in", "inter", "ir", "micro", "mis", "multi", "non", "over", "post", "pre", "pro", "re", "semi", "sub", "super", "tele", "trans", "ultra", "un", "under"] };
const SUFFIX = { fr: ["ablement", "ement", "ements", "ment", "ments", "ation", "ations", "ition", "itions", "isation", "ité", "ités", "eur", "eurs", "euse", "euses", "able", "ables", "ible", "ibles", "isme", "iste", "istes", "ique", "iques", "elle", "elles", "ance", "ances", "ence", "ences", "aient", "erons", "eront", "erait", "ions", "iez", "ait", "ant", "ants", "és", "ée", "ées", "er", "ez", "es", "s"],
  en: ["ability", "ation", "ations", "ition", "itions", "ization", "ically", "ness", "ment", "ments", "ship", "able", "ible", "less", "ful", "ing", "ings", "ers", "est", "ity", "ism", "ist", "ists", "ous", "ive", "ize", "ise", "ed", "er", "ly", "es", "s"] };

/** Pure, deterministic: an approximation of sub-word tokenisation (words, punctuation, common FR/EN affixes, long
 * words in chunks, each emoji its own pieces). Never Bird's real tokeniser: labelled as such on screen. */
export function tokenize(text, lang = "fr") {
  const src = String(text || "").slice(0, 10000);
  const out = [];
  const pre = [...PREFIX[lang === "en" ? "en" : "fr"]].sort((a, b) => b.length - a.length);
  const suf = [...SUFFIX[lang === "en" ? "en" : "fr"]].sort((a, b) => b.length - a.length);
  const parts = src.match(/\s*[\p{L}\p{M}]+|\s*\p{N}+|\s*\p{Extended_Pictographic}(‍\p{Extended_Pictographic}|️)*|\s*[^\s\p{L}\p{M}\p{N}]|\s+$/gu) || [];
  for (const part of parts) {
    const space = part.match(/^\s*/)[0];
    const word = part.slice(space.length);
    if (!word) {
      if (space) out.push(space);
      continue;
    }
    if (/\p{Extended_Pictographic}/u.test(word)) {
      out.push(space + word, "·"); // an emoji takes several tokens
      continue;
    }
    if (/^\p{N}+$/u.test(word)) {
      for (let i = 0; i < word.length; i += 3) out.push((i === 0 ? space : "") + word.slice(i, i + 3));
      continue;
    }
    if (word.length <= 6 || !/^[\p{L}\p{M}]+$/u.test(word)) {
      out.push(space + word);
      continue;
    }
    const lower = word.toLowerCase();
    let start = 0;
    let end = word.length;
    const pieces = [];
    const p = pre.find((x) => lower.startsWith(x) && lower.length - x.length >= 4);
    if (p) {
      pieces.push(word.slice(0, p.length));
      start = p.length;
    }
    const sfx = suf.find((x) => lower.endsWith(x) && lower.length - x.length - start >= 3);
    let tail = "";
    if (sfx) {
      tail = word.slice(word.length - sfx.length);
      end = word.length - sfx.length;
    }
    const root = word.slice(start, end);
    for (let i = 0; i < root.length; i += 6) pieces.push(root.slice(i, i + 6));
    if (tail) pieces.push(tail);
    pieces[0] = space + pieces[0];
    out.push(...pieces);
  }
  return out;
}

function tokenizer(el, props, ctx, t) {
  const lang = ctx.lang;
  const sample = tr(props.sample || { fr: "Bird découpe les phrases en jetons : les mots courants restent entiers, les mots rares comme « anticonstitutionnellement » se découpent.", en: "Bird splits sentences into tokens: common words stay whole, rare words such as \"counterproductiveness\" are split." }, lang);
  const id = `aw-tok-${Math.random().toString(36).slice(2, 8)}`;
  const area = h("textarea", { id, class: "aw-input", rows: "3", maxlength: "2000", value: sample });
  area.value = sample;
  const chips = h("p", { class: "aw-tokens", "aria-hidden": "true" });
  const stats = h("p", { class: "aw-result", "aria-live": "polite" });
  const draw = () => {
    const toks = tokenize(area.value, lang).filter((x) => x.trim() !== "" || x === "·");
    chips.replaceChildren(...toks.map((tk, i) => h("span", { class: `aw-token is-${i % 5}`, text: tk.replace(/^\s+/, "␣") })));
    const chars = area.value.length;
    stats.textContent = `${t("tokens", toks.length)} · ${t("chars", chars)}${toks.length ? ` · ${t("ratio", num(chars / toks.length, lang, 1))}` : ""}`;
  };
  area.addEventListener("input", draw);
  el.append(prompt(tr(props.prompt, lang)), h("label", { for: id, class: "aw-label", text: t("text") }), area, chips, stats,
    h("p", { class: "aw-tag", text: t("approx") }));
  draw();
}

// ------------------------------------------------------------------ next word

/** Pure: probabilities from scores at temperature T (T → 0: the top word; large T: flatter). */
export function softmax(logits, T = 1) {
  const temp = Math.max(0.05, T);
  const m = Math.max(...logits);
  const e = logits.map((z) => Math.exp((z - m) / temp));
  const sum = e.reduce((a, b) => a + b, 0);
  return e.map((v) => v / sum);
}

/** Pure: the index drawn for a random number r in [0, 1). */
export function sample(probs, r) {
  let acc = 0;
  for (let i = 0; i < probs.length; i++) {
    acc += probs[i];
    if (r < acc) return i;
  }
  return probs.length - 1;
}

function nextWord(el, props, ctx, t) {
  const lang = ctx.lang;
  const lead = tr(props.lead || { fr: "Ce matin, le chat dort sur le…", en: "This morning, the cat is sleeping on the…" }, lang);
  const cands = props.candidates || [
    { word: { fr: "canapé", en: "sofa" }, logit: 3.1 }, { word: { fr: "lit", en: "bed" }, logit: 2.8 },
    { word: { fr: "rebord", en: "windowsill" }, logit: 2.1 }, { word: { fr: "clavier", en: "keyboard" }, logit: 1.6 },
    { word: { fr: "toit", en: "roof" }, logit: 1.0 }, { word: { fr: "nuage", en: "cloud" }, logit: -0.5 }];
  let T = 1;
  const draws = [];
  const say = live(el);
  const bars = h("ul", { class: "aw-bars" });
  const hist = h("p", { class: "aw-muted" });
  const id = `aw-temp-${Math.random().toString(36).slice(2, 8)}`;
  const tOut = h("output", { for: id, text: num(T, lang, 1) });
  const draw = () => {
    const p = softmax(cands.map((c) => c.logit), T);
    bars.replaceChildren(...cands.map((c, i) => h("li", { class: "aw-barrow" }, h("span", { class: "aw-bar-label", text: tr(c.word, lang) }),
      h("span", { class: "aw-bar-track" }, h("span", { class: "aw-bar-fill", style: { width: `${(p[i] * 100).toFixed(1)}%` } })),
      h("span", { class: "aw-bar-val", text: `${num(p[i] * 100, lang, 0)} %` }))));
    hist.textContent = draws.length ? `${t("history")} ${draws.join(" · ")}` : "";
    return p;
  };
  const input = h("input", { type: "range", id, min: "0.1", max: "2", step: "0.1", value: "1",
    on: { input: (ev) => { T = Number(ev.target.value); tOut.textContent = num(T, lang, 1); draw(); } } });
  el.append(prompt(tr(props.prompt, lang)), h("p", { class: "aw-lead", text: lead }), bars,
    h("div", { class: "aw-slider" }, h("label", { for: id, text: t("temp") }), input, tOut),
    h("p", { class: "aw-actions" }, button(t("draw"), () => {
      const p = draw();
      const i = sample(p, Math.random());
      draws.push(tr(cands[i].word, lang));
      if (draws.length > 12) draws.shift();
      draw();
      say(t("drawn", tr(cands[i].word, lang)));
    }, { class: "ac-btn" }), button(t("clear"), () => { draws.length = 0; draw(); }, { class: "ac-btn ac-btn-quiet" })), hist, illustrative(lang));
  draw();
}

// ------------------------------------------------------------------ context bucket

/** Pure: the messages that still fit, keeping the most recent; returns { kept, dropped, used }. */
export function fit(messages, capacity) {
  let used = 0;
  const kept = [];
  for (let i = messages.length - 1; i >= 0; i--) {
    if (used + messages[i].size > capacity) break;
    used += messages[i].size;
    kept.unshift(messages[i]);
  }
  return { kept, dropped: messages.slice(0, messages.length - kept.length), used };
}

function contextBucket(el, props, ctx, t) {
  const lang = ctx.lang;
  const cap = props.capacity || 12;
  const script = props.messages || [
    { text: { fr: "Je m'appelle Léa, je prépare un voyage à Lyon.", en: "My name is Léa, I am planning a trip to Lyon." }, size: 3 },
    { text: { fr: "Je voyage avec mon vélo.", en: "I am travelling with my bike." }, size: 2 },
    { text: { fr: "Quels musées ouvrent le lundi ?", en: "Which museums open on Mondays?" }, size: 3 },
    { text: { fr: "Et pour manger près de la gare ?", en: "And for food near the station?" }, size: 3 },
    { text: { fr: "Peux-tu résumer mon programme ?", en: "Can you sum up my plan?" }, size: 2 },
    { text: { fr: "Au fait, comment je m'appelle ?", en: "By the way, what is my name?" }, size: 2 }];
  let messages = [];
  let next = 0;
  const say = live(el);
  const basket = h("div", { class: "aw-basket" });
  const outside = h("ul", { class: "aw-dropped" });
  const gauge = h("p", { class: "aw-result" });
  const draw = () => {
    const f = fit(messages, cap);
    basket.replaceChildren(...f.kept.map((m) => h("div", { class: `aw-msg ${m.summary ? "is-summary" : ""}`, style: { "--size": m.size } },
      h("span", { text: m.summary ? t("summary") : tr(m.text, lang) }), h("small", { text: `${m.size}` }))));
    outside.replaceChildren(...f.dropped.map((m) => h("li", {}, h("span", { class: "aw-tag", text: t("out_of") }), " ", m.summary ? t("summary") : tr(m.text, lang))));
    gauge.textContent = t("capacity", f.used, cap);
    return f;
  };
  el.append(prompt(tr(props.prompt, lang)), gauge, basket, outside, h("p", { class: "aw-actions" },
    button(t("addMsg"), () => {
      if (next >= script.length) return say(t("full"));
      messages.push(script[next++]);
      const f = draw();
      say(`${tr(messages[messages.length - 1].text, lang)}. ${t("capacity", f.used, cap)}${f.dropped.length ? `. ${t("out_of")} : ${f.dropped.length}` : ""}`);
    }, { class: "ac-btn" }),
    button(t("summarize"), () => {
      const f = fit(messages, cap);
      if (f.kept.length < 3) return;
      const oldest = f.kept.slice(0, 2);
      messages = [...f.dropped, { summary: true, size: 1, text: oldest[0].text }, ...f.kept.slice(2)];
      draw();
      say(t("summary"));
    }, { class: "ac-btn ac-btn-quiet" }),
    button(t("reset"), () => { messages = []; next = 0; draw(); }, { class: "ac-btn ac-btn-quiet" })));
  draw();
}

// ------------------------------------------------------------------ size slider

/** Pure: operations per generated token for `params` active parameters (≈ 2 × parameters, Kaplan et al. 2020). */
export const flopsPerToken = (params) => FLOPS.per_param * params;

function sizeSlider(el, props, ctx, t) {
  const lang = ctx.lang;
  let exp = 1;
  const id = `aw-size-${Math.random().toString(36).slice(2, 8)}`;
  const out = h("output", { for: id });
  const svg = s("svg", { viewBox: "0 0 320 160", class: "aw-discs", "aria-hidden": "true" });
  const result = h("p", { class: "aw-result" });
  const draw = () => {
    const bn = Math.round(10 ** exp);
    const r = Math.sqrt(bn / 1000) * 70 + 3;
    svg.replaceChildren(s("circle", { cx: 60, cy: 80, r: Math.sqrt(1 / 1000) * 70 + 3, class: "aw-disc is-ref" }),
      s("text", { x: 60, y: 150, "text-anchor": "middle", class: "aw-axis-label", text: t("bn", 1) }),
      s("circle", { cx: 210, cy: 80, r, class: "aw-disc" }),
      s("text", { x: 210, y: 155, "text-anchor": "middle", class: "aw-axis-label", text: t("bn", num(bn, lang)) }));
    out.textContent = t("bn", num(bn, lang));
    result.replaceChildren(h("strong", { text: t("perWord", num(flopsPerToken(bn * 1e9), lang)) }), " ",
      h("span", { text: t("vs1", num(bn, lang)) }));
  };
  const input = h("input", { type: "range", id, min: "0", max: "3", step: "0.05", value: "1",
    on: { input: (ev) => { exp = Number(ev.target.value); draw(); } } });
  el.append(prompt(tr(props.prompt, lang)), h("div", { class: "aw-slider" }, h("label", { for: id, text: t("params") }), input, out),
    svg, result, sourceLine(ctx, "kaplan-2020"));
  draw();
}

// ------------------------------------------------------------------ bias sort

/** Pure: a counting « model »: the share of accepted applications of each group in the training set. */
export function train(set) {
  const by = {};
  for (const it of set) {
    by[it.group] = by[it.group] || [0, 0];
    by[it.group][0] += it.hired ? 1 : 0;
    by[it.group][1] += 1;
  }
  return Object.fromEntries(Object.entries(by).map(([g, [a, n]]) => [g, n ? a / n : 0]));
}

/** Pure: the « model »'s prediction for a group (the rate it learned; 0.5 when it never saw the group). */
export const predict = (model, group) => (group in model ? model[group] : 0.5);

function biasSort(el, props, ctx, t) {
  const lang = ctx.lang;
  const groups = props.groups || [{ id: "a", label: { fr: "Groupe A", en: "Group A" } }, { id: "b", label: { fr: "Groupe B", en: "Group B" } }];
  const items = props.items || [
    ...[1, 1, 1, 1, 1, 0, 1, 0].map((hd, i) => ({ id: `a${i}`, group: "a", hired: !!hd })),
    ...[0, 1, 0, 0, 1, 0, 0, 0].map((hd, i) => ({ id: `b${i}`, group: "b", hired: !!hd }))];
  const gname = Object.fromEntries(groups.map((g) => [g.id, tr(g.label, lang)]));
  const inSet = new Set(items.map((it) => it.id));
  const say = live(el);
  const grid = h("ul", { class: "aw-people" });
  const result = h("div", { class: "aw-result" });
  const draw = () => {
    grid.replaceChildren(...items.map((it, i) => h("li", {}, h("button", {
      type: "button", class: `aw-person is-${it.group} ${it.hired ? "is-hired" : ""}`, "aria-pressed": String(inSet.has(it.id)),
      "aria-label": `${gname[it.group]}, ${it.hired ? t("hired") : t("rejected")}. ${t("include")}`,
      on: { click: () => { inSet.has(it.id) ? inSet.delete(it.id) : inSet.add(it.id); draw(); grid.querySelectorAll("button")[i].focus(); say(result.textContent); } },
    }, h("span", { class: "aw-person-g", text: gname[it.group] }), h("span", { class: "aw-person-o", text: it.hired ? "✓" : "–" })))));
    const model = train(items.filter((it) => inSet.has(it.id)));
    const pa = Math.round(predict(model, groups[0].id) * 100);
    const pb = Math.round(predict(model, groups[1].id) * 100);
    result.replaceChildren(h("p", { class: "aw-muted", text: t("train") }),
      ...groups.map((g) => h("p", { class: "aw-barrow" }, h("span", { class: "aw-bar-label", text: gname[g.id] }),
        h("span", { class: "aw-bar-track" }, h("span", { class: `aw-bar-fill is-${g.id}`, style: { width: `${Math.round(predict(model, g.id) * 100)}%` } })),
        h("span", { class: "aw-bar-val", text: `${Math.round(predict(model, g.id) * 100)} %` }))),
      h("p", {}, h("strong", { text: t("gap", Math.abs(pa - pb)) })));
  };
  el.append(prompt(tr(props.prompt, lang)), grid, result, h("p", { class: "aw-actions" },
    button(t("balance"), () => {
      inSet.clear();
      for (const g of groups) {
        const gi = items.filter((it) => it.group === g.id);
        const yes = gi.filter((it) => it.hired);
        const no = gi.filter((it) => !it.hired);
        const n = Math.min(yes.length, no.length);
        [...yes.slice(0, n), ...no.slice(0, n)].forEach((it) => inSet.add(it.id));
      }
      draw();
      say(result.textContent);
    }, { class: "ac-btn" }),
    button(t("all"), () => { items.forEach((it) => inSet.add(it.id)); draw(); say(result.textContent); }, { class: "ac-btn ac-btn-quiet" })), illustrative(lang));
  draw();
}

// ------------------------------------------------------------------ calibration

/** Pure: Brier score of answers given with a confidence (probability of being right) and their correctness. */
export function brier(answers) {
  if (!answers.length) return 0;
  return answers.reduce((a, { confidence, correct }) => a + (confidence - (correct ? 1 : 0)) ** 2, 0) / answers.length;
}

function calibration(el, props, ctx, t) {
  const lang = ctx.lang;
  const items = props.items || [
    { text: { fr: "La tour Eiffel a été achevée en 1889.", en: "The Eiffel Tower was completed in 1889." }, answer: true },
    { text: { fr: "Le mont Blanc dépasse 5 000 mètres.", en: "Mont Blanc is higher than 5,000 metres." }, answer: false },
    { text: { fr: "Au niveau de la mer, l'eau pure bout à 100 °C.", en: "At sea level, pure water boils at 100 °C." }, answer: true },
    { text: { fr: "La Lune est plus grande que la planète Mercure.", en: "The Moon is larger than the planet Mercury." }, answer: false },
    { text: { fr: "Le français est une langue officielle du Canada.", en: "French is an official language of Canada." }, answer: true }];
  const state = items.map(() => ({ pick: null, conf: 0.7 }));
  const say = live(el);
  const list = h("ol", { class: "aw-calib" });
  const result = h("div", { class: "aw-result" });
  const draw = () => {
    list.replaceChildren(...items.map((it, i) => {
      const id = `aw-cal-${i}-${Math.random().toString(36).slice(2, 6)}`;
      const out = h("output", { for: id, text: `${Math.round(state[i].conf * 100)} %` });
      return h("li", {}, h("p", { text: tr(it.text, lang) }),
        h("div", { class: "aw-options", role: "group", "aria-label": tr(it.text, lang) }, [true, false].map((v) => h("button", {
          type: "button", class: "aw-opt", "aria-pressed": String(state[i].pick === v),
          on: { click: () => { state[i].pick = v; draw(); list.children[i].querySelectorAll(".aw-opt")[v ? 0 : 1].focus(); } } }, v ? t("yes") : t("no")))),
        h("div", { class: "aw-slider" }, h("label", { for: id, text: t("confidence") }),
          h("input", { type: "range", id, min: "0.5", max: "1", step: "0.05", value: String(state[i].conf),
            on: { input: (ev) => { state[i].conf = Number(ev.target.value); out.textContent = `${Math.round(state[i].conf * 100)} %`; } } }), out));
    }));
  };
  el.append(prompt(tr(props.prompt, lang)), list, h("p", { class: "aw-actions" }, button(t("score"), () => {
    const done = items.map((it, i) => ({ confidence: state[i].conf, correct: state[i].pick === it.answer, answered: state[i].pick !== null })).filter((a) => a.answered);
    if (!done.length) return;
    const b = brier(done);
    const acc = done.filter((a) => a.correct).length / done.length;
    const conf = done.reduce((a, x) => a + x.confidence, 0) / done.length;
    const verdict = conf - acc > 0.1 ? t("over") : acc - conf > 0.1 ? t("under") : t("calibrated");
    result.replaceChildren(h("p", {}, h("strong", { text: t("brier", num(b, lang, 2)) })), h("p", { text: t("acc", Math.round(acc * 100), Math.round(conf * 100)) }), h("p", { text: verdict }));
    say(`${t("brier", num(b, lang, 2))}. ${verdict}`);
  }, { class: "ac-btn" })), result);
  draw();
}

export function mount(el, key, props, ctx) {
  const t = strings(STR, ctx.lang);
  el.classList.add("aw-ml", `aw-${key}`);
  ({ classifier, "neural-toy": neuralToy, tokenizer, "next-word": nextWord, "context-bucket": contextBucket,
    "size-slider": sizeSlider, "bias-sort": biasSort, calibration })[key](el, props, ctx, t);
}
