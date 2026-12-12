---
name: bird-excel
description: "Bird's Excel workbook (budget, forecast, cash flow, tracker, schedule, dashboard) with make_excel: assumptions, real formulas, totals, chart, recalculated by Bird."
---

# Excel workbook with Bird
When: the person asks for a calculation table to keep, fill in or share.
Optional theme= ideas for new files. atlas (ranked bars and totals), iris (inputs driving scenarios), print (ledger and balances), rosewood (budget with gaps highlighted), tide (line below monthly figures), citron (targets and deltas), sienna (inventory by material). Adapt freely. Preserve branding on edits.
1. Their figures when given; public data is looked up (get_statistics); otherwise realistic example values, each noted « exemple à remplacer », never presented as facts.
2. One make_excel call (birdsheet script, described by the tool): an assumptions sheet the formulas read, tables in real formulas (never a total typed by hand), a format on every number column, a total row, a chart whose title says the point, a summary with the key figures first. Label editable inputs separately from calculations, show units and keep the chart clear of populated cells.
3. Bird recalculates every formula and checks the results: read the tool's answer, fix the script when a cell is in error, then call the tool again.
4. To change it (« add a sheet », « add a margin column »): the same tool with path and replace.
5. Your answer: what the workbook does and how to read it, in two or three sentences; do not copy its figures into a table.
