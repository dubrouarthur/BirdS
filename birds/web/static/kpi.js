// Loaded on demand. The example opens offline. Only an explicit import, change or export calls Bird.
import { activeMode, h, icon, state } from "./core.js";

const style = new URL("./kpi.css", import.meta.url);
if (!document.querySelector(`link[href="${style}"]`))
  document.head.append(h("link", { rel: "stylesheet", href: style.href }));

function sample(en) {
  const columns = en ? ["Month", "Sales", "Costs", "Target"] : ["Mois", "Ventes", "Coûts", "Objectif"];
  const months = en ? ["Jan", "Feb", "Mar", "Apr", "May", "Jun"] : ["Jan", "Fév", "Mars", "Avr", "Mai", "Juin"];
  const items = months.map((label, i) => ({
    label, value: [72,86,80,114,108,140][i], cost: [50,60,56,74,72,96][i], target: [78,82,88,95,105,112][i],
  }));
  const csv = [columns, ...items.map(row => Object.values(row))].map(row => row.join(";")).join("\n");
  const sum = key => items.reduce((n, item) => n + item[key], 0);
  return {
    file: { filename: en ? "Sales.csv" : "Ventes.csv", content: btoa(Array.from(new TextEncoder().encode(csv),
      byte => String.fromCharCode(byte)).join("")) },
    data: { columns, numeric: columns.slice(1), sheet:"", sheets:[], rows:items.length,
      group:columns[0], value:columns[1], cost:columns[2], target:columns[3], items,
      total:sum("value"), total_cost:sum("cost"), total_target:sum("target") },
  };
}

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
  else if (items.length > 1) stats.append(metric(t("Moyenne par groupe", "Group average"), number(total/items.length), group));
  if (goal != null) stats.append(metric(goal > 0 ? t("Atteinte de l’objectif", "Target attainment") : target,
    goal > 0 ? percent(total/goal) : number(goal), goal > 0 ? target + " · " + number(goal) : t("Total", "Total")));
  else if (items.length > 1) {
    const best = items.reduce((a,b) => a.value >= b.value ? a : b);
    stats.append(metric("Maximum", number(best.value), best.label));
  }
  if (stats.childElementCount < 3) stats.append(metric(group, items[0].label, ""));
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
  if (goal > 0 && items.every(r => r.target > 0)) {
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

function encode(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({filename:file.name, content:reader.result.split(",")[1]});
    reader.onerror = reader.onabort = () => reject(new Error());
    reader.readAsDataURL(file);
  });
}

