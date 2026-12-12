// The model supplies text only. All element names and attributes are fixed here.
const node = tag => document.createElement(tag);

function validCell(token) {
  const [, col, row] = /^\$?([A-Z]+)\$?(\d+)$/.exec(token);
  return (col.length < 3 || col <= "XFD") && Number(row) <= 1048576;
}

function plain(parent, text, excel) {
  if (!excel) return parent.append(text);
  const refs = /(^|[^\p{L}\p{N}_$])(\$?[A-Z]{1,3}\$?[1-9]\d{0,6}(?::\$?[A-Z]{1,3}\$?[1-9]\d{0,6})?)(?![\p{L}\p{N}_$!])/gu;
  let start = 0;
  for (const match of text.matchAll(refs)) {
    const ref = match[2], pos = match.index + match[1].length;
    if (!ref.split(":").every(validCell)) continue;
    // Fiscal periods and month labels can look like unqualified cell addresses.
    if (/^(?:FY|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)(?:19|20)\d{2}$/.test(ref)) continue;
    if (/^[QTHS][1-4]$/.test(ref) &&
        (/^[\s./-]*(?:19|20)\d{2}\b/.test(text.slice(pos + ref.length)) ||
         /\b(?:19|20)\d{2}[\s./-]*$/.test(text.slice(0, pos)))) continue;
    const code = node("code");
    code.className = "ec-cell";
    code.textContent = ref;
    parent.append(text.slice(start, pos), code);
    start = pos + ref.length;
  }
  parent.append(text.slice(start));
}

function inline(tag, text, excel) {
  const element = node(tag);
  let start = 0;
  for (const match of text.matchAll(/\*\*([^*\n]+)\*\*/g)) {
    plain(element, text.slice(start, match.index), excel);
    const strong = node("strong");
    plain(strong, match[1], excel);
    element.append(strong);
    start = match.index + match[0].length;
  }
  plain(element, text.slice(start), excel);
  return element;
}

function cells(line) {
  const parts = [""];
  const s = line.trim();
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "|") parts.push("");
    else {
      if (s[i] === "\\" && s[i + 1] === "|") i++;
      parts[parts.length - 1] += s[i];
    }
  }
  if (parts[0] === "") parts.shift();
  if (parts.at(-1) === "") parts.pop();
  return parts.map(part => part.trim());
}

function tableAt(lines, index, excel) {
  if (!lines[index].includes("|") || !lines[index + 1]?.includes("|")) return;
  const separators = cells(lines[index + 1]);
  if (separators.length < 2 || separators.length > 12 || !separators.every(s => /^:?-{3,}:?$/.test(s))) return;
  const header = cells(lines[index]);
  if (header.length !== separators.length) return;
  const rows = [];
  let next = index + 2;
  while (lines[next]?.includes("|")) {
    const row = cells(lines[next++]);
    if (row.length !== header.length || rows.length === 20) return;
    rows.push(row);
  }
  if (!rows.length) return;
  const wrapper = node("div"), table = node("table");
  wrapper.className = "ec-table";
  wrapper.setAttribute("tabindex", "0");
  for (const [section, tag, data] of [["thead", "th", [header]], ["tbody", "td", rows]]) {
    const group = node(section);
    for (const row of data) {
      const tr = node("tr");
      for (const text of row) {
        const cell = inline(tag, text, excel);
        if (tag === "th") cell.setAttribute("scope", "col");
        tr.append(cell);
      }
      group.append(tr);
    }
    table.append(group);
  }
  wrapper.append(table);
  return { wrapper, next };
}

export function renderReply(text, host) {
  const fragment = document.createDocumentFragment();
  const lines = text.split(/\r\n?|\n/);
  const excel = host === "excel";
  const bullet = /^\s*[-+*•]\s+(\S.*)$/;
  let paragraph = [];
  function flush() {
    if (paragraph.length) fragment.append(inline("p", paragraph.join("\n"), excel));
    paragraph = [];
  }
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    const table = tableAt(lines, i, excel);
    if (table) {
      flush();
      fragment.append(table.wrapper);
      i = table.next;
    } else if (bullet.test(line)) {
      flush();
      const list = node("ul");
      while (i < lines.length && bullet.test(lines[i])) {
        list.append(inline("li", lines[i++].replace(bullet, "$1"), excel));
      }
      fragment.append(list);
    } else {
      if (line.trim()) paragraph.push(line);
      else flush();
      i++;
    }
  }
  flush();
  return fragment;
}
