// Learning widgets (docs/ACADEMY.md § 5): classifier, neural-toy, tokenizer, next-word, context-bucket, size-slider,
// bias-sort, calibration. Each one has a pure core exported for tests/js/academy-widgets.test.mjs; every figure that is
// not computed from the learner's own input is labelled illustrative.

import { FLOPS } from "../../footprint-data.js";
import { add, button, clamp, fill, h, illustrative, live, num, prompt, s, sourceLine, strings, tr } from "./kit.js";

export const STR = {
  fr: {
    addAs: "Choisissez une classe, puis placez un point sur le graphique.", cursor: (x, y) => `Curseur : ${x}, ${y}`, reset: "Réinitialiser", undo: "Annuler le point",
    mystery: (c) => `Point mystère · ${c}`, added: (c, x, y) => `Exemple « ${c} » ajouté en ${x}, ${y}.`,
    counts: (a, b, c, d) => `${a} ${b} · ${c} ${d}`, keys: "Flèches : déplacer le curseur · Entrée : ajouter",
    learned: "Poids appris", zero: "Tout à zéro",
    text: "Votre texte", tokens: (n) => `${n} jeton${n > 1 ? "s" : ""}`, chars: (n) => `${n} caractère${n > 1 ? "s" : ""}`,
    ratio: (r) => `≈ ${r} caractère${r === "1" ? "" : "s"} par jeton`,
    approx: "Exemple simplifié. Le découpage dépend du modèle.",
    temp: "Température", draw: "Tirer le mot suivant", drawn: (w) => `Mot tiré : ${w}`, history: "Tirages :", clear: "Effacer",
    prob: (w, p) => `${w} : ${p} %`,
    capacity: (u, c) => `${u} / ${c} jetons dans la fenêtre`, addMsg: "Ajouter", summarize: "Résumer",
    out_of: "Sorti de la fenêtre", summary: "Résumé des premiers échanges", full: "Le résumé a tenu jusqu’au bout. Quelle information a-t-il préservée ?",
    tryEarly: "Recommencez et résumez les deux premiers messages avant qu’ils ne sortent.",
    space: (n) => `Le résumé libère ${n} jetons. Continuez et observez ce qui reste.`,
    canSummarise: "Résumez les deux premiers messages ou continuez sans les résumer.",
    start: "Le résumé sera disponible dès le deuxième message.",
    correct: "Bonne réponse", wrong: "Réponse incorrecte", penalty: "Écart au carré",
    params: "Taille du modèle (paramètres)", perToken: (x) => `≈ ${x} opérations par jeton produit`, bn: (x) => `${x} ${x === 1 || x === "1" ? "milliard" : "milliards"}`,
    vs1: (r) => `${r} fois le calcul d'un modèle d'un milliard de paramètres, à chaque jeton.`,
    include: "Dans le jeu d'entraînement", train: "Le « modèle » compte les candidatures retenues de chaque groupe",
    rate: (g, p) => `${g} : ${p} % retenu(e)s dans le jeu`, predict: (g, p) => `Prédiction pour ${g} : ${p} %`,
    balance: "Rééquilibrer le jeu", all: "Tout inclure", gap: (p) => `Écart entre groupes : ${p} points`,
    hired: "retenu(e)", rejected: "non retenu(e)",
    confidence: "Votre confiance", yes: "Vrai", no: "Faux", score: "Calculer mon score",
    brier: (b) => `Score de Brier : ${b} (0 = parfait, 0,25 = toujours 50 %)`,
    over: "Vous êtes plus sûr(e) de vous que vos réponses ne le justifient : c'est le piège des modèles trop assurés.",
    under: "Vous vous sous-estimez : vos réponses sont meilleures que votre confiance.",
    calibrated: "Sur ce lot, votre confiance moyenne et votre taux de réussite sont proches.",
    acc: (a, c) => `Exactitude ${a} % · confiance moyenne ${c} %`,
  },
  en: {
    addAs: "Choose a class, then place a point on the chart.", cursor: (x, y) => `Cursor: ${x}, ${y}`, reset: "Reset", undo: "Undo point",
    mystery: (c) => `Mystery point · ${c}`, added: (c, x, y) => `Example "${c}" added at ${x}, ${y}.`,
    counts: (a, b, c, d) => `${a} ${b} · ${c} ${d}`, keys: "Arrows: move the cursor · Enter: add",
    learned: "Learned weights", zero: "All to zero",
    text: "Your text", tokens: (n) => `${n} token${n === 1 ? "" : "s"}`, chars: (n) => `${n} character${n === 1 ? "" : "s"}`,
    ratio: (r) => `≈ ${r} character${r === "1" ? "" : "s"} per token`,
    approx: "Simplified example. Tokenisation varies by model.",
    temp: "Temperature", draw: "Draw the next word", drawn: (w) => `Word drawn: ${w}`, history: "Draws:", clear: "Clear",
    prob: (w, p) => `${w}: ${p} %`,
    capacity: (u, c) => `${u} / ${c} tokens in the window`, addMsg: "Add", summarize: "Summarise",
    out_of: "Out of the window", summary: "Summary of the first exchanges", full: "The summary stayed until the end. Which detail did it preserve?",
    tryEarly: "Try again and summarise the first two messages before they leave the window.",
    space: (n) => `The summary frees up ${n} tokens. Continue to see what stays in view.`,
    canSummarise: "Summarise the first two messages or continue without a summary.",
    start: "The summary becomes available after the second message.",
    correct: "Correct", wrong: "Incorrect", penalty: "Squared error",
    params: "Model size (parameters)", perToken: (x) => `≈ ${x} operations per generated token`, bn: (x) => `${x} billion`,
    vs1: (r) => `${r} times the computation of a one-billion-parameter model, for every token.`,
    include: "In the training set", train: "The \"model\" counts the accepted applications of each group",
    rate: (g, p) => `${g}: ${p} % accepted in the set`, predict: (g, p) => `Prediction for ${g}: ${p} %`,
    balance: "Rebalance the set", all: "Include everything", gap: (p) => `Gap between groups: ${p} points`,
    hired: "accepted", rejected: "not accepted",
    confidence: "Your confidence", yes: "True", no: "False", score: "Compute my score",
    brier: (b) => `Brier score: ${b} (0 = perfect, 0.25 = always 50 %)`,
    over: "You are more confident than your answers justify: the trap of overconfident models.",
    under: "You underestimate yourself: your answers are better than your confidence.",
    calibrated: "On this batch, average confidence and accuracy are close.",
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
    fill(svg, s("g", {}, cells),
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
    undo.disabled = points.length === initial.length;
    const counts = classes.map((c) => points.filter((p) => p[2] === c.id).length);
    fill(status, h("strong", { text: t("mystery", name[pred] || "—") }), " ",
      h("span", { class: "aw-muted", text: t("counts", name[classes[0].id], counts[0], name[classes[1].id], counts[1]) }));
    return pred;
  };
  const home = [...cur];
  const undo = button(t("undo"), () => {
    points.pop();
    cur = points.length > initial.length ? points.at(-1).slice(0, 2) : [...home];
    draw();
    if (undo.disabled) svg.focus({ preventScroll: true });
    say(status.innerText);
  }, { class: "ac-btn ac-btn-quiet" });
  const addPoint = (x, y) => {
    points.push([x, y, current]);
    const pred = draw();
    say(`${t("added", name[current], num(x, lang, 1), num(y, lang, 0))} ${t("mystery", name[pred])}`);
  };
  svg.addEventListener("click", (ev) => {
    const r = svg.getBoundingClientRect();
    const x = clamp((((ev.clientX - r.left) / r.width) * W - 30) / (W - 40) * xMax, 0, xMax);
    const y = clamp(((H - 26 - ((ev.clientY - r.top) / r.height) * H) / (H - 36)) * yMax, 0, yMax);
    cur = [Math.round(x * 10) / 10, Math.round(y)];
    addPoint(cur[0], cur[1]);
  });
  svg.addEventListener("keydown", (ev) => {
    const step = { ArrowLeft: [-xMax / 20, 0], ArrowRight: [xMax / 20, 0], ArrowUp: [0, yMax / 20], ArrowDown: [0, -yMax / 20] }[ev.key];
    if (step) {
      ev.preventDefault();
      cur = [clamp(cur[0] + step[0], 0, xMax), clamp(cur[1] + step[1], 0, yMax)];
      const cursor = svg.querySelector(".aw-cursor");
      cursor.setAttribute("cx", px(cur[0]));
      cursor.setAttribute("cy", py(cur[1]));
      say(t("cursor", num(cur[0], lang, 1), num(cur[1], lang, 0)));
    } else if (ev.key === "Enter" || ev.key === " ") {
      ev.preventDefault();
      addPoint(cur[0], cur[1]);
    }
  });
  const picker = h("div", { class: "aw-options", role: "group", "aria-label": t("addAs") });
  const select = (id) => {
    current = id;
    classes.forEach((c, i) => picker.children[i].setAttribute("aria-pressed", String(c.id === id)));
  };
  fill(picker, ...classes.map((c, k) => h("button", {
    type: "button", class: `aw-opt aw-swatch is-${k}`, "aria-pressed": String(c.id === current),
    on: { click: () => select(c.id) } }, tr(c.label, lang))));
  add(el, prompt(tr(props.prompt, lang)), h("div", { class: "aw-row" }, h("span", { class: "aw-muted", text: t("addAs") }), picker),
    svg, status, h("p", { class: "aw-actions" }, undo, button(t("reset"), () => {
      points = initial.map((p) => [...p]);
      cur = [...home];
      select(classes[0].id);
      draw();
      say(status.innerText);
    }, { class: "ac-btn ac-btn-quiet" }),
      h("span", { class: "aw-muted aw-keys", text: t("keys") })), illustrative(lang));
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

// The same five nodes show what changed when the learner moves a slider.
function networkGraph(fr) {
  const pos = [[38, 42], [38, 132], [155, 42], [155, 132], [280, 87]];
  const edges = [[0, 2], [1, 2], [0, 3], [1, 3], [2, 4], [3, 4]].map(([i,j]) =>
    s("line", { x1: pos[i][0], y1: pos[i][1], x2: pos[j][0], y2: pos[j][1], class: "aw-link" }));
  const names = [fr ? "Nuages" : "Clouds", fr ? "Pluie" : "Rain", "A", "B", "Score"];
  const values = names.map((_,i) => s("text", { y: i === 4 ? 21 : 12, class: "aw-node-v" }));
  const rings = [];
  const nodes = pos.map(([x,y],i) => {
    const r = i === 4 ? 39 : 30;
    rings.push(s("circle", { r, pathLength: 100, class: "aw-ring", transform: "rotate(-90)" }));
    const umbrella = s("path", { d:"M-13 0a13 12 0 0 1 26 0Q10 -4 6 0Q3 -4 0 0Q-3 -4 -6 0Q-10 -4 -13 0ZM0 -15V5q0 6 5 3",
      transform:"translate(0,-5)", fill:"none", stroke:"currentColor", "stroke-width":2, "stroke-linecap":"round" });
    return s("g", { transform: "translate(" + x + " " + y + ")" },
      s("circle", { r, class:"aw-node" }), rings[i],
      i === 4 ? umbrella : s("text", { y:-6, text:names[i] }), values[i]);
  });
  const svg = s("svg", { viewBox:"0 0 330 174", class:"aw-net", role:"img" }, edges, nodes);
  return { svg, paint(x,W) {
    const {hidden,out} = forward(x,W);
    const levels = [...x,...hidden,out].map(n => Math.round(n*100));
    const weights = [...W.w1.flat(), ...W.w2];
    edges.forEach((line,i) => {
      const w = weights[i];
      line.setAttribute("class","aw-link " + (w === 0 ? "is-off" : w > 0 ? "is-pos" : "is-neg"));
      line.setAttribute("stroke-width",1+Math.abs(w));
    });
    levels.forEach((n,i) => {
      values[i].textContent = n + "%";
      rings[i].setAttribute("stroke-dasharray", n + " 100");
    });
    svg.setAttribute("aria-label", names.map((key,i) => key + " " + values[i].textContent).join(", "));
    return levels[4];
  }};
}

function neuralToy(el, props, {lang}, t) {
  const fr = lang === "fr", l = (a,b) => fr ? a : b;
  const [cloud,rain] = props.inputs.map(v => tr(v,lang));
  const output = l("Sortie","Output");
  const preset = () => {
    const {w1,b1,w2,b2} = props.learned;
    return {w1:w1.map(row=>[...row]),b1:[...b1],w2:[...w2],b2};
  };
  const make = () => ({x:[0.2,0.1], W:preset()});
  const clear = state => { state.W = {w1:[[0,0],[0,0]],b1:[0,0],w2:[0,0],b2:0}; };
  const graph = networkGraph(fr);
  const title = h("h3",{tabindex:"-1"});
  const count = h("span");
  const controls = h("div",{class:"aw-knobs"});
  const hint = h("div",{class:"aw-effect",role:"status","aria-atomic":"true"});
  let step = 0, guided = make(), lab = null, guess, group = 0;
  const mode = button("", () => {
    lab = lab ? null : make();
    render();
  }, {class:"ac-btn ac-btn-small"});
  const next = button("", () => {
    if (step === 2) lab = make();
    else step++;
    render();
  }, {class:"ac-btn ac-btn-primary"});
  const replay = button(l("Rejouer","Play again"), () => {
    guided = make(); step = 0; guess = undefined; lab = null; render();
  });
  add(el,h("div",{class:"aw-stage"}, count,mode),title, h("div",{class:"aw-circuit"},graph.svg),
    controls,hint,h("div",{class:"ac-actions"},next,replay));

  function feedback() {
    const {x,W} = lab || guided;
    const score = graph.paint(x,W);
    const zero = W.w2.every(w => !w);
    const done = !lab && [score >= 80, W.w2[1] < 0, guess === 50][step];
    next.disabled = !done;
    hint.classList.toggle("is-done", done);
    let note;
    if (lab) {
      if (zero) note = W.b2 ? l("Les liens de sortie sont coupés. Seul le biais de sortie agit.",
        "The output links are off. Only the output bias matters.") :
        l("Liens de sortie et biais de sortie à zéro. La courbe donne toujours 50 %.",
          "Zero output weights and bias. The curve always returns 50%.");
      else note = l("Les traits épais pèsent plus. Les pointillés indiquent un poids négatif.",
        "Thicker links carry more weight. Dashed links have negative weights.");
    } else if (step === 0) note = done ? l("La pluie a surtout activé B. Son lien épais fait monter le score.",
      "Rain mainly activated B. Its strong link lifts the score.") :
      l("Les nuages restent à 20 %. Observez le neurone B.", "Cloud cover stays at 20%. Watch neuron B.");
    else if (step === 1) note = done ? l("La météo est identique. Le signal de B réduit maintenant le score.",
      "Same weather. The signal from B now lowers the score.") : !W.w2[1] ?
      l("À zéro, B n’agit plus. Allez encore à gauche.", "At zero, B has no effect. Move further left.") :
      l("Le poids est positif. Déplacez le curseur à gauche de zéro.", "The weight is positive. Move left of zero.");
    else note = done ? l("Tout est à zéro. La courbe du neurone transforme une somme nulle en 50 %. La pluie n’a plus d’effet.",
      "All weights and biases are zero. The curve maps a sum of zero to 50%. Rain no longer matters.") :
      guess == null ? l("Faites une prédiction avant de couper les liens.", "Predict the score before cutting the links.") :
      l("Réessayez. À zéro, la courbe en S passe par son milieu.", "Try again. At zero, the S-curve passes through its midpoint.");
    const label = score > 50 ? tr(props.output,lang) : score === 50 ? l("Indécis","Undecided") :
      l("Laisser le parapluie","Leave the umbrella");
    fill(hint,h("strong",{text:score+l(" % · ","% · ")+label}),h("span",{text:note}));
  }

  function range(name, obj, key, weather = false) {
    const min = weather ? 0 : -6, max = weather ? 100 : 6;
    const field = h("input",{type:"range","aria-label":name,min,max,step:weather?5:0.5,
      value:String(weather ? Math.round(obj[key]*100) : obj[key])});
    const number = h("strong");
    function paint() {
      const n = field.valueAsNumber;
      number.textContent = num(n,lang,1) + (weather ? l(" %","%") : "");
      field.setAttribute("aria-valuetext",number.textContent);
      field.style.setProperty("--amount",100*(n-min)/(max-min)+"%");
    }
    field.oninput = () => {
      obj[key] = field.valueAsNumber / (weather ? 100 : 1);
      paint();
      feedback();
    };
    paint();
    return h("label",{class:"ax-range"},name,number,field);
  }

  function playground() {
    const names = [l("Météo","Weather"),l("Neurone A","Neuron A"),l("Neurone B","Neuron B"),output];
    const fields = h("div");
    function refresh() {
      const {x,W} = lab;
      if (!group) fill(fields,range(cloud,x,0,true),range(rain,x,1,true));
      else {
        const last = group === 3, j = group-1;
        const weights = last ? W.w2 : W.w1[j];
        const from = last ? ["A","B"] : [cloud,rain];
        fill(fields,from.map((v,i)=>range(v+" → "+names[group],weights,i)),
          range(l("Biais","Bias"),last ? W : W.b1,last ? "b2" : j));
      }
      feedback();
    }
    const select = h("select",{class:"aw-select","aria-label":l("Réglage","Settings"),
      on:{change:()=>{ group = select.selectedIndex; refresh(); }}},names.map(text=>h("option",{text})));
    select.selectedIndex = group;
    refresh();
    fill(controls,select,fields,h("div",{class:"ac-actions"},
      button(t("learned"),()=>{ lab.W = preset(); refresh(); }),
      button(t("zero"),()=>{ clear(lab); refresh(); })));
  }

  function render(focus = true) {
    const {x,W} = guided;
    const finished = step === 2 && guess === 50;
    count.textContent = lab ? l("Mode libre","Explore") : l("Défi ","Challenge ")+(step+1)+" / 3";
    mode.textContent = lab ? l("Reprendre","Resume") : l("Mode libre","Explore");
    mode.hidden = finished;
    next.hidden = !!lab;
    replay.hidden = !finished;
    next.textContent = step === 2 ? l("Explorer librement","Explore freely") : l("Défi suivant","Next challenge");
    title.textContent = lab ? l("Que change chaque réglage ?", "What does each setting do?") : [
      l("Faites monter le score à 80 % ou plus en augmentant la pluie.", "Increase the rain forecast to reach a score of at least 80%."),
      l("Donnez un poids négatif au lien de B vers la sortie.", "Give the link from B to the output a negative weight."),
      l("Quel sera le score si tous les poids et biais passent à zéro ?", "What will the score be with all weights and biases set to zero?")
    ][step];
    if (lab) playground();
    else if (step === 0) fill(controls,range(rain,x,1,true));
    else if (step === 1) fill(controls,range("B → "+output,W.w2,1));
    else {
      const picks = [0,50,100].map(n => button(n+l(" %","%"), () => {
        if (guess === 50) return;
        guess = n;
        if (n === 50) clear(guided);
        render();
        (n === 50 ? next : controls.querySelector('[aria-pressed=true]')).focus({preventScroll:true});
      }, {class:"aw-opt","aria-pressed":String(n===guess), disabled:finished}));
      fill(controls,h("div",{class:"aw-options"},picks),finished && range(rain,x,1,true));
    }
    feedback();
    if (focus) title.focus({preventScroll:true});
  }
  render(false);
}

// ------------------------------------------------------------------ tokenizer

const PREFIX = { fr: ["anti", "auto", "contre", "dé", "dés", "en", "entre", "ex", "extra", "hyper", "im", "in", "inter", "ir", "micro", "multi", "non", "para", "post", "pré", "pro", "re", "ré", "sous", "super", "sur", "télé", "trans", "tri", "ultra"],
  en: ["anti", "auto", "counter", "de", "dis", "en", "ex", "extra", "hyper", "il", "im", "in", "inter", "ir", "micro", "mis", "multi", "non", "over", "post", "pre", "pro", "re", "semi", "sub", "super", "tele", "trans", "ultra", "un", "under"] };
const SUFFIX = { fr: ["ablement", "ement", "ements", "ment", "ments", "ation", "ations", "ition", "itions", "isation", "ité", "ités", "eur", "eurs", "euse", "euses", "able", "ables", "ible", "ibles", "isme", "iste", "istes", "ique", "iques", "elle", "elles", "ance", "ances", "ence", "ences", "aient", "erons", "eront", "erait", "ions", "iez", "ait", "ant", "ants", "és", "ée", "ées", "er", "ez", "es", "s"],
  en: ["ability", "ation", "ations", "ition", "itions", "ization", "ically", "ness", "ment", "ments", "ship", "able", "ible", "less", "ful", "ing", "ings", "ers", "est", "ity", "ism", "ist", "ists", "ous", "ive", "ize", "ise", "ed", "er", "ly", "es", "s"] };

// Count and slice the same visible characters, including combined accents and joined emoji.
const segmenter = typeof Intl.Segmenter === "function" && new Intl.Segmenter(undefined, { granularity: "grapheme" });
const characters = text => segmenter ? Array.from(segmenter.segment(text), g => g.segment) : Array.from(text);

/** Teaching approximation: words, punctuation, common FR/EN affixes and long words in chunks. */
export function tokenize(text, lang = "fr") {
  return piecesOf(characters(String(text || "").slice(0, 10000)), lang);
}

function piecesOf(chars, lang) {
  const out = [];
  const pre = [...PREFIX[lang === "en" ? "en" : "fr"]].sort((a, b) => b.length - a.length);
  const suf = [...SUFFIX[lang === "en" ? "en" : "fr"]].sort((a, b) => b.length - a.length);
  for (let i = 0; i < chars.length;) {
    const from = i;
    while (i < chars.length && /^\s/.test(chars[i])) i++;
    const space = chars.slice(from, i).join("");
    if (i === chars.length) { out.push(space); break; }
    const first = i++;
    if (/^\p{N}$/u.test(chars[first])) {
      while (i < chars.length && i - first < 3 && /^\p{N}$/u.test(chars[i])) i++;
    } else if (/^\p{L}/u.test(chars[first])) {
      while (i < chars.length && /^\p{L}/u.test(chars[i])) i++;
    }
    const word = chars.slice(first, i);
    if (word.length <= 6) {
      out.push(space + word.join(""));
      continue;
    }
    const lower = word.join("").normalize("NFC").toLowerCase();
    let start = 0;
    let end = word.length;
    const pieces = [];
    const p = pre.find((x) => lower.startsWith(x) && word.length - x.length >= 4);
    if (p) {
      pieces.push(word.slice(0, p.length).join(""));
      start = p.length;
    }
    const sfx = suf.find((x) => lower.endsWith(x) && word.length - x.length - start >= 3);
    let tail = "";
    if (sfx) {
      tail = word.slice(word.length - sfx.length).join("");
      end = word.length - sfx.length;
    }
    const root = word.slice(start, end);
    for (let k = 0; k < root.length; k += 6) pieces.push(root.slice(k, k + 6).join(""));
    if (tail) pieces.push(tail);
    pieces[0] = space + pieces[0];
    out.push(...pieces);
  }
  return out;
}

function tokenizer(el, props, ctx, t) {
  const lang = ctx.lang;
  const sample = tr(props.sample || { fr: "Les mots courants restent parfois entiers. Comment se découpe « anticonstitutionnellement » ?", en: "Common words sometimes stay whole. How is “counterproductiveness” split?" }, lang);
  const id = `aw-tok-${Math.random().toString(36).slice(2, 8)}`;
  const area = h("textarea", { id, class: "aw-input", rows: "3", maxlength: "2000", value: sample });
  area.value = sample;
  const chips = h("p", { class: "aw-tokens", "aria-hidden": "true" });
  const stats = h("p", { class: "aw-result", "aria-live": "polite" });
  const draw = () => {
    const letters = characters(area.value);
    const toks = piecesOf(letters, lang);
    fill(chips, ...toks.map((tk, i) => h("span", { class: `aw-token is-${i % 5}`, text: tk.replace(/^\s+/, "␣") })));
    const chars = letters.length;
    stats.textContent = `${t("tokens", toks.length)} · ${t("chars", chars)}${toks.length ? ` · ${t("ratio", num(chars / toks.length, lang, 1))}` : ""}`;
  };
  area.addEventListener("input", draw);
  add(el, prompt(tr(props.prompt, lang)), h("label", { for: id, class: "aw-label", text: t("text") }), area, chips, stats,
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
    fill(bars, ...cands.map((c, i) => h("li", { class: "aw-barrow" }, h("span", { class: "aw-bar-label", text: tr(c.word, lang) }),
      h("span", { class: "aw-bar-track" }, h("span", { class: "aw-bar-fill", style: { width: `${(p[i] * 100).toFixed(1)}%` } })),
      h("span", { class: "aw-bar-val", text: `${num(p[i] * 100, lang, 0)} %` }))));
    hist.textContent = draws.length ? `${t("history")} ${draws.join(" · ")}` : "";
    return p;
  };
  const input = h("input", { type: "range", id, min: "0.1", max: "2", step: "0.1", value: "1",
    on: { input: (ev) => { T = Number(ev.target.value); tOut.textContent = num(T, lang, 1); draw(); } } });
  add(el, prompt(tr(props.prompt, lang)), h("p", { class: "aw-lead", text: lead }), bars,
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
  let next = 0;
  let compressed = false;
  const say = live(el);
  const basket = h("div", { class: "aw-basket" });
  const outside = h("ul", { class: "aw-dropped" });
  const gauge = h("strong");
  const meter = h("progress", { max: cap });
  const hint = h("p", { class: "aw-hint" });
  const more = button(t("addMsg"), () => {
    const message = script[next++];
    draw(tr(message.text, lang));
    if (more.disabled) reset.focus({ preventScroll: true });
  });
  const shrink = button(t("summarize"), () => {
    compressed = true;
    draw(tr(props.summary, lang) || t("summary"));
    more.focus({ preventScroll: true });
  });
  const reset = button(t("reset"), () => {
    next = 0;
    compressed = false;
    draw(t("reset"));
    more.focus({ preventScroll: true });
  });
  const draw = (event) => {
    // Only the original pair can be compressed. Never pull evicted messages back from outside the window.
    const messages = compressed ? [{ summary: true, size: 1, text: props.summary || t("summary") },
      ...script.slice(2, next)] : script.slice(0, next);
    const f = fit(messages, cap);
    const finished = next === script.length;
    more.disabled = finished;
    shrink.disabled = next < 2 || compressed || !!f.dropped.length;
    reset.disabled = !next;
    gauge.textContent = t("capacity", f.used, cap);
    meter.value = f.used;
    meter.setAttribute("aria-label", gauge.textContent);
    hint.textContent = f.dropped.length ? t("tryEarly") : finished ? t("full") :
      compressed ? t("space", script[0].size + script[1].size - 1) : next < 2 ? t("start") : t("canSummarise");
    fill(basket, ...f.kept.map((m) => h("div", { class: `aw-msg${m.summary ? " is-summary" : ""}` },
      h("span", {}, m.summary && props.summary && h("strong", { text: t("summary") + " · " }), tr(m.text, lang)),
      h("small", { text: m.size }))));
    fill(outside, ...f.dropped.map((m) => h("li", {}, h("span", { class: "aw-tag", text: t("out_of") }), " ", tr(m.text, lang))));
    if (event) say([event, gauge.textContent, hint.textContent].join(". "));
  };
  add(el, prompt(tr(props.prompt, lang)), gauge, meter, h("div", { class: "aw-actions" }, more, shrink, reset),
    hint, basket, outside);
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
  const svg = s("svg", { viewBox: "0 0 320 190", class: "aw-discs", "aria-hidden": "true" });
  const result = h("p", { class: "aw-result" });
  const draw = () => {
    const bn = Math.round(10 ** exp);
    const r = Math.sqrt(bn / 1000) * 70;
    fill(svg, s("circle", { cx: 60, cy: 82, r: Math.sqrt(1 / 1000) * 70, class: "aw-disc is-ref" }),
      s("text", { x: 60, y: 180, "text-anchor": "middle", class: "aw-axis-label", text: t("bn", 1) }),
      s("circle", { cx: 210, cy: 82, r, class: "aw-disc" }),
      s("text", { x: 210, y: 180, "text-anchor": "middle", class: "aw-axis-label", text: t("bn", num(bn, lang)) }));
    out.textContent = t("bn", num(bn, lang));
    fill(result, h("strong", { text: t("perToken", num(flopsPerToken(bn * 1e9), lang)) }), " ",
      h("span", { text: t("vs1", num(bn, lang)) }));
  };
  const input = h("input", { type: "range", id, min: "0", max: "3", step: "0.05", value: "1",
    on: { input: (ev) => { exp = Number(ev.target.value); draw(); } } });
  add(el, prompt(tr(props.prompt, lang)), h("div", { class: "aw-slider" }, h("label", { for: id, text: t("params") }), input, out),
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
    fill(grid, ...items.map((it, i) => h("li", {}, h("button", {
      type: "button", class: `aw-person is-${it.group} ${it.hired ? "is-hired" : ""}`, "aria-pressed": String(inSet.has(it.id)),
      "aria-label": `${gname[it.group]}, ${it.hired ? t("hired") : t("rejected")}. ${t("include")}`,
      on: { click: () => { inSet.has(it.id) ? inSet.delete(it.id) : inSet.add(it.id); draw(); grid.querySelectorAll("button")[i].focus(); say(result.textContent); } },
    }, h("span", { class: "aw-person-g", text: gname[it.group] }), h("span", { class: "aw-person-o", text: it.hired ? "✓" : "–" })))));
    const model = train(items.filter((it) => inSet.has(it.id)));
    // No observations means no measured rate. Round only after subtracting the rates.
    const [a, b] = groups.map(g => model[g.id]);
    const gap = a == null || b == null
      ? (lang === "en" ? "Select at least one record in each group to compare rates." : "Sélectionnez au moins un dossier par groupe pour comparer les taux.")
      : t("gap", num(Math.abs(a - b) * 100, lang, 1));
    fill(result, h("p", { class: "aw-muted", text: t("train") }),
      ...groups.map(({ id }) => {
        const rate = model[id];
        return h("p", { class: "aw-barrow" }, h("span", { class: "aw-bar-label", text: gname[id] }),
          rate == null ? h("span") : h("span", { class: "aw-bar-track" },
            h("span", { class: `aw-bar-fill is-${id}`, style: { width: `${rate * 100}%` } })),
          h("span", { class: "aw-bar-val", text: rate == null ? "—" : `${num(rate * 100, lang, 1)} %` }));
      }),
      h("p", {}, h("strong", { text: gap })));
  };
  add(el, prompt(tr(props.prompt, lang)), grid, result, h("p", { class: "aw-actions" },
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
  const score = button(t("score"), () => {
    scored = true;
    update();
    say(result.innerText);
  }, { disabled: true });
  let scored = false;
  const update = () => {
    const done = [];
    items.forEach((item, i) => {
      const { pick, conf } = state[i];
      const row = list.children[i];
      if (pick === null) return;
      const correct = pick === item.answer;
      const answer = { confidence: conf, correct };
      done.push(answer);
      if (!scored) return;
      row.lastChild.className = "aw-note " + (correct ? "is-right" : "is-wrong");
      row.lastChild.textContent = `${t(correct ? "correct" : "wrong")} · ${t("penalty")} ${num(brier([answer]), lang, 4)}`;
    });
    score.disabled = !done.length;
    score.textContent = `${t("score")} · ${done.length}/${items.length}`;
    if (!scored) return;
    const acc = done.filter((a) => a.correct).length / done.length;
    const conf = done.reduce((a, x) => a + x.confidence, 0) / done.length;
    const verdict = conf - acc > 0.1 ? t("over") : acc - conf > 0.1 ? t("under") : t("calibrated");
    fill(result, h("strong", { text: t("brier", num(brier(done), lang, 4)) }),
      h("p", { text: t("acc", Math.round(acc * 100), Math.round(conf * 100)) }), h("p", { text: verdict }));
  };
  fill(list, ...items.map((it, i) => {
    const id = `aw-cal-${i}-${Math.random().toString(36).slice(2, 6)}`;
    const out = h("output", { for: id, text: "70 %" });
    const buttons = [true, false].map((v) => button(t(v ? "yes" : "no"), () => {
      state[i].pick = v;
      buttons.forEach((b, j) => b.setAttribute("aria-pressed", String(v === (j === 0))));
      update();
    }, { class: "aw-opt", "aria-pressed": "false" }));
    return h("li", {}, h("p", { text: tr(it.text, lang) }),
      h("div", { class: "aw-options", role: "group", "aria-label": tr(it.text, lang) }, buttons),
      h("div", { class: "aw-slider" }, h("label", { for: id, text: t("confidence") }),
        h("input", { type: "range", id, min: "0.5", max: "1", step: "0.05", value: "0.7", "aria-valuetext": out.textContent,
          on: { input: (ev) => {
            state[i].conf = ev.target.valueAsNumber;
            out.textContent = `${Math.round(state[i].conf * 100)} %`;
            ev.target.setAttribute("aria-valuetext", out.textContent);
            if (scored) update();
          } } }), out), h("div", { role: "status" }));
  }));
  add(el, prompt(tr(props.prompt, lang)), list, h("p", { class: "aw-actions" }, score), result);
  update();
}

export function mount(el, key, props, ctx) {
  const t = strings(STR, ctx.lang);
  el.classList.add("aw-ml", `aw-${key}`);
  ({ classifier, "neural-toy": neuralToy, tokenizer, "next-word": nextWord, "context-bucket": contextBucket,
    "size-slider": sizeSlider, "bias-sort": biasSort, calibration })[key](el, props, ctx, t);
}
