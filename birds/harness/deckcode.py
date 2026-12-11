"""make_deck: a new presentation written as NATIVE PowerPoint code by Bird 35B (docs/CANVAS.md § 26).

Why (docs/measures/decks-native-2026-12-11.md): make_slides takes only titles and bullets, the layout is guessed from
the bullets' shape, and every deck came out the same (13.2 / 32 on the rubric). Here the model DESIGNS the deck: it
writes a short Python script against ``birddeck`` (birds/canvas/birddeck.py: one method per intent — cover, big
number, key figures, two columns, comparison table, picture + text, timeline, steps, native chart with its message,
quote, closing — on Bird's design tokens, every text measured), and the harness:

1. checks the script (``check``: officecode.check_code with a narrower allow-list: birddeck, pptx and harmless standard
   modules; no ``open``, no dunder access);
2. puts in the runner's session folder ``birddeck.py``, ``sources.json`` (the pages the turn read, numbered as the
   answer cites them) and ``images.json`` + ``img1.jpg``… (the pictures Bird's own tools brought: attached images,
   free-licence pictures with their credit, the charts of the turn), then runs the script on the Bird Runner — never
   on Bird's machine — with no network;
3. validates the file (officecode.validate), renders it on the runner and checks it (deckrender.py); defects go back
   to the model ONCE (« slide 4 (timeline): … »), then the deck is delivered with what is left said;
4. stores the script and the manifest INSIDE the .pptx (a custom XML part, kept by PowerPoint): the file is its own
   source. A follow-up (« ajoute une diapo », « plus sobre », « mets la 3 en premier ») names the deck (``path``) and
   gives the whole new script or exact replacements of the old one: the harness runs it again and delivers the next
   version (« deck-v2.pptx »), the earlier ones kept.

The chat shows the slides as rendered (deckrender.preview): the true result. Bird S 4B never comes here (make_slides
and the canvas DSL); neither does a turn without a runner.
"""

from __future__ import annotations

import ast
import io
import json
import os
import re
import time
import unicodedata
import zipfile
from pathlib import Path

from birds.canvas import officecode
from birds.harness import guard

LIB = Path(__file__).resolve().parents[1] / "canvas" / "birddeck.py"
ALLOWED = {"birddeck", "pptx", "math", "datetime", "json", "re", "collections", "itertools", "statistics",
           "textwrap", "string", "decimal", "fractions", "__future__", "typing", "dataclasses"}  # fmt: skip
BANNED = {"open", "getattr", "setattr", "delattr", "globals", "locals", "vars", "input", "breakpoint", "help"}
RUN_SECONDS = 60.0
MAX_RUNS = 4  # script runs of make_deck in one turn (each a fix of the one before)
MAX_IMAGES = 6
PART = "/customXml/birdDeck.xml"
# harness code put before the model's script (on the same line, so the script's line numbers hold): birddeck.py,
# put in the session folder, loaded as the module « birddeck » (the runner's sandbox user may not list its folder by
# its full path, so the import path cannot find it there)
HEAD = ("import sys as _s, types as _t; _m = _t.ModuleType('birddeck'); _m.__file__ = 'birddeck.py'; "
        "_s.modules['birddeck'] = _m; exec(compile(open('birddeck.py', encoding='utf-8').read(), 'birddeck.py', "
        "'exec'), _m.__dict__); del _s, _t, _m; ")
NS = "urn:bird:deck:1"
ENV = "BIRD_DECK_NATIVE"  # 0: the tool is not offered (make_slides only)


def offered(cfg) -> bool:
    """make_deck is offered to the agent (Bird 35B) when a Bird Runner is configured and not switched off."""
    from birds.harness import runner

    return runner.configured(cfg) and os.environ.get(ENV, "1") != "0"


# ---------------------------------------------------------------- the tool as the model sees it

