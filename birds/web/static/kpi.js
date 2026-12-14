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

function draw(data, t, number, percent) {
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
  const headers = [group, value, spent != null && cost, goal != null && target].filter(Boolean);
  const tr = row => h("tr", {}, h("th", {scope:"row"}, row.label), [row.value,row.cost,row.target]
    .filter(n => n != null).map(n => h("td", {}, number(n))));
  const table = h("table", {}, h("thead", {}, h("tr", {}, headers.map(s => h("th", {scope:"col"}, s)))),
    h("tbody", {}, items.map(tr)), h("tfoot", {}, tr({label:"Total", value:total, cost:spent, target:goal})));
  const scroll = box("table", table);
  scroll.tabIndex = 0;
  const parts = [stats, chart];
  if (!data.combined && goal > 0 && items.every(r => r.target > 0)) {
    // Imports have at most eight decimals. Compare exact differences, preserving source order on ties.
    const units = n => BigInt(n.toLocaleString("en", {minimumFractionDigits:8, useGrouping:false}).replace(".", ""));
    const fmt = n => number(Number(n) / 1e8);
    let below = 0, missing = 0n, above = 0n, min = 0n, label;
    for (const item of items) {
      const gap = units(item.value) - units(item.target);
      if (gap < 0) { below++; missing -= gap; } else above += gap;
      if (gap < min) { min = gap; label = item.label; }
    }
    const net = units(total) - units(goal);
    const line = (key, n) => h("tr", {}, h("th", {scope:"row"}, key), h("td", {}, n));
    parts.push(h("details", {class:"kd-gap"}, h("summary", {}, t("Revue des écarts", "Variance review")),
      box("table", h("table", {}, h("tbody", {},
        line(t("Écart net", "Net variance"), (net > 0 ? "+" : "") + fmt(net)),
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
