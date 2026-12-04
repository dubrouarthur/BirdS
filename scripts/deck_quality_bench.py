"""Deck and document quality bench (offline): references, repeated facts, key figures, instruction echo, pictures.

    .venv/bin/python scripts/deck_quality_bench.py [--json out.json] [--keep DIR]

Runs the fixed cases of ``evals/decks/quality_cases.json`` through the REAL chat turn (``/api/chat``: research,
plan, gather, write, check, citations, layouts, exports), with the model's outputs scripted in each case (what the
live model wrote: « la Boulogne » is the owner's paste of 04/12/2026), the research tools answered from the fixture
and the picture search answering what the live search returned (credits as seen live). Nothing is judged by hand:
every count below is a rule on the final document and on the exported .pptx / .docx.

Counts (lower is better unless marked ↑):
- ``markers``: citation markers drawn inside a slide's text when the whole slide has one source (one footer says it);
- ``empty_cites``: « [ ] », « [] » or « [^] » left in the text;
- ``raw_urls``: an address printed in the body text (the Sources slide included);
- ``repeated``: a point already said on an earlier slide (folded content words, overlap ≥ 0.7; a recap slide's
  points are its job, not counted);
- ``kpi_no_figure``: a key figure with no number, a bare year or a citation read as the figure;
- ``echo``: a line that repeats the prompt's instructions or a plan intent;
- ``dup_titles``: two slides in a row with the same title;
- ``off_topic``: a picture the fixture marks as off-topic for the case (a namesake, an unrelated cover);
- ``raw_credits``: a picture credit longer than 90 characters or with a file name, « (talk) », « derivative work »;
- ``lost_parts``: a document part (steps, comparison, cards, key figures) missing from the .docx;
- ``cut_credits``: a .pptx credit cut mid-licence (ends with « — » or « … »);
- ``links`` ↑: hyperlinks in the .pptx and the .docx (sources, credits);
- ``footnotes`` ↑: real Word footnotes in the .docx;
- ``made`` ↑: cases that produced their deck or document.

Counts added after the review of 04/12/2026 (independent of the fixes' own rules, so a « 0 » is evidence):
- ``near_repeats``: a point whose 5-letter stems overlap half of an earlier slide's point (paraphrases included:
  a stricter, different rule than the fix's own 0.7 overlap of words; a recap slide is not counted);
- ``one_point``: content slides with a single point and nothing else (thin slides);
- ``lost``: a fact the model wrote that is nowhere in the final document (instruction echoes and figures the
  request does not hold excepted: those are meant to go);
- ``images`` ↑: pictures placed (cover included);
- ``chips`` ↑: citation chips left on slides that mix sources (the multi-source path).

Cases: the five of the audit, a deck that mixes three web sources and ends with an « À retenir » recap
(``distance``), and an English deck (``loire_en``). A deck with more than PER_SLIDE sources is covered by
tests/test_deck_quality.py (the replay cannot make sixteen sources).
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CASES = json.loads((ROOT / "evals" / "decks" / "quality_cases.json").read_text("utf-8"))
DEMO = ROOT / "birds" / "web" / "static" / "demo"
ECHO = re.compile(
    r"\b(?:cite[rz]?\s+(?:la|les|une)\s+sources?|entre\s+crochets|par\s+son\s+num[ée]ro|texte\s+fourni|"
    r"ne\s+mett\w*\s+que|n['’]invente|in\s+brackets|by\s+its\s+number|only\s+facts)\b",
    re.I,
)
_STOP = set("""le la les un une des de du d l et en au aux pour par sur dans avec est sont elle il ils elles qui que
dont the a an of and in on for to is are""".split())


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def words(s: str) -> set[str]:
    s = re.sub(r"\[\^?\d{1,2}\]", " ", str(s or ""))
    return {w for w in re.findall(r"[a-z0-9]{3,}", fold(s)) if w not in _STOP}


def stems(s: str) -> set[str]:
    return {w[:5] for w in words(s) if not w.isdigit()}


def near(a: set[str], b: set[str]) -> bool:
    """A paraphrase of the same point: half the 5-letter stems shared (a looser rule than the fix's own)."""
    return len(a) >= 3 and len(b) >= 3 and len(a & b) >= 0.5 * min(len(a), len(b))


_RECAP = re.compile(r"^\s*(?:conclusion|[àa] retenir|en r[ée]sum[ée]|synth[èe]se|key takeaways?|summary|recap)", re.I)


def same(a: set[str], b: set[str]) -> bool:
    """The same point: most content words shared and the same figures (« 1 895 k€ » is new beside « 412 k€ »)."""
    if {w for w in a if w.isdigit()} != {w for w in b if w.isdigit()}:
        return False
    return len(a & b) >= 0.7 * min(len(a), len(b))


def item_texts(p: dict) -> list[str]:
    t = p.get("t")
    if t == "list":
        return [x for x in p.get("items") or [] if isinstance(x, str)]
    if t in ("steps", "cards"):
        return [f"{x.get('title', '')} {x.get('text', '')}" for x in p.get("items") or []]
    if t == "kpi":
        return [f"{x.get('value', '')} {x.get('label', '')}" for x in p.get("items") or []]
    if t == "timeline":
        return [f"{x.get('when', '')} {x.get('what', '')}" for x in p.get("items") or []]
    if t == "compare":
        return [x for c in p.get("columns") or [] for x in c.get("items") or []]
    if t in ("text", "callout", "quote", "heading"):
        return [p.get("text") or ""]
    if t == "table":
        return [" ".join(r) for r in p.get("rows") or []]
    return []


# ------------------------------------------------------------------ the stubs (model, tools, picture search)


def _install(case_by_id: dict):
    from birds.canvas import images
    from birds.harness import grounding
    from birds.harness import office_media as om
    from birds.harness.llm import FakeClient
    from birds.web import canvas_web

    pages = {p["url"]: p for p in CASES["pages"]}

    def topic(text: str) -> str:
        t = fold(text)
        for cid, c in case_by_id.items():
            if fold(c["ask"])[:60] in t or fold(c["plan"]["title"]) in t:
                return cid
        for cid, c in case_by_id.items():  # the entity looked up by its name alone (« Loire »)
            if c.get("research") and fold(c["research"][0]) == t.strip():
                return cid
        for cid, key in (("boulogne", "boulogne"), ("ventes", "ventes"), ("teletravail", "teletravail"),
                         ("bastille", "bastille"), ("seminaire", "seminaire")):  # fmt: skip
            if key in t:
                return cid
        return ""

    def tool(name, args, ctx=None):
        ctx = ctx or SimpleNamespace(charts=[])
        step = SimpleNamespace(error=None, flags=[], info={}, decision="allow")
        if name == "lookup_entity":
            c = case_by_id.get(topic(str(args.get("name") or "")))
            w = c.get("widget") if c else None
            step.info = {"widget": w} if w else {"found": 0}
            return step, "fiche", ctx
        if name == "web_search":
            q = fold(str(args.get("query") or ""))
            out = []
            for u, p in pages.items():
                if (("dares" in q or "part" in q or "chiffres" in q) and "dares" in u) or (
                        ("juridique" in q or "code" in q or "l1222" in q) and "service-public" in u) or (
                        ("avantages" in q or "risques" in q) and "anact" in u):  # fmt: skip
                    out.append({"url": u, "title": p["title"], "snippet": p["text"][:220]})
            step.info = {"results": out or [{"url": u, "title": p["title"], "snippet": p["text"][:220]}
                                            for u, p in pages.items()]}  # fmt: skip
            return step, "results", ctx
        if name == "read_page":
            p = pages.get(str(args.get("url") or ""))
            if p:
                return step, f"Title: {p['title']}\nURL: {p['url']}\n\n{p['text']}", ctx
        step.error = "blocked"
        return step, "", ctx

    canvas_web.tool_runner = lambda agent, lang, w: tool
    canvas_web._no_research = lambda agent, mode: ""

    def choice(agent, w, lang, mode, left, history=None):
        c = case_by_id.get(topic(w))
        if c and c.get("research"):
            return grounding.Choice(c["research"][0], c["research"][1], "model")
        return grounding.Choice(source="veto:own_material")

    canvas_web._research_choice = choice

    def recorded(q, fetch=None, exclude=None, mid="w1", deadline=None, judge=None, lang="", also=()):
        from PIL import Image

        ql = fold(q)
        for pic in CASES["pictures"]:
            if any(k in ql for k in pic["keys"]) and pic["source"] not in (exclude or ()):
                im = Image.open(DEMO / pic["file"]).convert("RGB")
                data, fmt, w, h = om.encode(im, 200_000, 1280)
                return om.Media(id=mid, kind="web", data=data, fmt=fmt, w=w, h=h, alt=q, title=pic["title"],
                                credit=pic["credit"], licence=pic["licence"], source=pic["source"])  # fmt: skip
        return None

    images.search_web = recorded

    class Scripted(FakeClient):
        def generate(self, prompt, max_tokens, stop, *, on_token=None, think_limit=None, **kw):
            try:
                content = json.loads(prompt)["messages"][-1]["content"]
            except Exception:  # noqa: BLE001
                content = prompt
            out = ""
            if "[Plan]" in content or "[Outline]" in content:
                c = case_by_id.get(topic(content))
                out = json.dumps(c["plan"], ensure_ascii=False) if c else "{}"
            elif "[Canevas]" in content or "[Canvas]" in content:
                m = re.search(r"(?:diapositive|section) \d+ sur \d+ : « (.+?) »|(?:slide|section) \d+ of \d+: \"(.+?)\"",
                              content)  # fmt: skip
                title = (m.group(1) or m.group(2)) if m else ""
                req = re.search(r"Demande de l'utilisateur : « (.+?) »|The user's request: \"(.+?)\"", content, re.S)
                req = SimpleNamespace(group=lambda _k, r=req: (r.group(1) or r.group(2))) if req else None
                c = case_by_id.get(topic(req.group(1) if req else content))
                out = (c or {}).get("writes", {}).get(title, "")
            self.outputs = [out]
            return super().generate(prompt, max_tokens, stop, on_token=on_token, think_limit=think_limit, **kw)

    return Scripted


def run_case(client, case: dict) -> dict:
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": case["ask"]}],
                                       "reflexion": "faucon", "lang": case.get("lang", "fr")})  # fmt: skip
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    final = next((e for e in events if e.get("type") == "canvas" and e.get("phase") == "final"), None)
    media = {}
    for e in events:
        if e.get("type") == "canvas_media":
            for m in e.get("media") or []:
                media[m["id"]] = m
    answer = next((e for e in events if e.get("type") == "answer"), {})
    planned = 0  # how many slides or sections the plan kept (a researched subject caps it)
    for e in events:
        for ln in e.get("lines") or [] if e.get("type") == "canvas_progress" else []:
            m = re.search(r"(\d+) (?:diapositives?|sections?|slides?)", str(ln.get("text") or "")) if \
                ln.get("k") == "plan" else None  # fmt: skip
            if m:
                planned = int(m.group(1))
    return {"doc": final["doc"] if final else None, "media": media, "answer": answer, "planned": planned}


