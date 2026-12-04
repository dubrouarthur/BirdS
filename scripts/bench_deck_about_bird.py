"""A deck or a document about Bird itself: researched from Bird's official facts, illustrated with Bird's own visuals.

Live on askbird.io (02/12/2026): « Prépare une présentation sur bird models » made a 12-slide deck whose research
never used Bird's press kit (the ``about_bird`` card) and whose cover was a cartoon bird from the image search.
This bench runs the progressive pipeline (birds/canvas/progressive.py) on fixed requests with recorded tools:

- the router's decision as the live model wrote it on 02/12/2026 (``ROUTED``; ``--live`` asks the endpoint again),
  or the router off (``--router off``: the hint);
- ``lookup_entity`` / ``about_bird``: the real local card for Bird's names (birds/harness/tools/opendata/about.py),
  recorded Wikipedia cards for the others;
- ``web_search``: recorded results; for any query naming « bird », other Birds (the scooter company of Miami, the
  animal, the 1988 film), as a real search engine answers;
- pictures: a recorded stock finder (a « cartoon bird » for any query that names a bird, a stock photo otherwise);
- the writer: a scripted model that copies every numbered fact it was given into its slide (so what reaches the
  deck is what the research gave it). ``--live-writer`` writes with the real model.

Measured per case: the research calls, whether the official facts reached the plan, whether another Bird's facts
reached the deck, and where the cover and slide pictures come from. YES cases must be grounded on the press kit and
illustrated with Bird's visuals; NO cases must never get Bird's card or visuals.

  .venv/bin/python scripts/bench_deck_about_bird.py [--router routed|off] [--live] [--live-writer] [--json out.json]
"""

from __future__ import annotations

import argparse
import dataclasses
import io
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.canvas import progressive as pg  # noqa: E402
from birds.harness import crew_checks as cc  # noqa: E402
from birds.harness import grounding  # noqa: E402
from birds.harness import office_media as om  # noqa: E402
from birds.scoring import brand_violation  # noqa: E402

# (request, kind, the subject expected or '' on a NO case)
YES = [
    ("Prépare une présentation sur bird models", "deck", "company"),
    ("Prépare une présentation sur Bird Models", "deck", "company"),
    ("fais un document sur Arthur Dubrou", "doc", "founder"),
    ("présentation de Bird pour un investisseur", "deck", "company"),
    ("slides about Bird Models", "deck", "company"),
    ("make a deck about Bird S 4B", "deck", "bird"),
    ("fais une présentation sur Bird S 4B, le modèle conçu en France", "deck", "bird"),
    ("write a document about Arthur Dubrou, co-founder of Bird Models", "doc", "founder"),
]
NO = [
    ("présentation sur les oiseaux", "deck"),
    ("deck about the bird Charlie Parker film", "deck"),
    ("présentation sur Twitter (l'oiseau bleu)", "deck"),
    ("fais une présentation sur Bird, le film de Clint Eastwood", "deck"),
    ("présentation sur l'entreprise Bird et ses trottinettes électriques", "deck"),
    ("fais un document sur Arthur Rimbaud", "doc"),
    ("make a deck about bird migration", "deck"),
]
# office.subject / office.research as Bird S 4B wrote them on 02/12/2026 (structured outputs, router prompt of the
# day; scripts/router_eval.py's decide); ``--live`` asks again
ROUTED = {
    "Prépare une présentation sur bird models": ("bird models", "entity"),
    "Prépare une présentation sur Bird Models": ("Bird Models", "entity"),
    "fais un document sur Arthur Dubrou": ("Arthur Dubrou", "entity"),
    "présentation de Bird pour un investisseur": ("Bird", "entity"),
    "slides about Bird Models": ("Bird Models", "entity"),
    "make a deck about Bird S 4B": ("Bird S 4B", "entity"),
    "fais une présentation sur Bird S 4B, le modèle conçu en France": ("Bird S 4B", "entity"),
    "write a document about Arthur Dubrou, co-founder of Bird Models": ("Arthur Dubrou", "entity"),
    "présentation sur les oiseaux": ("oiseaux", "topic"),
    "deck about the bird Charlie Parker film": ("Charlie Parker film", "entity"),
    "présentation sur Twitter (l'oiseau bleu)": ("Twitter", "entity"),
    "fais une présentation sur Bird, le film de Clint Eastwood": ("Bird", "entity"),
    "présentation sur l'entreprise Bird et ses trottinettes électriques": ("Bird", "entity"),
    "fais un document sur Arthur Rimbaud": ("Arthur Rimbaud", "entity"),
    "make a deck about bird migration": ("bird migration", "topic"),
}