export function openKpi(initial) {
  const previous = document.getElementById("kpi-dialog");
  if (previous) return previous;
  const returnTo = document.activeElement;
  const en = state.prefs.lang === "en";
  const lang = en ? "en" : "fr";
  const t = (fr, other) => en ? other : fr;
  const locale = t("fr-FR", "en-GB");
  const plain = new Intl.NumberFormat(locale, {maximumFractionDigits:6}).format;
  const scientific = new Intl.NumberFormat(locale, {notation:"scientific", maximumFractionDigits:5}).format;
  const number = n => (n && Math.abs(n)<1e-6) || plain(n).length > 14 ? scientific(n) : plain(n);
  const ratio = new Intl.NumberFormat(locale, {style:"percent", maximumFractionDigits:1}).format;
  const percent = n => ratio(Number(n.toPrecision(14)));
  const dialog = h("dialog", {id:"kpi-dialog", "aria-labelledby":"kd-title"});
  const file = h("input", {id:"kpi-file", type:"file", accept:".csv,.xlsx", hidden:true});
  const choose = h("button", {type:"button", id:"kpi-import", onclick:() => file.click(), autofocus:true},
    icon("upload"), t("Importer", "Import"));
  const close = h("button", {type:"button", class:"kd-close", onclick:() => dialog.close(),
    "aria-label":t("Fermer", "Close")}, icon("cross"));
  const save = h("button", {type:"button", id:"kpi-export", onclick:() => request("export")},
    icon("download"), t("Exporter en .pptx", "Export .pptx"));
  const status = h("span", {role:"status"});
  const error = h("p", {class:"kd-error", role:"alert"});
  const warning = h("p", {class:"kd-warning", role:"status"});
  const sourceName = h("strong");
  const map = box("fields");
  const controls = {};
  for (const [key, label] of Object.entries({sheet:t("Feuille","Sheet"), group:t("Grouper par","Group by"),
    value:t("Valeur à sommer","Value to sum"), cost:t("Coûts","Costs"), target:t("Objectif","Target")})) {
    const select = h("select", {name:key, onchange:() => request(key)});
    controls[key] = select;
    map.append(h("label", {}, label, select));
  }
  const options = h("details", {class:"kd-map"}, h("summary", {}, icon("make_sheet"), sourceName,
    h("span", {}, t("Colonnes","Columns"))), map);
  const preview = box("preview");
  const body = box("body", error, options, warning, preview);
  const example = sample(en);
  let source = example.file, snapshot = example.data, pending;
  function sync() {
    for (const [key, select] of Object.entries(controls)) {
      const names = key === "sheet" ? snapshot.sheets : key === "group" ? snapshot.columns : snapshot.numeric;
      const optional = key === "cost" || key === "target";
      select.replaceChildren(...names.map(s => h("option", {
        value:s, disabled:(optional && (s === snapshot.value || s === snapshot.group)) ||
          (key === "group" && s === snapshot.value) || (key === "value" && s === snapshot.group),
      }, s)));
      if (optional) select.prepend(h("option", {value:"-"}, t("Aucun","None")));
      select.value = snapshot[key] || (optional ? "-" : "");
      select.parentElement.hidden = key === "sheet" && !names.length;
    }
  }
  function show() {
    sync();
    sourceName.textContent = (source === example.file ? t("Exemple · ","Example · ") : "") + source.filename;
    sourceName.title = sourceName.textContent;
    warning.textContent = snapshot.warnings?.join(" ") || "";
    preview.replaceChildren(...draw(snapshot, t, number, percent));
  }
  const fallback = t("Calcul indisponible. Réessayez.", "Could not calculate. Please try again.");
  async function request(action, selected) {
    if (pending) return;
    const controller = new AbortController();
    pending = controller;
    const timer = setTimeout(() => controller.abort(), 30000);
    const exporting = action === "export";
    let failure;
    error.textContent = "";
    status.textContent = exporting ? t("Export en cours…","Exporting…") : t("Calcul en cours…","Calculating…");
    const active = document.activeElement;
    const fields = [choose, save, ...Object.values(controls)];
    fields.forEach(el => el.disabled = true);
    try {
      const next = selected ? await encode(selected) : source;
      const mapping = {};
      for (const [key, select] of Object.entries(controls))
        mapping[key] = selected || (action === "sheet" && key !== "sheet") ? "" : select.value;
      for (const key of ["cost","target"])
        if (mapping[action] && action !== key && action !== "sheet" && mapping[key] === mapping[action]) mapping[key] = "-";
      const mode = activeMode();
      const response = await fetch("/api/kpi", {
        method:"POST", redirect:"error", mode:"same-origin", signal:controller.signal,
        headers:{"Content-Type":"application/json", "X-Bird-Mode":mode, "X-Bird-Lang":lang,
          ...(mode !== "demo" && state.prefs.access ? {"X-Bird-Access":state.prefs.access} : {})},
        body:JSON.stringify({...next, ...mapping, lang, export:exporting}),
      });
      if (!response.ok || !exporting) {
        const result = await response.json();
        if (!response.ok || !result.ok || !result.data) {
          failure = result.message;
          throw new Error();
        }
        if (!dialog.open) return;
        source = next;
        snapshot = result.data;
        show();
        if (selected) options.open = true;
        status.textContent = t("Indicateurs à jour","Dashboard updated");
      } else {
        const blob = await response.blob();
        if (!dialog.open) return;
        if (await blob.slice(0,2).text() !== "PK") throw new Error();
        if (!dialog.open) return;
        const url = URL.createObjectURL(blob);
        const link = h("a", {href:url, download:"Bird-KPI.pptx", hidden:true});
        dialog.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60000);
        status.textContent = t("Téléchargement lancé","Download started");
      }
    } catch {
      sync();
      status.textContent = "";
      error.textContent = (controller.signal.aborted ? t("Délai dépassé. Réessayez.", "Timed out. Please try again.")
        : failure || fallback) + (exporting ? "" : t(" Le tableau précédent reste affiché.", " The previous dashboard is still shown."));
      error.scrollIntoView({block:"nearest"});
    } finally {
      clearTimeout(timer);
      pending = null;
      fields.forEach(el => el.disabled = false);
      if (dialog.open && fields.includes(active) && !dialog.contains(document.activeElement))
        active.focus({preventScroll:true});
    }
  }
  file.onchange = () => load(file.files[0]);
  function load(selected) {
    file.value = "";
    if (!selected) return;
    if (!/\.(csv|xlsx)$/i.test(selected.name) || !selected.size || selected.size > 2097152) {
      status.textContent = "";
      error.textContent = t("Choisissez un CSV ou un XLSX non vide de 2 Mo maximum.", "Choose a non-empty CSV or XLSX up to 2 MB.");
      body.scrollTop = 0;
      return;
    }
    if (activeMode() === "local" && !window.confirm(t(
      "Le mode KPI calcule sur le serveur Bird. Envoyer ce fichier pour le calcul et les exports de ce tableau de bord ?",
      "KPI calculations run on the Bird server. Send this file there to calculate and export this dashboard?"
    ))) return;
    request("import", selected);
  }
  dialog.append(box("head", icon("make_chart"), h("h2", {id:"kd-title"}, t("Tableau de bord KPI","KPI dashboard")),
    file, choose, close), body, box("foot", h("div", {}, status,
    h("small", {}, t("CSV ou XLSX · 2 Mo max. · Calcul sur le serveur Bird", "CSV or XLSX · 2 MB max. · Calculated on Bird’s server"))), save));
  dialog.onclose = () => {
    pending?.abort();
    dialog.remove();
    if (returnTo?.isConnected) returnTo.focus({preventScroll:true});
  };
  show();
  document.body.append(dialog);
  dialog.showModal();
  if (initial) load(initial);
  return dialog;
}