GUIDE = """Write a NEW presentation (slides, a deck, a pitch, a training, a talk, results to present) as native \
PowerPoint code, the way Bird makes every new deck: a short Python \
script using Bird's library birddeck, run on Bird's computer. Bird renders the slides, checks them and shows them to \
the person with the .pptx download. First gather the facts with your tools; then design the deck like a \
presentation designer: a story (where we are, what matters, what to do), one idea per slide, each title a short \
sentence that says the point, a layout chosen for the content (a figure → big_number or kpis; figures over time or \
parts → chart; options → compare; dates → timeline; a process → steps; a picture → image_text or the cover) and \
varied (never three of the same in a row; bullets at most a third of the slides), few words (details in notes=), \
every figure of the request on a slide, real facts only: from the request, your tools, or well-established \
knowledge you are sure of (a famous monument's dates and height, a technology's principles); never an invented \
figure about the person's own business, never a placeholder such as « à préciser » or [X]. 7 to 12 slides unless \
the person asks for a number: a full deck, never a sketch. A part the person named without details (« objectifs \
2027 ») gets one slide of the questions to decide, never generic steps, « — » cells or repeated items.
Script (every call is one slide, in order; d.save() last):
from birddeck import Deck
d = Deck(title, subtitle="one sentence: what the deck shows", theme="corporate", lang="fr")  # theme: corporate | \
modern | warm | forest | night; accent="RRGGBB" if the person asks a colour
d.cover(image="img1", kicker="")                       # first slide; image only if images.json lists it
d.section(title, number=1, subtitle="")                # a divider (long decks only)
d.bullets(title, ["≤ 14 words", ("Label", "text")], message="the one sentence to remember")  # 2-5 items
d.big_number("330 m", "de hauteur", context="324 m en 1889", title="why it matters")  # one dominant figure
d.kpis(title, [("2,4 M€", "chiffre d'affaires", "+12 % sur un an"), ("18 %", "marge")], message="")  # 2-4 figures
d.two_columns(title, ("Avant", ["…", "…"]), ("Après", ["…", "…"]), message="")
d.compare(title, ["Solaire", "Éolien"], [("Coût", "…", "…"), ("Emprise", "…", "…")], message="")  # 2-6 rows
d.table(title, ["Col 1", "Col 2", "Col 3"], [["…", "…", "…"]], message="")
d.image_text(title, "img2", text="≤ 70 words", side="left")   # or items=[…]
d.timeline(title, [("1887", "what happened"), ("1889", "…")])   # 2-6 dates
d.steps(title, [("Vérifier", "l'adresse de l'expéditeur"), ("Signaler", "…")])  # 2-5 steps
d.chart(title, "column", ["T1", "T2", "T3"], {"CA (M€)": [2.0, 2.1, 2.4]}, message="+12 % en un an", unit="M€")  \
# kind: column | bar | line | pie | doughnut | stacked; numbers only
d.quote("a real quotation", "Author", role="")
d.closing("Ce qu'il faut retenir", ["…", "…", "…"], call="the next step")  # last slide
d.save()
Every slide method also takes source= (a number of sources.json, e.g. source=1, or a short text such as \
source="Chiffres communiqués") and notes= (what the speaker says; written for you if omitted). sources.json holds \
the pages your tools read in this turn, numbered [1], [2]… as you cite them (d.source(n, title, url) adds one); \
images.json the pictures Bird's tools found (ids img1, img2…; an unknown number or id is refused with the list). \
The sources slide and picture credits are added by Bird. Escape hatch: s = \
d.custom(title) returns a python-pptx slide (draw inside d.area = x, y, w, h in inches, Arial ≥ 14 pt). Only \
birddeck, pptx and plain standard modules; no file, no network. An error comes back with the slide and the fix: \
correct the script and call again. To CHANGE a deck made this way, give its file name in `path` and either the whole \
new `code` or `replace` (exact replacements in its script): the next version of the same file is made."""


def schema() -> dict:
    """make_deck's schema (static: it stays in the prompt's cached prefix)."""
    desc = GUIDE
    return {"type": "function", "function": {"name": "make_deck", "description": desc, "parameters": {
        "type": "object", "additionalProperties": False, "properties": {
            "code": {"type": "string", "minLength": 20, "maxLength": officecode.MAX_CODE,
                     "description": "The whole birddeck script."},
            "path": {"type": "string", "maxLength": 200,
                     "description": "Only to change a deck made earlier with make_deck: its file name."},
            "replace": {"type": "array", "maxItems": 30, "items": {
                "type": "object", "additionalProperties": False, "required": ["old", "new"],
                "properties": {"old": {"type": "string", "minLength": 1, "maxLength": 8000},
                               "new": {"type": "string", "maxLength": 12000}}},
                "description": "With path: exact replacements in that deck's script (each `old` once)."}}}}}  # fmt: skip