def export(doc: dict, media: dict, fmt: str) -> bytes:
    from birds.canvas import dsl
    from birds.canvas import export as ex

    data = {mid: m.get("data") or m.get("src") or "" for mid, m in media.items()}
    try:
        out, _, _ = ex.export(dsl.validate(doc), fmt, data)
    except Exception as e:  # noqa: BLE001
        print("export failed", fmt, type(e).__name__, e, file=sys.stderr)
        return b""
    return out


def xml_text(blob: bytes, prefix: str) -> str:
    if not blob:
        return ""
    z = zipfile.ZipFile(io.BytesIO(blob))
    return "\n".join(z.read(n).decode("utf-8", "replace") for n in sorted(z.namelist())
                     if n.startswith(prefix) and n.endswith(".xml"))  # fmt: skip


def measure(case: dict, got: dict, keep: Path | None) -> dict:
    doc = got["doc"]
    out = {k: 0 for k in ("markers", "empty_cites", "raw_urls", "repeated", "kpi_no_figure", "echo", "dup_titles",
                          "off_topic", "raw_credits", "lost_parts", "cut_credits", "links", "footnotes",
                          "near_repeats", "one_point", "lost", "images", "chips")}  # fmt: skip
    out["made"] = int(doc is not None)
    if doc is None:
        return out
    intents = {fold(it.get("intent") or "").strip() for it in case["plan"].get("slides") or
               case["plan"].get("sections") or []} - {""}  # fmt: skip
    blocks = doc.get("blocks") or []
    out["slides"] = len(blocks)
    seen: list[set[str]] = []
    seen_stems: list[set[str]] = []
    prev_title = None
    for b in blocks:
        sources_block = b.get("role") == "sources" or (b.get("title") in ("Sources", "Références") and b is blocks[-1])
        title = fold(b.get("title") or "")
        out["dup_titles"] += int(title == prev_title)
        prev_title = title
        texts = [t for p in b.get("parts") or [] for t in item_texts(p)]
        joined = " ".join(texts)
        out["empty_cites"] += len(re.findall(r"\[\s*\^?\s*\]", joined))
        out["raw_urls"] += len(re.findall(r"https?://", joined))
        if sources_block:
            continue
        nums = re.findall(r"\[(\d{1,2})\]", joined)
        if doc.get("kind") == "deck" and nums and len(set(nums)) == 1:
            out["markers"] += len(nums)
        if doc.get("kind") == "deck" and len(set(nums)) >= 2:
            out["chips"] += len(nums)
        body = [p for p in b.get("parts") or [] if not (p.get("t") == "image" and not p.get("media"))]
        if doc.get("kind") == "deck" and len(body) == 1 and len(item_texts(body[0])) == 1 and \
                body[0].get("t") in ("list", "text"):  # fmt: skip
            out["one_point"] += 1
        recap = bool(_RECAP.match(b.get("title") or "")) or b.get("layout") == "closing"
        if doc.get("kind") == "deck" and not recap:
            for p in b.get("parts") or []:
                for t in item_texts(p):
                    st = stems(t)
                    if any(near(st, x) for x in seen_stems):
                        out["near_repeats"] += 1
            seen_stems += [stems(t) for p in b.get("parts") or [] for t in item_texts(p)]
        here: list[set[str]] = []
        for p in b.get("parts") or []:
            if p.get("t") == "kpi":
                for k in p.get("items") or []:
                    v = re.sub(r"\[\^?\d{1,2}\]", "", str(k.get("value") or "")).strip()
                    if not re.search(r"\d", v) or re.fullmatch(r"1[0-9]{3}|20[0-9]{2}", v) or "[ ]" in str(
                            k.get("label")) or re.fullmatch(r"\d", v) and re.search(r"\[\s*\]", str(k.get("label"))):
                        out["kpi_no_figure"] += 1
            for t in item_texts(p):
                if ECHO.search(t) or fold(re.sub(r"\[\^?\d+\]", "", t)).strip(" .") in intents:
                    out["echo"] += 1
                if p.get("t") in ("list", "steps", "cards", "kpi"):
                    w = words(t)
                    if len(w) >= 2 and not recap and any(same(w, s) for s in seen):
                        out["repeated"] += 1
                    here.append(w)
        seen += [w for w in here if len(w) >= 2]
    off = {p["source"] for p in CASES["pictures"] if case["id"] in (p.get("off_topic_for") or [])}
    used = set()
    for b in blocks:
        for p in b.get("parts") or []:
            if p.get("t") == "image" and p.get("media"):
                used.add(p["media"])
    if (doc.get("cover") or {}).get("media"):
        used.add(doc["cover"]["media"])
    out["images"] = len(used)
    # facts the model wrote that are nowhere in the final document (echoes and unsupported figures are meant to go)
    final = [words(t) for b in blocks for p in b.get("parts") or [] for t in item_texts(p)]
    final += [words(x) for b in blocks for p in b.get("parts") or [] for t in item_texts(p)
              for x in re.split(r"(?<=[.!?])\s+", t)]  # fmt: skip
    wrote: list[set[str]] = []
    order = [x.get("title") for x in case["plan"].get("slides") or case["plan"].get("sections") or []]
    kept = order[: got.get("planned") or len(order)]  # the slides the plan kept: a capped plan never asked the rest
    for title, text in (case.get("writes") or {}).items():
        if title not in kept:
            continue
        for ln in text.splitlines():
            ln = re.sub(r"^\s*(?:[-*]|\d+\.)\s+|^#.*$|^:::.*$|^>\s*", "", ln).strip()
            for x in ([ln] if "|" in ln or len(ln) < 200 else re.split(r"(?<=[.!?])\s+", ln)):
                x = x.replace("|", " ")
                if not x.strip() or ECHO.search(x) or fold(re.sub(r"\[\^?\d+\]", "", x)).strip(" .") in intents:
                    continue
                w = words(x)
                if len(w) >= 3 and not any(same(w, y) for y in wrote):
                    wrote.append(w)
    for w in wrote:
        if not any(len(w & f) >= 0.6 * min(len(w), len(f)) for f in final if len(f) >= 2):
            out["lost"] += 1
    for mid in used:
        m = (doc.get("media") or {}).get(mid) or got["media"].get(mid) or {}
        out["off_topic"] += int(m.get("source") in off)
        cr = str(m.get("credit") or "")
        out["raw_credits"] += int(len(cr) > 90 or bool(re.search(r"\.(?:jpe?g|png|tiff?)\s*:|\(talk\)|derivative work",
                                                                 cr, re.I)))  # fmt: skip
    kind = doc.get("kind")
    blob = export(doc, got["media"], "pptx" if kind == "deck" else "docx")
    if keep is not None and blob:
        (keep / f"{case['id']}.{'pptx' if kind == 'deck' else 'docx'}").write_bytes(blob)
    if kind == "deck":
        xml = xml_text(blob, "ppt/slides/")
        out["links"] = xml.count("hlinkClick")
        for t in re.findall(r"<a:t>([^<]*)</a:t>", xml):
            if re.search(r"(?:CC|BY|SA|\d\.0|domain|public|CC0)\s*[—–-]\s*$|—\s*$|[A-Za-z]…$", t) and (
                    "CC" in t or "Wikimedia" in t or "Openverse" in t or "Flickr" in t):  # fmt: skip
                out["cut_credits"] += 1
    else:
        xml = xml_text(blob, "word/")
        out["links"] = xml.count("<w:hyperlink")
        out["footnotes"] = xml.count("<w:footnoteReference")
        flat = fold(" ".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml)))
        flat = re.sub(r"\s+", " ", flat)
        for b in blocks:
            for p in b.get("parts") or []:
                if p.get("t") in ("steps", "compare", "cards", "kpi"):
                    # the longest field of the first item (a step's text, a key figure's label, a column's point)
                    first = (p.get("items") or [None])[0] if p.get("t") != "compare" else next(
                        (c.get("items")[0] for c in p.get("columns") or [] if c.get("items")), None)
                    fields = list(first.values()) if isinstance(first, dict) else [first or ""]
                    best = max((str(v) for v in fields), key=len, default="")
                    probe = re.sub(r"\s+", " ", fold(re.sub(r"\[\^?\d+\]", "", best)).strip()[:20])
                    if probe and probe not in flat:
                        out["lost_parts"] += 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--keep", help="a folder where the final documents and exports are written")
    args = ap.parse_args()
    import os

    os.environ["BIRD_CANVAS_PROGRESSIVE"] = "1"
    from fastapi.testclient import TestClient

    from birds.web.backends import HarnessBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    class Tok:
        def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                                add_generation_prompt=False, **kw):  # fmt: skip
            return json.dumps({"messages": messages}, ensure_ascii=False)

    by_id = {c["id"]: c for c in CASES["cases"]}
    Scripted = _install(by_id)
    keep = Path(args.keep) if args.keep else None
    if keep:
        keep.mkdir(parents=True, exist_ok=True)
    rows = {}
    import tempfile

    tempfile.tempdir = tempfile.mkdtemp(prefix="bird-deckbench-")
    s = Settings(demo_delay=0.0, signing_secret=b"x" * 32, signing="configured", rate_limit=0)
    for c in CASES["cases"]:
        backend = HarnessBackend(Scripted([]), Tok(), kind="completions", model="bird-test")
        with TestClient(create_app(s, server_backend=backend)) as client:
            got = run_case(client, c)
        if keep and got["doc"] is not None:
            (keep / f"{c['id']}.json").write_text(json.dumps(got["doc"], ensure_ascii=False, indent=1), "utf-8")
        rows[c["id"]] = measure(c, got, keep)
    keys = [k for k in next(iter(rows.values())) if k != "slides"]
    total = {k: sum(r.get(k, 0) for r in rows.values()) for k in keys}
    width = max(len(k) for k in rows)
    print(f"{'case':<{width}}  slides " + " ".join(f"{k:>13}" for k in keys))
    for cid, r in rows.items():
        print(f"{cid:<{width}}  {r.get('slides', 0):>6} " + " ".join(f"{r.get(k, 0):>13}" for k in keys))
    print(f"{'TOTAL':<{width}}  {sum(r.get('slides', 0) for r in rows.values()):>6} "
          + " ".join(f"{total[k]:>13}" for k in keys))  # fmt: skip
    if args.json:
        Path(args.json).write_text(json.dumps({"cases": rows, "total": total}, ensure_ascii=False, indent=1), "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
