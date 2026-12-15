import assert from "node:assert/strict";
import { test } from "node:test";
import { install } from "../fixtures/fakedom.mjs";
import { plot } from "../../birds/web/static/native-chart.js";

const document = install();
document.createElementNS = (_,tag) => document.createElement(tag);

function render(lang,values,options={}) {
  const button = document.createElement("button");
  const chart = {kind:"column",labels:["Europe","Asia"],series:[{name:"Total",values}],...options};
  plot(button,{chart,w:.85,h:.6},16/9,lang);
  const svg = button._all();
  return {
    labels:svg.filter(n=>n.tagName==="TEXT" && n.getAttribute("font-weight")==="600").map(n=>n.textContent),
    values:svg.filter(n=>n.dataset.value!=null).map(n=>Number(n.dataset.value)),
    titles:svg.filter(n=>n.tagName==="TITLE").map(n=>n.textContent),
    aria:button.getAttribute("aria-label")
  };
}

for (const [lang,expected] of [["fr",["44 625","45 517,5"]],["en",["44,625","45,517.5"]]]) {
  test(`native chart keeps the KPI amount in labels, tooltips and accessible name (${lang})`,()=>{
    const values=[44625,45517.5];
    for (const kind of ["column","doughnut"]) {
      const actual=render(lang,values,{kind});
      assert.deepEqual(actual.values,values);
      assert.deepEqual(actual.labels,expected);
      assert.deepEqual(actual.titles,[`Total · Europe · ${expected[0]}`,`Total · Asia · ${expected[1]}`]);
      assert.ok(actual.aria.includes(actual.titles[1]));
    }
  });
}

test("native amounts keep integer digits, fractional units and very small values",()=>{
  assert.deepEqual(render("en",[1234567,-45517.25],{unit:"kg"}).labels,["1,234,567 kg","-45,517.25 kg"]);
  assert.deepEqual(render("fr",[.000012,17.625]).labels,["0,000012","17,625"]);
});

test("native percentage format scales ratios once and keeps literal percentage points",()=>{
  assert.deepEqual(render("fr",[.125,.5625],{format:"percent"}).labels,["12,5 %","56,25 %"]);
  assert.deepEqual(render("en",[12.5,56.25],{unit:"%"}).labels,["12.5 %","56.25 %"]);
});