# ---------------------------------------------------------------- the script's checks


def check(code: str) -> list[str]:
    """Why this deck script may not run ([] = it may): officecode.check_code, then birddeck's narrower rules."""
    # a web address in a string is only text here (d.source's url: the runner has no network)
    bad = [p for p in officecode.check_code(code) if not p.startswith(("import ", "path or address 'http"))]
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"syntax error line {exc.lineno}: {exc.msg}"]
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
            [node.module or ""] if isinstance(node, ast.ImportFrom) else []  # fmt: skip
        for n in names:
            if n.split(".")[0] not in ALLOWED:
                bad.append(f"import {n} is not allowed (only birddeck, pptx and plain standard modules)")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED:
            bad.append(f"{node.func.id}() is not allowed")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            bad.append(f"attribute {node.attr} is not allowed")
        if isinstance(node, ast.Name) and node.id.startswith("__") and node.id != "__name__":
            bad.append(f"name {node.id} is not allowed")
    if "save(" not in code:
        bad.append("the script never calls d.save()")
    return list(dict.fromkeys(bad))


def error_of(stderr: str) -> str:
    """The lines the model can act on: birddeck's DeckError (one problem a line), else the traceback's end."""
    text = str(stderr or "")
    m = re.search(r"DeckError: (.*)", text, re.S)
    if m:
        return m.group(1).strip()[:2500]
    lines = [x for x in text.strip().splitlines() if x.strip()]
    where = next((x.strip() for x in reversed(lines) if re.match(r'\s*File "<?(?:string|main|deck)', x)), "")
    return ((where + "\n") if where else "") + "\n".join(lines[-3:])[-1200:]


# ---------------------------------------------------------------- what the script may use: sources and pictures


def _sources(ctx) -> list[dict]:
    from birds.harness.tools.files import read_sources

    try:
        return read_sources(ctx)
    except Exception:  # noqa: BLE001 - no source is still a deck
        return []


def _media(ctx) -> list:
    """The pictures this turn holds (tools/files.file_media: attachments, free-licence pictures with credit, charts
    of real figures), at most MAX_IMAGES, cached on the turn."""
    got = getattr(ctx, "_deck_media", None)
    if got is not None:
        return got
    from birds.harness.tools.files import file_media

    topic = " ".join([str(getattr(ctx, "request", "") or "")])
    try:
        got = [m for m in file_media(ctx, topic) if m.data][:MAX_IMAGES]
    except Exception:  # noqa: BLE001 - a picture source that fails is left out
        got = []
    try:
        ctx._deck_media = got
    except AttributeError:
        pass
    return got


def _media_meta(ctx) -> list[dict]:
    out = []
    for i, m in enumerate(_media(ctx), 1):
        alt = m.alt or m.title or m.kind
        out.append({"id": f"img{i}", "file": f"img{i}.{'png' if m.fmt == 'png' else 'jpg'}", "alt": alt[:160],
                    "credit": (m.credit or ("Graphique : " + (m.title or "Bird") if m.kind == "chart" else ""))[:200],
                    "kind": m.kind, "w": m.w, "h": m.h})  # fmt: skip
    return out


# ---------------------------------------------------------------- the script inside the .pptx


