// The chat gets the computed values alongside the editable file. No second upload or sample data.
import { h, state } from "./core.js";

const style = new URL("./kpi.css", import.meta.url);
if (!document.querySelector(`link[href="${style}"]`))
  document.head.append(h("link", { rel: "stylesheet", href: style.href }));

const box = (cls, ...children) => h("div", {class:"kd-" + cls}, ...children);

function bar(row, low, high) {
  const svg = (tag, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [attr, value] of Object.entries(attrs)) node.setAttribute(attr, value);
    return node;
  };
  const y = n => 147 - 144 * ((n - low) / (high - low));
  const chart = svg("svg", {viewBox:"0 0 100 150", preserveAspectRatio:"none", "aria-hidden":"true"});
  for (const p of [3,51,99,147,y(0)])
    chart.append(svg("path", {d:"M0 " + p + "h100", stroke:"var(--line)", "stroke-width":p === y(0) ? 2 : 1}));
  const a = y(0), b = y(row.value);
  const height = Math.abs(a - b);
  chart.append(svg("rect", {x:23, y:Math.min(a,b), width:54, height, rx:Math.min(5,height/2),
    fill:row.value < 0 ? "var(--danger-ink)" : "var(--kd-bar)"}));
  if (row.target != null) {
    chart.append(svg("path", {d:"M18 " + y(row.target) + "h64", stroke:"var(--surface)", "stroke-width":7}));
    chart.append(svg("path", {d:"M19 " + y(row.target) + "h62", stroke:"var(--kd-goal)", "stroke-width":4}));
  }
  return chart;
}

function trend(data, t, number, percent) {
  const {group, value, items} = data;
  if (items.length < 2 || !items.every(r => /^\d{4}$/.test(r.label) && Number.isFinite(r.value))) return [];
  const first = items[0], last = items.at(-1), years = last.label - first.label;
  if (years <= 0 || !items.every((r,i) => !i || Number(r.label) > Number(items[i-1].label))) return [];
  const delta = Number((last.value - first.value).toPrecision(14));
  const span = first.label + " – " + last.label;
  const signed = s => delta > 0 ? "+" + s : s;
  const metric = (label, v, note) => box("card", h("span", {}, label),
    h("strong", {class:v.length > 10 ? "kd-wide" : null}, v), h("small", {}, note));
  const stats = box("stats", metric(value, number(last.value), last.label),
    metric(t("Écart", "Change"), signed(number(delta)), span),
    first.value > 0 ? metric(t("Variation", "Growth"), signed(percent(delta / first.value)), span)
      : metric(t("Valeur initiale", "Initial value"), number(first.value), first.label));
  const values = items.map(r => r.value);
  const lo = Math.min(...values), hi = Math.max(...values);
  const points = items.map(r => [(r.label - first.label) * 100 / years, hi === lo ? 50 : 92 - 84 * ((r.value-lo)/(hi-lo))]);
  const plot = box("line");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 100 100");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", "M" + points.map(p => p.join(" ")).join(" L"));
  path.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(path);
  const guide = box("guide"), marker = box("point"), readout = h("strong", {});
  plot.append(svg);
  for (const [x,y] of points) {
    const dot = box("observation");
    dot.style.left = x + "%";
    dot.style.top = y + "%";
    plot.append(dot);
  }
  plot.append(guide, marker);
  const describe = row => row.label + " · " + number(row.value);
  const pick = i => {
    const [x,y] = points[i];
    guide.style.left = marker.style.left = x + "%";
    marker.style.top = y + "%";
    readout.textContent = describe(items[i]);
    plot.setAttribute("aria-valuenow", i+1);
    plot.setAttribute("aria-valuetext", readout.textContent);
  };
  plot.setAttribute("role","slider");
  plot.tabIndex = 0;
  plot.setAttribute("aria-label", value + " · " + group);
  plot.setAttribute("aria-valuemin",1);
  plot.setAttribute("aria-valuemax",items.length);
  const pointer = event => {
    const rect = plot.getBoundingClientRect();
    const x = 100 * (event.clientX - rect.left) / rect.width;
    pick(points.reduce((best,p,i) => Math.abs(p[0]-x) < Math.abs(points[best][0]-x) ? i : best, 0));
  };
  plot.addEventListener("pointermove",pointer);
  plot.addEventListener("pointerdown",pointer);
  plot.addEventListener("keydown",event => {
    const i = Number(plot.getAttribute("aria-valuenow")) - 1;
    const next = {Home:0,End:items.length-1,ArrowLeft:i-1,ArrowDown:i-1,ArrowRight:i+1,ArrowUp:i+1}[event.key];
    if (!Number.isInteger(next)) return;
    event.preventDefault();
    pick(Math.max(0, Math.min(next, items.length-1)));
  });
  pick(items.length-1);
  const axis = box("scale", h("span", {}, number(hi)), hi !== lo && h("span", {}, number(lo)));
  const chart = box("chart", box("legend", h("h3", {}, t("Évolution annuelle","Annual trend")), readout),
    box("curve", axis, plot, box("years", h("span", {}, first.label), h("span", {}, last.label))));
  const table = box("table", h("table", {},
    h("thead", {}, h("tr", {}, h("th", {scope:"col"}, group), h("th", {scope:"col"}, value))),
    h("tbody", {}, items.map(row => h("tr", {}, h("th", {scope:"row"}, row.label), h("td", {}, number(row.value)))))));
  table.tabIndex = 0;
  return [stats, chart, h("details", {}, h("summary", {}, t("Afficher les données", "View data")), table)];
}