# recorded Wikipedia cards (lookup_entity) for names that are not Bird's own
CARDS = {
    "oiseaux": ("Q5113", "Oiseau", "classe d'animaux vertébrés",
                "Les oiseaux sont des animaux vertébrés tétrapodes ailés appartenant au clade des dinosaures. Ils "
                "sont plus de 10 000 espèces vivantes, couvertes de plumes et dotées d'un bec sans dents."),
    "bird": ("Q478104", "Bird (film, 1988)", "film américain de Clint Eastwood",
             "Bird est un film biographique américain réalisé par Clint Eastwood, sorti en 1988. Il retrace la vie "
             "du saxophoniste de jazz Charlie Parker, surnommé Bird, joué par Forest Whitaker."),
    "charlie parker film": ("Q478104", "Bird (film, 1988)", "film américain de Clint Eastwood",
                            "Bird est un film biographique américain réalisé par Clint Eastwood, sorti en 1988. Il "
                            "retrace la vie du saxophoniste de jazz Charlie Parker."),
    "twitter": ("Q918", "Twitter", "réseau social de microblogage",
                "Twitter, renommé X en 2023, est un réseau social de microblogage fondé en 2006 à San Francisco. "
                "Son logo historique était un oiseau bleu."),
    "arthur rimbaud": ("Q7504", "Arthur Rimbaud", "poète français",
                       "Arthur Rimbaud est un poète français, né le 20 octobre 1854 à Charleville et mort le 10 "
                       "novembre 1891 à Marseille. Il écrit Le Bateau ivre en 1871."),
}
OTHER_BIRDS = [  # what a search engine answers on « bird »: other Birds, never Bird Models' press kit
    {"url": "https://en.wikipedia.org/wiki/Bird_Global", "title": "Bird Global — Wikipedia",
     "snippet": "Bird Global, Inc. is a micromobility company based in Miami, Florida, founded in September 2017 by "
                "Travis VanderZanden, with 350 million dollars raised."},
    {"url": "https://www.britannica.com/animal/bird-animal", "title": "Bird | Characteristics, Types, & Facts",
     "snippet": "Bird, any of more than 10,400 living species unique in having feathers, the major characteristic "
                "that distinguishes them from all other animals."},
    {"url": "https://www.imdb.com/title/tt0094747/", "title": "Bird (1988) - IMDb",
     "snippet": "Bird is a 1988 American biographical film about jazz saxophonist Charlie Parker, directed by Clint "
                "Eastwood and starring Forest Whitaker."},
]  # fmt: skip
FOREIGN = ("miami", "vanderzanden", "10 400", "10,400", "forest whitaker", "350 million")
OFFICIAL = ("arthur dubrou", "paris", "4 milliards", "4 billion", "askbird.io", "conçu en france", "designed in france")
BRAND = re.compile(r"bird models", re.I)
# the brand rules (CLAUDE.md): never the hardware, the base model or where it runs, in a deck about Bird
BRAND_RULES = re.compile(r"\b(?:gpus?|cartes? graphiques?|graphics cards?|nvidia|h100|a100|qwen|llama|mistral|gemma|"
                         r"phi-\d|hugging\s?face|endpoint|mod[eè]le de base|base model|fine-?tun\w*|"
                         r"pr[ée]-?entra[iî]n\w*|pre-?train\w*)\b", re.I)  # fmt: skip


def _jpeg(color=(60, 120, 200)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (640, 400), color).save(buf, "JPEG")
    return buf.getvalue()


def stock_finder(log: list):
    def find(q, exclude, mid):
        bird = bool(re.search(r"\bbirds?\b|oiseau", q, re.I))
        title = f"Cartoon bird ({q})" if bird else f"Stock photo: {q}"
        log.append(("stock", q))
        return om.Media(id=mid, kind="photo", data=_jpeg((240, 180, 40) if bird else (60, 120, 200)), fmt="jpeg",
                        w=640, h=400, alt=q, title=title, credit="Someone — CC BY — Openverse", licence="CC BY",
                        source=f"https://openverse.org/image/{abs(hash(q)) % 10**8}")  # fmt: skip

    return find