def embed(data: bytes, code: str, manifest: dict) -> bytes:
    """The .pptx with its script and manifest as a custom XML part (PowerPoint keeps it; nothing is shown)."""
    from xml.sax.saxutils import escape

    xml = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<deck xmlns="{NS}"><script>'
           f"{escape(code)}</script><manifest>{escape(json.dumps(manifest, ensure_ascii=False))}</manifest></deck>")
    zin = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    rels_name = "ppt/_rels/presentation.xml.rels"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in zin.infolist():
            if item.filename in ("customXml/birdDeck.xml",):
                continue
            body = zin.read(item.filename)
            if item.filename == "[Content_Types].xml" and b"/customXml/birdDeck.xml" not in body:
                body = body.replace(b"</Types>", b'<Override PartName="/customXml/birdDeck.xml" '
                                    b'ContentType="application/xml"/></Types>')  # fmt: skip
            elif item.filename == rels_name and b"birdDeck.xml" not in body:
                body = body.replace(b"</Relationships>", b'<Relationship Id="rIdBirdDeck" Type="http://schemas.'
                                    b'openxmlformats.org/officeDocument/2006/relationships/customXml" '
                                    b'Target="../customXml/birdDeck.xml"/></Relationships>')  # fmt: skip
            z.writestr(item, body)
        z.writestr("customXml/birdDeck.xml", xml.encode("utf-8"))
    return out.getvalue()


def embedded(data: bytes) -> tuple[str, dict] | None:
    """(script, manifest) stored in a deck made by make_deck, else None."""
    from xml.etree import ElementTree as ET

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            raw = z.read("customXml/birdDeck.xml")
        root = ET.fromstring(raw)
        code = root.findtext(f"{{{NS}}}script") or ""
        man = json.loads(root.findtext(f"{{{NS}}}manifest") or "{}")
        return (code, man) if code.strip() else None
    except (KeyError, zipfile.BadZipFile, ET.ParseError, ValueError):
        return None


# ---------------------------------------------------------------- the tool


def _unfence(code: str) -> str:
    """The script without a Markdown fence around it (```python … ```), as models often send it."""
    m = re.fullmatch(r"\s*```[a-zA-Z0-9_-]*\n(.*?)\n?```\s*", code, re.S)
    return m.group(1) if m else code


def _replace(code: str, edits: list[dict]) -> str:
    for i, e in enumerate(edits, 1):
        old, new = str(e.get("old") or ""), str(e.get("new") or "")
        n = code.count(old)
        if n != 1:
            raise guard.ToolError(f"replace {i}: `old` appears {n} times in the deck's script (it must appear "
                                  "exactly once): copy it exactly from the script, or send the whole `code`")
        code = code.replace(old, new)
    return code


def _new_path(ctx, title: str) -> Path:
    from birds.harness.tools.files import OUT_DIR

    slug = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-")[:40] or "presentation"
    out = Path(ctx.workspace).resolve() / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    p, n = out / f"{slug}.pptx", 1
    while p.exists():
        n += 1
        p = out / f"{slug}-{n}.pptx"
    return p


def _next_version(ctx, src: Path, got: dict[int, Path]) -> tuple[Path, int]:
    from birds.harness import officetools
    from birds.harness.tools.files import OUT_DIR

    stem, ext, _ = officetools.family(src.name)
    n = max(got) + 1
    out = Path(ctx.workspace).resolve() / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w.\- ]+", "", stem, flags=re.UNICODE).strip()[:80] or "presentation"
    return out / f"{safe}-v{n}{ext}", n


def _base(ctx, path: str) -> tuple[Path, int, dict, str]:
    """The deck ``path`` names (its newest version), with its script."""
    from birds.harness import officetools

    got = officetools.resolve(ctx.workspace, path)
    if got is None or not str(path).lower().endswith(".pptx"):
        names = [f["latest"] for f in officetools.families(ctx.workspace) if f["latest"].endswith(".pptx")]
        raise guard.ToolError(f"no deck named « {path} » in this conversation"
                              + (f" (decks: {', '.join(names)})" if names else ""))  # fmt: skip
    src, version, fam = got
    found = embedded(src.read_bytes())
    if found is None:
        raise guard.ToolError(f"« {src.name} » was not written by make_deck (no script inside): change it with "
                              "edit_office_file, or make a new deck with make_deck and no path")  # fmt: skip
    return src, version, fam, found[0]