function draw(data, t, number, percent) {
  if (data.trend === true) return trend(data, t, number, percent);
  const {group, value, cost, target, total, total_cost: spent, total_target: goal, items} = data;
  const metric = (name, n, sub) => box("card", h("span", {}, name),
    h("strong", {class:n.length > 10 ? "kd-wide" : null}, n), h("small", {}, sub));
  const cases = t("lignes", "rows");
  const stats = box("stats", metric(value, number(total), "Total · " + number(data.rows) +
    " " + (data.rows === 1 ? t("ligne", "row") : cases)));
  if (spent != null) stats.append(metric(total > 0 ? t("Taux de marge brute", "Gross margin") : t("Marge brute", "Gross profit"),
    total > 0 ? percent((total - spent)/total) : number(Number((total - spent).toPrecision(15))), cost + " · " + number(spent)));
  else if (!data.combined && items.length > 1) stats.append(metric(t("Moyenne par groupe", "Group average"), number(Number((total/items.length).toFixed(2)) || total/items.length), group));
  if (goal != null) stats.append(metric(goal > 0 ? t("Atteinte de l’objectif", "Target attainment") : target,
    goal > 0 ? percent(total/goal) : number(goal), goal > 0 ? target + " · " + number(goal) : t("Total", "Total")));
  else if (!data.combined && items.length > 1) {
    const best = items.reduce((a,b) => a.value >= b.value ? a : b);
    stats.append(metric("Maximum", number(best.value), best.label));
  }
  if (data.combined && stats.childElementCount < 3)
    stats.append(metric(t("Groupes détaillés","Groups shown individually"), String(items.length - 1), items.at(-1).label));
  if (items.length === 1 && stats.childElementCount < 3) stats.append(metric(group, items[0].label, ""));
  const points = items.flatMap(row => [row.value, row.target ?? 0]);
  const low = Math.min(0, ...points), high = Math.max(0, ...points);
  const graph = box("bars");
  graph.tabIndex = 0;
  graph.role = "group";
  graph.setAttribute("aria-label", value + " · " + group);
  for (const row of items) {
    const name = [row.label, number(row.value), row.target == null ? null : target + " " + number(row.target)]
      .filter(part => part != null).join(" · ");
    const column = box("column", h("b", {}, number(row.value)), bar(row, low, low === high ? 1 : high),
      h("span", {}, row.label));
    column.title = name;
    graph.append(column);
  }
  const key = box("key", h("span", {}, value), goal != null && h("span", {}, target));
  const dimension = group === group.toUpperCase() ? group : group[0].toLowerCase() + group.slice(1);
  const chart = box("chart", box("legend", h("h3", {}, value + t(" par ", " by ") + dimension), key), graph);
  // Compare at the precision of the import, including fractional amounts.
  const units = n => BigInt(n.toLocaleString("en", {minimumFractionDigits:8, useGrouping:false}).replace(".", ""));
  const fmt = n => number(Number(n) / 1e8);
  const signed = n => (n > 0 ? "+" : "") + fmt(n);
  const headers = [group, value, spent != null && cost, goal != null && target,
    goal != null && t("Écart", "Variance")].filter(Boolean);
  const tr = row => h("tr", {}, h("th", {scope:"row"}, row.label), [row.value,row.cost,row.target]
    .filter(n => n != null).map(n => h("td", {}, number(n))),
    row.target != null && h("td", {}, signed(units(row.value) - units(row.target))));
  const table = h("table", {}, h("thead", {}, h("tr", {}, headers.map(s => h("th", {scope:"col"}, s)))),
    h("tbody", {}, items.map(tr)), h("tfoot", {}, tr({label:"Total", value:total, cost:spent, target:goal})));
  const scroll = box("table", table);
  scroll.tabIndex = 0;
  const parts = [stats, chart];
  if (!data.combined && goal > 0 && items.every(r => r.target > 0)) {
    let below = 0, missing = 0n, above = 0n, min = 0n, label;
    for (const item of items) {
      const gap = units(item.value) - units(item.target);
      if (gap < 0) { below++; missing -= gap; } else above += gap;
      if (gap < min) { min = gap; label = item.label; }
    }
    const net = units(total) - units(goal);
    const line = (key, n) => h("tr", {}, h("th", {scope:"row"}, key), h("td", {}, n));
    parts.push(h("details", {class:"kd-gap"}, h("summary", {},
      t("Revue des écarts", "Variance review"), h("strong", {}, signed(net))),
      box("table", h("table", {}, h("tbody", {},
        line(t("Écart net", "Net variance"), signed(net)),
        line(t("Groupes sous la cible", "Groups below target"), below + " / " + items.length),
        line(t("Manque cumulé", "Total shortfall"), fmt(missing)),
        line(t("Dépassements cumulés", "Total excess"), fmt(above)),
        below > 0 && line(t("Écart négatif maximal", "Largest shortfall") + " · " + label, fmt(min)))))));
  }
  return [...parts, h("details", {}, h("summary", {}, t("Afficher les données", "View data")), scroll)];
}


