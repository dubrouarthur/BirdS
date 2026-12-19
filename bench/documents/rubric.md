# Bird Office mini-panel

This independent evaluator scores one local Office file per prompt in `design-tasks.json`. It imports no Bird code. The evaluator, synthetic controls and prompts are pinned in `SHA256SUMS`. The rubric was frozen before inspecting any model output. Use the same files for all harnesses. Keep the evaluator outside the generation environment.

## Reproduction

Use an isolated, unprivileged worker with a read-only filesystem, no network, no credentials and limits on memory, CPU and wall time. Pass only the candidate bytes and the family assigned by the evaluation driver. Never import code from the candidate directory. The validated dependencies were openpyxl 3.1.5, python-docx 1.2.0 and python-pptx 1.0.2. The tests also require pytest.

```sh
sha256sum -c SHA256SUMS
python -B -m pytest -q -p no:cacheprovider test_office_grade.py
```

```python
from office_grade import grade

checks = grade("xlsx", candidate_bytes)  # or "pptx", "docx"
fraction = sum(checks.values()) / len(checks)
complete = all(checks.values())
```

Use three independent attempts per task and candidate. Count a missing output as eight failures by supplying empty bytes. Report the individual checks and the number of fully passed tasks separately. A 24-check total over three files is a diagnostic on these prompts. It does not estimate a general success rate or a Harness Hub leaderboard score.

## Eight equally weighted checks per file

| Family | Checks |
|---|---|
| XLSX | Two named sheets with visible worksheets, exact sales inputs, row multiplication formulas, live total and text label, native column chart anchored below row 3, category and revenue references, bold frozen header, euro formatting on source prices and revenues |
| PPTX | Three widescreen slides, cover texts, editable vertical column chart with heading on slide two, ordered categories and signed values in the chart cache, matching source cells reached through chart formulas, recommendation with Lille and total, text sizes, geometry |
| DOCX | Ordered Title and Heading 1 styles, native table between the two sections, exact table values, bold repeating header, recommendation naming Lille, Finance and date under Action, automatic PAGE field in a footer, short single-section structure without forced page breaks |

The negative controls deliberately replace formulas by constants, redirect a chart reference, detach the embedded data from the PowerPoint cache, cause overlapping boxes and undersized text, change PAGE to NUMPAGES, insert a page break and supply malformed packages. The tests generate all examples in memory.

## Interpretation and boundaries

The evaluator inspects ZIP and XML structure and reopens the bytes through Office readers. It never executes document code, refreshes links, calculates formulas, launches Office or renders pages. It limits top-level input to 8,000,000 bytes, 1,024 entries, 24,000,000 expanded bytes, 4,000,000 bytes per entry, 160,000 parsed XML elements and 20,000 merged cells. It rejects external relationships, document type declarations and common macro indicators. Apply worker limits independently of these checks. If parsing fails before scoring, all checks fail. A later unreadable object leaves already recorded observations intact and unobserved checks false.

Excel accepts a small allowlist of direct formula forms and compares live addresses. Equivalent formulas, custom styles and unconventional layouts may be missed. PowerPoint geometry uses top-level content rectangles and one EMU of rounding tolerance. It checks bounds, intersections and headings above the content, and conservatively rejects pictures and groups for that check. It cannot certify contrast, clipping, occlusion by decoration, chart label sizing or aesthetic quality. Font sizes refer to text runs and a limited master fallback. Word checks recognizable styles and explicit header bolding. Its one-page proxy requires one section, four to eight nonempty paragraphs, one table, up to 170 words outside the table and no explicit page break. This does not certify pagination. Recommendations and ownership use lexical cues, so human review remains necessary to assess meaning and design.

## French extension

The three additional prompts in `design-more.json` have their own evaluator, `office_grade_fr.py`. It imports the frozen screening, text and font-size helpers from `office_grade.py` in the same directory. Check both pins and run the complete local controls with the following commands.

```sh
sha256sum -c SHA256SUMS
sha256sum -c SHA256SUMS.fr
python -B -m pytest -q -p no:cacheprovider test_office_grade.py test_office_grade_fr.py
```

For these additional files use `from office_grade_fr import grade`. Supply the same format string and raw bytes as for the English files. The French prompts exercise different operations, so comparing scores between these two sets cannot isolate the effect of language.

| Family | Checks |
|---|---|
| XLSX | One visible worksheet named Trésorerie, ordered numeric month data, cumulative SUM ranges, MIN of the balances, euro sign in number formats, one native line chart at row seven or lower, category and balance references, bold frozen headers |
| PPTX | Two widescreen slides without images, distinct title and subtitle above one another, native 4-by-3 table, exact text in its cells, bold header, separate conclusion below the table naming the bicycle and the absolute gain of eight, minimum text-box font size, geometry of heading and content rectangles |
| DOCX | Ordered native headings, ordered task text, bullet numbering definitions reached from paragraph or style, calendar table and exact dates under its heading, bold table header, running header, automatic footer page field, no explicit page break in a single nonempty section |

Cash flow controls change the origin of a cumulative range, replace MIN by a constant and redirect the chart to cash flows. Mobility controls replace the gain by the final count, shrink the text and move the table over its heading. Word controls replace a bullet by numbering, PAGE by NUMPAGES and add a trailing page break. These checks do not recalculate formulas, certify page count or evaluate the visual design. The French conclusion test recognizes a small set of cues about gains, the bicycle and the number eight and can miss other formulations. Header styling checks use explicit formatting. The same worker isolation requirements and structural limitations apply to both panels.