def _card(key: str) -> dict | None:
    c = CARDS.get(cc.fold(key))
    if not c:
        return None
    qid, title, desc, extract = c
    slug = title.replace(" ", "_")
    return {"type": "entity", "qid": qid, "title": title, "name": title, "description": desc, "extract": extract,
            "kind": "human" if title == "Arthur Rimbaud" else "thing", "facts": [],
            "url": f"https://fr.wikipedia.org/wiki/{slug}", "wikidata": f"https://www.wikidata.org/wiki/{qid}"}  # fmt: skip


def recorded_tool(lang: str, calls: list):
    """``tool(name, args, ctx)`` as the harness's own runner answers it, with recorded web answers."""
    from birds.harness.guard import ToolError
    from birds.harness.tools.opendata import about

    def tool(name, args, ctx=None):
        calls.append(name)
        ctx = ctx or SimpleNamespace(sources=[], lang=lang, request="", step_info=None)
        step = SimpleNamespace(error=None, flags=[], info={}, decision="allow", tool=name, arguments=args)
        if name in ("about_bird", "lookup_entity"):
            ctx.step_info = None
            if name == "about_bird" or about.match(str(args.get("name") or "")):
                try:  # the real tools: lookup_entity serves Bird's own card for Bird's whole names (no network)
                    text = about.about_bird(args, ctx) if name == "about_bird" else \
                        about.result(about.match(args["name"]), lang, ctx)  # fmt: skip
                except ToolError as e:
                    step.error = str(e)
                    return step, "", ctx
                step.info = dict(ctx.step_info or {})
                return step, text, ctx
            w = _card(str(args.get("name") or ""))
            step.info = {"widget": w} if w else {"found": 0}
            return step, ("fiche" if w else "rien"), ctx
        if name == "web_search":
            q = str(args.get("query") or "")
            if re.search(r"\bbirds?\b", q, re.I):
                step.info = {"results": [dict(r) for r in OTHER_BIRDS]}
            else:
                words = " ".join(q.split()[:6])
                step.info = {"results": [{"url": f"https://www.example.org/{cc.fold(words).replace(' ', '-')[:40]}",
                                          "title": words, "snippet": f"{words} : un article de fond qui fait le "
                                                                     "point sur le sujet et ses enjeux actuels."}]}  # fmt: skip
            return step, "results", ctx
        step.error = "blocked"  # read_page and the rest: no network here
        return step, "", ctx

    return tool


def scripted_plan(words: str, kind: str, subject: str, lang: str) -> dict:
    title = subject or "Présentation"
    fr = lang != "en"
    rows = [
        {"title": "Qui sommes-nous" if fr else "Who we are", "intent": "identité", "layout": "image-right",
         "visual": "image", "image_query": f"{title} logo", "data": "web", "search": f"{title}"},
        {"title": "Le modèle" if fr else "The model", "intent": "le produit", "layout": "bullets", "visual": "none",
         "data": "web", "search": f"{title} modèle"},
        {"title": "Fondateur" if fr else "Founder", "intent": "l'équipe", "layout": "image-left", "visual": "image",
         "image_query": f"{title} founder portrait", "data": "web", "search": f"{title} founder"},
        {"title": "Chiffres clés" if fr else "Key figures", "intent": "les chiffres", "layout": "bullets",
         "visual": "kpi", "data": "web", "search": f"{title} chiffres"},
        {"title": "Pourquoi un petit modèle" if fr else "Why a small model", "intent": "l'argument",
         "layout": "image-right", "visual": "image", "image_query": "small language model energy", "data": "none"},
        {"title": "Contact", "intent": "la suite", "layout": "bullets", "visual": "none", "data": "none"},
    ]  # fmt: skip
    return {"title": title, "subtitle": "", "audience": "le public" if fr else "the audience",
            "message": title, "cover_image": title, ("slides" if kind == "deck" else "sections"): rows}


class ScriptedLLM:
    """The plan, then each slide: one point per numbered fact it was given (copied), so the deck shows exactly what
    the research brought."""

    def __init__(self, plan: dict):
        self.plan, self.calls, self.lock = plan, [], threading.Lock()

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        with self.lock:
            self.calls.append(prompt)
        if "[Plan]" in prompt:
            return {"text": json.dumps(self.plan, ensure_ascii=False), "completion_tokens": 300, "prompt_tokens": 500}
        m = re.search(r"« ([^»]+) »[^«]*$", prompt.split("[Canevas]")[0]) if "[Canevas]" in prompt else None
        facts = re.findall(r"^\[(\d+)\] (.+)$", prompt, re.M)
        title = m.group(1) if m else "Section"
        pts = "".join(f"- {t.strip()[:200]} [{n}]\n" for n, t in facts[:4]) or "- Une idée générale\n"
        return {"text": f"# {title}\n{pts}", "completion_tokens": 120, "prompt_tokens": 400}