export function showReport(host, data) {
  if (!Array.isArray(data.items) || !data.items.length || data.items.length > 24) return;
  const en = state.prefs.lang === "en";
  const t = (fr, other) => en ? other : fr;
  const locale = t("fr-FR", "en-GB");
  const plain = new Intl.NumberFormat(locale, {maximumFractionDigits:6}).format;
  const scientific = new Intl.NumberFormat(locale, {notation:"scientific", maximumFractionDigits:5}).format;
  const number = n => (n && Math.abs(n)<1e-6) || plain(n).length > 14 ? scientific(n) : plain(n);
  const ratio = new Intl.NumberFormat(locale, {style:"percent", maximumFractionDigits:1}).format;
  const percent = n => ratio(Number(n.toPrecision(14)));
  host.replaceChildren(...draw(data, t, number, percent));
}

// Worksheet titles are untrusted data. Keep them out of drafts, command text and stored answers.
export function sheetPicker(host, choice, fill) {
  const rows = choice.entries, docs = state.conv?.attachments;
  const single = rows?.length === 1 && rows[0]?.purpose === "dashboard" && rows[0].period === 0;
  if (!host.isConnected || !Array.isArray(rows) || ![1,2].includes(rows.length) ||
      !Array.isArray(docs) || docs.length !== (single ? 1 : 2) || rows.some(({period,names}) =>
        ![0,1].includes(period) || !Array.isArray(names) || !names.length || names.length > 64 ||
        names.some(n => typeof n !== "string" || !n || n.length > 64))) return;
  const original = docs.slice();
  const en = state.prefs.lang === "en";
  const L = (fr, english) => en ? english : fr;
  const labels = single ? [L("Feuille à analyser","Worksheet")] : [L("Référence","Baseline"), L("Période comparée","Comparison period")];
  const values = choice.values ??= rows.map(row => row.names.length === 1 ? 1 : 0);
  const notice = h("small",{role:"status"});
  const apply = h("button", {type:"button", class:"btn btn-primary", onclick:() => {
    const draft = document.getElementById("composer-input");
    if (!draft || !host.isConnected) return;
    const current = state.conv?.attachments;
    if (current?.length !== original.length || original.some((doc,i)=>doc!==current[i] || !doc.sent || doc.lost)) {
      notice.textContent = single ? L("Le fichier a changé. Relancez l’analyse.","The file changed. Restart the analysis.")
                                  : L("Les fichiers ont changé. Relancez la comparaison.","Files have changed. Restart the comparison.");
      return;
    }
    if (draft.value.trim() && choice.last !== draft.value) {
      notice.textContent = L("Votre brouillon est conservé. Videz-le pour utiliser la sélection.",
                             "Draft kept. Clear it to use the selection.");
      draft.focus();
      return;
    }
    const [a,b] = values;
    const prompt = b ? L(`Feuilles visibles n° ${a} et ${b}.`,`Visible sheets #${a} and #${b}.`)
                     : L(`Feuille visible n° ${a}.`,`Visible sheet #${a}.`);
    choice.last = prompt;
    notice.textContent = "";
    fill(prompt);
  }},L("Utiliser la sélection","Use selection"));
  const update = () => {apply.disabled = values.includes(0)};
  const fields = rows.map(({period,names},index) => {
    const name = original[period].name;
    const options = names.map((title,i)=>h("option",{value:i+1,text:(i+1)+" · "+title}));
    const picker = h("select", {onchange:e=>{
      values[index] = Number(e.target.value);
      notice.textContent = "";
      update();
    }}, names.length>1 && h("option",{value:"0",text:L("Choisir une feuille","Choose a sheet")}), options);
    picker.value = String(values[index]);
    return h("label",{},h("strong",{text:labels[period]}), h("span",{text:name,title:name,dir:"auto"}), picker);
  });
  update();
  host.className = "kd-sheets";
  host.replaceChildren(...fields, apply, notice);
  requestAnimationFrame(() => {
    const rect = host.getBoundingClientRect(), dock = document.getElementById("dock");
    const bottom = dock?.getBoundingClientRect().top ?? innerHeight;
    if (rect.top > 0 && rect.top < bottom && rect.bottom > bottom - 12)
      document.getElementById("scroll")?.scrollBy(0, rect.bottom - bottom + 12);
  });
}