def run(agent, args: dict, run_, ctx) -> str:
    from birds.harness import runner

    if not runner.configured(ctx.config):
        raise guard.ToolError("Bird's computer is not available here: use make_slides")
    runs = int(getattr(ctx, "_deck_runs", 0) or 0)
    if runs >= MAX_RUNS:
        raise guard.ToolError(f"make_deck already ran {MAX_RUNS} times in this turn: deliver with make_slides, or "
                              "tell the person what could not be done")  # fmt: skip
    path = str(args.get("path") or "").strip()
    code = str(args.get("code") or "")
    edits = list(args.get("replace") or [])
    base = None
    if path:
        base = _base(ctx, path)
        if not code:
            if not edits:
                raise guard.ToolError("give the whole new `code`, or `replace` with exact changes of the script")
            code = _replace(base[3], edits)
    elif edits:
        last = getattr(ctx, "_deck_code", "")
        if not last:
            raise guard.ToolError("`replace` needs `path` (the deck to change) or a script sent earlier in this turn")
        code = _replace(last, edits)
    code = _unfence(code)
    if not code.strip():
        raise guard.ToolError("give the deck's script in `code`")
    problems = check(code)
    if problems:
        raise guard.ToolError("the script may not run: " + "; ".join(problems)[:800] + ". Fix it and call again.")
    ctx._deck_runs = runs + 1
    ctx._deck_code = code
    session = runner.session_of(ctx.config, ctx)
    t0 = time.monotonic()
    srcs = _sources(ctx)
    metas = _media_meta(ctx)
    try:
        runner.put_file(ctx.config, session, "birddeck.py", LIB.read_bytes())
        runner.put_file(ctx.config, session, "sources.json", json.dumps(srcs, ensure_ascii=False).encode())
        for meta, m in zip(metas, _media(ctx), strict=False):
            runner.put_file(ctx.config, session, meta["file"], m.data)
        runner.put_file(ctx.config, session, "images.json", json.dumps(metas, ensure_ascii=False).encode())
        runner.execute(ctx.config, "import os\nfor f in ('out.pptx', 'deck.json', 'out.pdf', 'slides.zip'):\n"
                       "    os.path.exists(f) and os.remove(f)\n", timeout=10.0, session=session)  # fmt: skip
        res = runner.execute(ctx.config, HEAD + code, timeout=RUN_SECONDS, session=session)
    except runner.RunnerError as e:
        raise guard.ToolError(f"Bird's computer could not run the deck ({e}): use make_slides") from None
    if res.get("exit_code") != 0 or res.get("timed_out"):
        why = "the script timed out" if res.get("timed_out") else error_of(guard.redact(str(res.get("stderr") or "")))
        raise guard.ToolError("the deck was not made. Fix these and call make_deck again with the corrected "
                              f"script (or `replace`):\n{why}")  # fmt: skip
    try:
        data = runner.get_file(ctx.config, session, "out.pptx")
        manifest = json.loads(runner.get_file(ctx.config, session, "deck.json").decode("utf-8"))
    except (runner.RunnerError, ValueError):
        data, manifest = None, None
    bad = officecode.validate(data, "pptx")
    if bad or not isinstance(manifest, dict):
        raise guard.ToolError("the script ran but no deck came out (" + "; ".join(bad or ["no deck.json"])[:300]
                              + "): end the script with d.save()")  # fmt: skip
    from birds.harness import deckrender

    try:
        jpegs = deckrender.render(ctx.config, session)
    except Exception as e:  # noqa: BLE001 - a render that fails never loses the deck; the other checks still run
        jpegs = []
        ctx._deck_render_error = f"{type(e).__name__}: {str(e)[:160]}"
    try:
        defects = deckrender.check(data, manifest, jpegs, str(getattr(ctx, "request", "") or ""))
        if metas and not manifest.get("images"):
            defects.append("deck: no picture used, while Bird found " + "; ".join(
                f"{m['id']} ({m['alt'][:50]})" for m in metas) + " — use one on the cover or in image_text")
    except Exception:  # noqa: BLE001 - a check that fails never loses the deck
        defects = []
    if defects and not getattr(ctx, "_deck_fixed", False):
        ctx._deck_fixed = True  # one fix round, then the deck is delivered as it is
        raise guard.ToolError("Bird rendered the deck and found these defects (nothing was delivered yet). Fix "
                              "them in the script and call make_deck again now (whole `code`, or `replace` without "
                              "path):\n- " + "\n- ".join(defects[:12]))  # fmt: skip
    return _deliver(ctx, run_, code, data, manifest, jpegs, defects, base, time.monotonic() - t0)