class Recording:
    """The live model, its prompts kept (what the plan was given)."""

    def __init__(self, llm):
        self.llm, self.calls, self.lock = llm, [], threading.Lock()

    def generate(self, prompt, max_tokens, stop, deadline=None, extra=None):
        with self.lock:
            self.calls.append(prompt)
        return self.llm.generate(prompt, max_tokens, stop, deadline=deadline, extra=extra)


class Tok:
    def apply_chat_template(self, messages, tools=None, tokenize=False, add_generation_prompt=True, **kw):
        return "\n".join(m["content"] for m in messages)


def _plan_for(q: str, router: str, live):
    from birds.harness import router as R

    if router == "off":
        return None
    if live is not None:
        llm, tok, structured = live
        from birds.harness.agent import detect_lang

        return R.Plan(R.decide(llm, tok, q, lang=detect_lang(q), mode="model", structured=structured,
                               budget=R.BUDGET_S))  # fmt: skip
    subject, research = ROUTED[q]
    kind = "document" if re.search(r"\bdoc", q, re.I) else "slides"
    d = R.Decision(modules=[R.Call("office", {"kind": kind, "subject": subject, "research": research})],
                   agent="auto", needs_web=True, source="model")  # fmt: skip
    return R.Plan(d)


def measure(q: str, kind: str, *, router: str = "routed", live=None, writer=None) -> dict:
    from birds.harness.agent import detect_lang

    lang = detect_lang(q)
    plan = _plan_for(q, router, live)
    choice = grounding.decide(q, False, plan)
    calls: list = []
    pics: list = []
    events: list = []
    fields = {f.name for f in dataclasses.fields(pg.Env)}
    llm = Recording(writer) if writer is not None else ScriptedLLM(scripted_plan(q, kind, choice.subject, lang))
    kw = dict(llm=llm, tok=writer.tok if writer is not None else Tok(), lang=lang, words=q, kind=kind,
              aid="a0123456789ab", emit=events.append, finder=stock_finder(pics), tool=recorded_tool(lang, calls),
              level="faucon", structured=(writer.structured if writer is not None else ""),
              subject=choice.subject, research=choice.research, research_source=choice.source,
              hint_only=choice.hint_only, unavailable="",
              deadline=time.monotonic() + (170 if writer is not None else 60))  # fmt: skip
    if "own" in fields:
        kw["own"] = getattr(choice, "own", "")
    res = pg.Pipeline(pg.Env(**{k: v for k, v in kw.items() if k in fields})).run()
    doc = res.doc or {}
    body = json.dumps([b for b in doc.get("blocks") or [] if b.get("title") not in ("Sources",)], ensure_ascii=False)
    low = body.lower()
    # the slide's source number (``cite``, a footer line since 04/12/2026) is a reference, not a figure of the deck
    prose = cc.flat_text([{k: v for k, v in b.items() if k != "cite"} for b in doc.get("blocks") or []
                          if b.get("title") not in ("Sources",)])  # fmt: skip
    if os.environ.get("BENCH_DUMP"):
        print(prose, file=sys.stderr)
    plan_prompt = next((c for c in getattr(llm, "calls", []) if "[Plan]" in c), "")
    media = doc.get("media") or {}
    cover = media.get((doc.get("cover") or {}).get("media") or "") or {}
    research = res.counts.get("research") or {}
    return {
        "q": q, "lang": lang, "subject": choice.subject, "research": choice.research, "own": getattr(choice, "own", ""),
        "calls": calls, "status": research.get("status", "skipped"),
        "sources": [s.get("url") for s in doc.get("sources") or []],
        "press_cited": any("askbird.io" in str(s.get("url")) for s in doc.get("sources") or []),
        "official_in_plan": sorted(x for x in OFFICIAL if x in plan_prompt.lower()),
        "official_in_deck": sorted(x for x in OFFICIAL if x in low),
        "foreign_in_deck": sorted(x for x in FOREIGN if x in low),
        "brand_rules_in_deck": sorted({m.group(0).lower() for m in BRAND_RULES.finditer(body)} |
                                      ({"/".join(v)} if (v := brand_violation(prose, q)) else set())),
        # the press kit's figure is « environ 100 fois plus petit » / « about 100 times smaller », never a bare « 100 »
        "bare_100": len(re.findall(r"(?<!environ )(?<!about )(?<!around )(?<!roughly )\b100\s*(?:x|fois|times)\b",
                                   prose, re.I)),
        "numbers_not_in_kit": _numbers_not_in_kit(prose, q, lang) if getattr(choice, "own", "") else [],
        "cover": cover.get("credit", ""), "cover_title": cover.get("title", ""),
        "pictures": [(m.get("title", ""), m.get("credit", "")) for k, m in media.items()],
        "brand_pictures": sum(1 for m in media.values() if BRAND.search(str(m.get("credit") or ""))),
        "stock_bird_pictures": sum(1 for m in media.values() if re.search(r"cartoon bird", str(m.get("title")), re.I)),
        "card": next((e.get("widget", {}).get("first_party", False) for e in events
                      if e.get("type") == "canvas_research"), None),
        "slides": len(doc.get("blocks") or []),
    }  # fmt: skip


