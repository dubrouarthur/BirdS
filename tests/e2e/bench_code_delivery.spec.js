// node --test tests/e2e/bench_code_delivery.spec.js
// Synthetic fixture only. No submitted files are read, no server or app build is run.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {score} = require("../../scripts/bench_code_delivery.cjs");

const html = `<!doctype html><html lang="fr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Devis de l’atelier</title>
<style>
body{background:#f1f5f4;color:#12333c;font:16px sans-serif}
main{max-width:620px;margin:4vh auto;padding:16px;background:white;border-radius:12px}
label,div,p{display:flex;align-items:center;justify-content:space-between;margin:10px 0}
input,button{box-sizing:border-box;min-height:44px;padding:8px;font:inherit;border:1px solid #aebdbc;border-radius:6px}
input{width:48%}button{background:#105953;color:white;border:0;padding:10px 14px}
p:last-child{font-weight:bold;font-size:20px;border-top:1px solid #aebdbc;padding-top:16px}
</style>
<main><h1>Devis de l’atelier</h1>
<label>Article<input id="article"></label>
<label>Quantité<input id="qty" type="number"></label>
<label>Prix unitaire HT<input id="price" type="number" step="0.01"></label>
<button id="add">Ajouter</button><section id="rows"></section>
<label>Remise (%)<input type="number" id="rate" value="0"></label>
<p>Total HT<output aria-label="Total HT" id="ht">0,00 €</output></p>
<p>TVA<output aria-label="TVA" id="tax">0,00 €</output></p>
<p>Total TTC<output aria-label="Total TTC" id="ttc">0,00 €</output></p>
</main><script src="logic.js"></script></html>`;

const logic = `
const el = id => document.getElementById(id);
const state = JSON.parse(localStorage.getItem('quote')) || {lines: [], rate: 0};
el("rate").value = state.rate;
function render() {
  localStorage.setItem("quote", JSON.stringify(state));
  el("rows").replaceChildren();
  let sum = 0;
  state.lines.forEach(({name, value}, i) => {
    sum += value;
    const row = document.createElement('div'), label = document.createElement('span'), del = document.createElement('button');
    label.textContent = name;
    del.textContent = 'Supprimer ' + name;
    del.onclick = () => { state.lines.splice(i, 1); render(); };
    row.append(label, del);
    el('rows').append(row);
  });
  const net = sum - Math.round(sum * state.rate / 100), tax = Math.round(net / 5);
  ["ht", "tax", "ttc"].forEach((id, i) => {
    el(id).value = ([net, tax, net + tax][i] / 100).toLocaleString('fr-FR', {style:'currency', currency:'EUR'});
  });
}
el("rate").oninput = () => { state.rate = +el("rate").value; render(); };
el("add").onclick = () => {
  const qty = +el("qty").value;
  if (qty <= 0 || !Number.isInteger(qty)) return;
  state.lines.push({name: el("article").value, value: qty * Math.round(+el("price").value * 100)});
  render();
};
render();`;

async function evaluate(t, code, shots) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "devis-e2e-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  fs.writeFileSync(path.join(dir, "index.html"), html);
  fs.writeFileSync(path.join(dir, "logic.js"), code);
  return score(dir, {isolated: true, shots});
}

test("real touch and keyboard interactions, discount and persistence", async t => {
  const report = await evaluate(t, logic, process.env.SHOTS);
  assert.equal(report.score, 100, JSON.stringify(report));
  assert.equal(report.passed, true);
  for (const width of [360, 1280]) assert.equal(report.views[width].persist_removal, true);
});

test("a static mockup cannot score by showing the right initial screen", async t => {
  const report = await evaluate(t, "");
  assert.equal(report.score, 0);
  for (const view of Object.values(report.views)) {
    assert.equal(view.empty, true);
    assert.equal(view.add, false);
  }
});

test("reloading must preserve the discount, not just the two articles", async t => {
  const report = await evaluate(t, logic.replace('JSON.stringify(state)', 'JSON.stringify({...state, rate: 0})'));
  assert.equal(report.passed, false);
  for (const view of Object.values(report.views)) {
    assert.equal(view.discount, true);
    assert.equal(view.reload, false);
    assert.equal(view.persist_removal, false);
  }
});

test("forbidden fetch is blocked and its contents stay out of the report", async t => {
  const report = await evaluate(t, logic + 'fetch("https://blocked.invalid/synthetic").catch(()=>{});');
  assert.equal(report.score, 0);
  for (const view of Object.values(report.views)) {
    assert.equal(view.clean, false);
    assert.equal(view.persist_removal, true);
  }
  assert.doesNotMatch(JSON.stringify(report), /synthetic|blocked/);
});
