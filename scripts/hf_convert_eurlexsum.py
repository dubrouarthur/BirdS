"""EUR-Lex-Sum (dennlinger/eur-lex-sum, CC BY 4.0) -> long-document summaries for the SFT mix.

The human-written summaries of EU legal acts (« Synthèses de la législation de l'UE », Publications Office), each
paired with the act it summarises, in French first (English with ``--lang en``). One record = the act pasted by the
user with a request for a structured summary, and the official summary rewritten in Bird's Markdown (headings,
lists) as the answer. Plain chat: no tool (the product would read an attached file first; the reading is not what
is learned here).

Only the ``train`` split is converted: ``validation`` and ``test`` stay evaluation material (never pass them).

What is kept (docs/data/candidates-2026-12-10.md, « EUR-Lex-Sum »):

- one act, one summary (« SYNTHÈSE DU DOCUMENT » / « SUMMARY OF »): a summary of several acts describes texts the
  user did not give;
- the act fits the context (``--max-ref-chars``, 24 000 by default: about 7 000 tokens);
- faithfulness: every act number (« 2019/1010 ») and every year the summary writes must appear in the act; a
  sentence that cites an amendment or a date the act does not carry is removed (the summaries are updated after
  the act), the record is dropped when less than 60 % of the summary is left;
- the reference lists at the end (« DOCUMENT PRINCIPAL », « DOCUMENTS LIÉS », « RÉFÉRENCES », « dernière
  modification ») are cut: they name texts that were not given;
- extraction artefacts repaired (list items glued together: « principalement:la création », « biotopes.Mesures »),
  glossary asterisks removed, upper-case headings turned into « ## Heading ».

    .venv/bin/python scripts/hf_convert_eurlexsum.py --input <dl>/train.json --lang fr --out <dir> \
        --bench-stats bench_stats.json --bench bench.jsonl --against <prod train.jsonl> --tokenizer tokenizer.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hf_convert_common as C  # noqa: E402

PROV = C.Provenance(
    source="eurlexsum",
    repo="dennlinger/eur-lex-sum",
    revision="data/<lang>/train.json (main)",
    license="cc-by-4.0",
    generator="human (EUR-Lex summaries written by the Publications Office of the EU); no model",
    attribution="Aumiller, Chouhan, Gertz (2022), EUR-Lex-Sum (CC BY 4.0); source texts © European Union, "
    "EUR-Lex, reuse authorised (Commission Decision 2011/833/EU).",
    notes="train split only; validation/test kept for evaluation",
)

MARKERS = {
    "fr": ("SYNTHÈSE DU DOCUMENT",),
    "en": ("SUMMARY OF:", "SUMMARY OF THE DOCUMENT", "SUMMARY OF THE DOCUMENT:"),
}
MULTI = {"fr": ("SYNTHÈSE DES DOCUMENTS",), "en": ("SUMMARY OF THE DOCUMENTS", "SUMMARY OF DOCUMENTS")}
TAIL = {
    "fr": r"(?:DOCUMENTS? PRINCIPA(?:L|UX)|DOCUMENTS? LIÉS?|ACTES? LIÉS?|RÉFÉRENCES?|dernière modification)",
    "en": r"(?:MAIN DOCUMENTS?|RELATED DOCUMENTS?|RELATED ACTS?|REFERENCES?|last update)",
}
ASK = {
    "fr": (
        "Fais une synthèse structurée de ce texte : son objet, les points clés, la date d'application et le contexte.",
        "Résume ce texte juridique pour un public non spécialiste, avec des intertitres : de quoi s'agit-il, que "
        "prévoit-il, depuis quand s'applique-t-il ?",
        "J'ai besoin d'une note de synthèse sur ce document (objet, points clés, entrée en vigueur). Reste fidèle au "
        "texte.",
        "Peux-tu me faire un résumé clair et organisé de ce texte ? Objet, principales mesures, application.",
    ),
    "en": (
        "Write a structured summary of this text: its purpose, key points, when it applies and the background.",
        "Summarise this legal text for a non-specialist, with headings: what is it about, what does it provide, "
        "since when does it apply?",
        "I need a briefing note on this document (purpose, key points, entry into force). Stay faithful to the text.",
    ),
}
ACRONYMS = {
    "fr": ("ue", "eee", "tfue", "tue", "pme", "zps", "bce", "onu", "ocde"),
    "en": ("eu", "eea", "tfeu", "teu", "sme", "smes", "ecb", "un", "oecd"),
}
ACT = re.compile(r"\b\d{2,4}/\d{1,4}(?:/[A-Z]{2,5})?\b")
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_LOW, _UP = "a-zàâäçéèêëîïôöûùüœ", "A-ZÀÂÄÇÉÈÊËÎÏÔÖÛÙÜŒ"
GLUED_SENT = re.compile(rf"(?<=[{_LOW}\d)»])([.;])(?=[{_UP}])")
GLUED_HEAD = re.compile(rf"(?<=[{_LOW})])(?=[{_UP}](?:[{_LOW}]{{2,}}|[’'][{_LOW}]|[{_LOW}]\s))")
COLON = re.compile(rf"(?<=[{_LOW}{_UP}\d)»])\s*:(?=[{_LOW}{_UP}«(])")
INLINE_ITEM = re.compile(r";\s{2,}")


def _h(*parts: object) -> int:
    return int(hashlib.sha1("\x1f".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def _is_heading(line: str) -> bool:
    t = line.strip().lstrip("*").strip()
    return len(t) > 3 and t == t.upper() and bool(re.search(f"[{_UP}]{{3}}", t))


def _heading(line: str, lang: str) -> str:
    t = line.strip().lstrip("*").strip().rstrip(":").strip()
    t = t[:1] + t[1:].lower()
    for w in ACRONYMS[lang]:
        t = re.sub(rf"\b{w}\b", w.upper(), t)
    if lang == "fr":
        t = re.sub(r"\s*\?$", " ?", t)
    return "## " + t


def repair(text: str, lang: str) -> str:
    """Extraction artefacts of the summaries: glued list items and sub-headings, colons, asterisks."""
    text = text.replace(" ", " ").replace("*", "")
    text = GLUED_SENT.sub(r"\1\n", text)
    text = re.sub(rf"(?<=° C)\.(?=[{_UP}])", ".\n", text)
    text = re.sub(r":\s*(\d)\.\s*(?=\S)", r":\n\1. ", text)  # « deux groupes:1.Les entreprises »
    text = re.sub(r"(?<=[.;])\s+(\d)\.\n(?=\S)", r"\n\1. ", text)
    text = GLUED_HEAD.sub("\n", text)
    text = COLON.sub(" : " if lang == "fr" else ": ", text)
    text = re.sub(r";(?=\S)", "; ", text)
    text = re.sub(rf",(?=[{_LOW}{_UP}])", ", ", text)
    text = re.sub(r"(?m)^\s*[—–-]+\s*$", "", text)  # the official page's lone dashes before list items
    return re.sub(r"[ \t]{2,}", " ", text)


def flattened_table(text: str) -> bool:
    """A table of the official page read cell by cell: four short lines in a row without punctuation."""
    run = 0
    for line in text.split("\n"):
        t = line.strip()
        run = run + 1 if t and len(t) < 30 and not re.search(r"[.;:!?]$", t) else 0
        if run >= 4:
            return True
    return False


def _sentences(par: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[" + _UP + r"«(])", par) if s.strip()]


def faithful(par: str, ref: str) -> bool:
    return all(a in ref for a in ACT.findall(par)) and all(y in ref for y in YEAR.findall(par))


def summary_markdown(summary: str, ref: str, lang: str) -> tuple[str, float] | str:
    """(the answer in Markdown, share of the summary kept) or a rejection reason."""
    s = summary.replace("\r", "")
    if any(m in s for m in MULTI[lang]):
        return "several_acts"
    if not any(m in s for m in MARKERS[lang]):
        return "no_single_act_marker"
    s = re.split(rf"\n\s*\*?\s*{TAIL[lang]}\b", s)[0]
    lines = [x.strip() for x in s.split("\n")]
    # the title lines before the marker are kept as the document title; the marker line and the act's name go
    start = next(i for i, x in enumerate(lines) if any(x.startswith(m) for m in MARKERS[lang]))
    title = next((x for x in lines[:start] if x), "")
    body = lines[start + 1 :]
    while body and not _is_heading(body[0]):
        body = body[1:]  # the act's full name: the user gave the act
    out, total, kept = [f"# {title}"] if title else [], 0, 0
    fixed = repair("\n".join(body), lang)
    if flattened_table(fixed):
        return "flattened_table"
    for line in fixed.split("\n"):
        line = line.strip()
        if not line:
            continue
        if _is_heading(line):
            out.append("")
            out.append(_heading(line, lang))
            continue
        good = []
        for sent in _sentences(line):
            total += len(sent)
            if faithful(sent, ref):
                good.append(sent)
                kept += len(sent)
        if good:
            out.append(" ".join(good))
    # drop headings left without text
    md, i = [], 0
    while i < len(out):
        if out[i].startswith("## ") and (i + 1 >= len(out) or out[i + 1].startswith("## ") or not out[i + 1]
                                         and (i + 2 >= len(out) or out[i + 2].startswith("## "))):  # fmt: skip
            i += 1
            continue
        md.append(out[i])
        i += 1
    shaped = shape(md, lang)
    shaped = [
        x
        for i, x in enumerate(shaped)  # sub-headings left without text
        if not (x.startswith("### ") and (i + 1 >= len(shaped) or shaped[i + 1].startswith("#")))
    ]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(shaped)).strip()
    share = kept / total if total else 0.0
    if share < 0.6:
        return "unfaithful_dates_or_acts"
    if len(text) < 600:
        return "summary_too_short"
    return text, share


def shape(lines: list[str], lang: str) -> list[str]:
    """Lists and sub-headings of the official layout, lost by the extraction: the lines after one that ends with
    a colon are list items until one ends with a full stop; a short line without final punctuation followed by
    text is a sub-heading."""
    out, in_list = [], False
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if not line or line.startswith("#"):
            in_list = False
            out.append(line)
            continue
        if lang == "fr":
            line = re.sub(r"(?<=\w)\s*:$", " :", line)
        if in_list:
            out.append(line if re.match(r"\d+\. ", line) else "- " + line)
            in_list = not line.endswith((".", "!", "?"))
            continue
        if line.endswith(":"):
            out.append(line)
            in_list = bool(nxt) and not nxt.startswith("#")
            continue
        if len(line) < 100 and not re.search(r"[.;:!?,)»]$", line) and nxt and not nxt.startswith("#"):
            if not re.search(r"\b(?:no|n°|nº)$", line):  # a sentence cut before its act number is not a heading
                out.append("### " + line)
            continue
        out.append(line)
    return out


def clean_reference(ref: str) -> str:
    ref = ref.replace("\r", "").replace(" ", " ")
    return re.sub(r"\n{3,}", "\n\n", ref).strip()


def convert(row: dict, lang: str, max_ref_chars: int) -> dict | str:
    celex, ref, summary = str(row.get("celex_id") or ""), str(row.get("reference") or ""), str(row.get("summary") or "")
    if not (celex and ref and summary):
        return "empty"
    ref = clean_reference(ref)
    if len(ref) > max_ref_chars:
        return "act_too_long"
    got = summary_markdown(summary, ref, lang)
    if isinstance(got, str):
        return got
    answer, _share = got
    ask = ASK[lang][_h(celex, "ask") % len(ASK[lang])]
    head = "Voici le texte :" if lang == "fr" else "Here is the text:"
    user = f"{ask}\n\n{head}\n\n{ref}"
    return {"id": f"eurlexsum-{lang}-{celex}", "lang": lang, "task": "doc_summary_long", "thinking": False,
            "messages": [{"role": "user", "content": user}, {"role": "assistant", "content": answer}],
            "template": "eurlexsum_ask" + str(_h(celex, "ask") % len(ASK[lang]))}  # fmt: skip


def rows(path: str):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, help="data/<lang>/train.json of dennlinger/eur-lex-sum")
    ap.add_argument("--lang", choices=("fr", "en"), default="fr")
    ap.add_argument("--max-ref-chars", type=int, default=24000)
    C.add_cli(ap)
    a = ap.parse_args(argv)
    if not Path(a.input).name.startswith("train"):
        raise SystemExit("only the train split is converted (validation and test are evaluation material)")
    cands = (convert(r, a.lang, a.max_ref_chars) for r in rows(a.input))
    man = C.run(a, f"eurlexsum_{a.lang}", PROV, cands, extra={"max_ref_chars": a.max_ref_chars})
    print(json.dumps({k: man[k] for k in ("kept", "rejected", "audit", "tokens")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