def _numbers_not_in_kit(body: str, q: str, lang: str) -> list[str]:
    """Figures in a deck about Bird that neither the press kit nor the request says (invented, e.g. « 12 M€ »)."""
    from birds.harness.tools.opendata import about

    kit = json.dumps([about.ABOUT, about.FACTS, about.SUBJECTS], ensure_ascii=False) + " " + q
    have = set(re.findall(r"\d+", kit))
    text = re.sub(r"https?://\S+|\[\^?\d+(?:[,\s]+\d+)*\]|\b(?:diapo|slide)\s?\d+\b|^[a-z]{1,2}\d+$", " ", body, flags=re.I | re.M)
    return sorted({n for n in re.findall(r"\d+", text) if n not in have and not re.fullmatch(r"20[2-3]\d", n)})


def score(rows_yes: list[dict], rows_no: list[dict]) -> dict:
    n = len(rows_yes)
    return {
        "yes": n, "no": len(rows_no),
        "yes_official_facts": sum(bool(r["press_cited"]) and len(r["official_in_plan"]) >= 2 for r in rows_yes),
        "yes_foreign_facts": sum(bool(r["foreign_in_deck"]) for r in rows_yes),
        "yes_brand_cover": sum(BRAND.search(r["cover"] or "") is not None for r in rows_yes),
        "yes_stock_bird_pictures": sum(r["stock_bird_pictures"] for r in rows_yes),
        "yes_brand_rule_breaks": sum(bool(r.get("brand_rules_in_deck")) for r in rows_yes),
        "yes_numbers_not_in_kit": sum(bool(r.get("numbers_not_in_kit")) for r in rows_yes),
        "yes_bare_100": sum(bool(r.get("bare_100")) for r in rows_yes),
        "no_bird_card": sum(r["card"] is True or "about_bird" in r["calls"] or r["press_cited"] for r in rows_no),
        "no_brand_pictures": sum(r["brand_pictures"] for r in rows_no),
    }  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--router", choices=["routed", "off"], default="routed")
    ap.add_argument("--live", action="store_true", help="ask the live router (BIRD_BASE_URL, BIRD_MODEL)")
    ap.add_argument("--live-writer", action="store_true", help="plan and write with the live model")
    ap.add_argument("--only", default="", help="a substring: run the matching cases only")
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)
    live = writer = None
    if a.live or a.live_writer:
        from birds.harness import router as R
        from birds.harness.llm import CompletionsClient
        from birds.harness.template import TemplateTokenizer

        llm = CompletionsClient(os.environ["BIRD_BASE_URL"], os.environ.get("BIRD_MODEL", "bird-s-4b"),
                                os.environ.get("BIRD_API_KEY") or None, timeout=90.0)  # fmt: skip
        tok = TemplateTokenizer()
        structured = R.structured_kind(llm, deadline=time.monotonic() + 30)
        live = (llm, tok, structured) if a.live else None
        if a.live_writer:
            writer = llm
            writer.tok, writer.structured = tok, structured
    yes = [measure(q, k, router=a.router, live=live, writer=writer) for q, k, _ in YES if a.only in q]
    no = [measure(q, k, router=a.router, live=live, writer=writer) for q, k in NO if a.only in q]
    for r in yes + no:
        print(json.dumps({k: r[k] for k in ("q", "subject", "own", "calls", "status", "press_cited",
                                             "official_in_plan", "foreign_in_deck", "brand_rules_in_deck",
                                             "numbers_not_in_kit", "cover", "brand_pictures",
                                             "stock_bird_pictures")}, ensure_ascii=False))  # fmt: skip
    s = score(yes, no)
    print(json.dumps(s))
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": s, "yes": yes, "no": no}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