def _deliver(ctx, run_, code, data, manifest, jpegs, defects, base, seconds) -> str:
    from birds.harness import deckrender

    manifest = {**manifest, "defects": defects, "seconds": round(seconds, 1)}
    data = embed(data, guard.redact(code), manifest)
    if base is not None:
        src, version, fam, _old = base
        path, n = _next_version(ctx, src, fam)
    else:
        path, n = _new_path(ctx, str(manifest.get("title") or "presentation")), 1
    path.write_bytes(data)
    rel = path.relative_to(Path(ctx.workspace).resolve()).as_posix()
    ctx.files.append(rel)
    prev = deckrender.preview(manifest, jpegs) if jpegs else None
    info = {"deck": {"file": path.name, "version": n, "layouts": len({s.get("layout") for s in manifest["slides"]}),
                     "slides": len(manifest["slides"]), "defects": len(defects), "rendered": bool(jpegs)}}  # fmt: skip
    if prev:
        info["preview"] = prev
    ctx.step_info = {**(getattr(ctx, "step_info", None) or {}), **info}
    ctx.deck_built = True
    ctx._deck_runs, ctx._deck_fixed = 0, False
    lines = [f"File created and shown to the person with its slides as rendered: {path.name}"
             + (f" (version {n} of the same deck; the earlier versions are kept)" if n > 1 else "")
             + ". Do not write its path.",
             "Slides: " + "; ".join(f"{s['n']}. {s['layout']} « {str(s.get('title') or '')[:60]} »"
                                    for s in manifest["slides"]) + ".",  # fmt: skip
             deckrender.layouts_line(manifest) + "."]
    if manifest.get("sources"):
        lines.append("Sources cited on the slides: " + "; ".join(f"[{k}] {v['title']}" for k, v in
                                                                manifest["sources"].items()) + ".")  # fmt: skip
    if defects:
        lines.append("Still seen by Bird's check (say it plainly): " + "; ".join(defects[:6]) + ".")
    if not jpegs:
        lines.append("The slides could not be rendered for the preview: the .pptx is the result.")
    lines.append("Describe the deck from this list only, in two or three sentences, then offer 2-3 concrete next "
                 "changes (a slide to add, a chart, a style) the person can ask for.")
    return "\n".join(lines)


# ---------------------------------------------------------------- the conversation's decks, for the context note

CONTEXT = {
    "fr": "présentation écrite en code par make_deck : {name} (version {v}). Pour la changer (diapo ajoutée, ordre, "
          "style, texte), appelle make_deck avec path=« {name} » et replace (remplacements exacts dans son script) "
          "ou code (le script entier) : la version suivante du même fichier est faite. Son script :\n```python\n"
          "{code}\n```",
    "en": "deck written in code by make_deck: {name} (version {v}). To change it (a slide added, the order, the style, "
          "a text), call make_deck with path=\"{name}\" and replace (exact replacements in its script) or code (the "
          "whole script): the next version of the same file is made. Its script:\n```python\n{code}\n```",
}
CONTEXT_CODE = 14_000


def context_line(ctx, lang: str) -> str:
    """The newest deck of the conversation made by make_deck, with its script (the model edits it)."""
    from birds.harness import officetools

    try:
        fams = [f for f in officetools.families(ctx.workspace) if f["latest"].lower().endswith(".pptx")]
    except Exception:  # noqa: BLE001
        return ""
    for f in fams[::-1]:
        got = officetools.resolve(ctx.workspace, f["latest"])
        if got is None:
            continue
        try:
            found = embedded(got[0].read_bytes())
        except OSError:
            continue
        if found and len(found[0]) <= CONTEXT_CODE:
            return CONTEXT["en" if lang == "en" else "fr"].format(name=f["name"], v=got[1], code=found[0])
    return ""
