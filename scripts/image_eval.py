"""Free-licence picture search, measured on a FIXED set of queries (docs/CANVAS.md § 12).

The same path as production: ``birds.canvas.images.search_web`` here (``--local``), or the production endpoint
``POST /api/canvas/image`` (``--url https://www.askbird.io``, one query every ``--pause`` seconds: never a
burst). For each query: found or not, licence checked as free, relevant (a word of the subject in the title),
source, latency, and — locally, or when the endpoint returns it — what each source answered (``429``, ``none``
with the reasons results were refused, ``timeout``…).

    .venv/bin/python scripts/image_eval.py --local --out docs/measures/image-eval-<date>-local.json
    .venv/bin/python scripts/image_eval.py --url https://www.askbird.io --pause 4 --out docs/measures/...json
    .venv/bin/python scripts/image_eval.py --local --refuse-host staticflickr.com   # as the hosting provider sees it

Behind an HTTPS proxy (a sandbox), ``--local`` connects through it (no DNS pinning); the egress guard still checks
every URL.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# query, lang, words of the subject (any of them in the title / tags = relevant), kind; « photo: False » = a query
# no photograph answers (a statistic): the right outcome is no picture
CASES: list[dict] = [
    {"q": "albatros", "lang": "fr", "subject": ["albatros", "albatross", "diomedea", "thalassarche"], "kind": "animal"},
    {
        "q": "Albatros en vol sur l'océan",
        "lang": "fr",
        "subject": ["albatros", "albatross", "diomedea", "thalassarche"],
        "kind": "animal",
    },
    {"q": "chaton heureux", "lang": "fr", "subject": ["chaton", "kitten", "cat", "chat", "kitty"], "kind": "animal"},
    {"q": "renard roux", "lang": "fr", "subject": ["renard", "fox", "vulpes"], "kind": "animal"},
    {"q": "red fox in snow", "lang": "en", "subject": ["fox", "vulpes", "renard"], "kind": "animal"},
    {"q": "honey bee on flower", "lang": "en", "subject": ["bee", "apis", "abeille"], "kind": "animal"},
    {"q": "dauphin", "lang": "fr", "subject": ["dauphin", "dolphin", "delphin", "tursiops"], "kind": "animal"},
    {"q": "Paris skyline", "lang": "en", "subject": ["paris"], "kind": "place"},
    {"q": "Mont-Saint-Michel", "lang": "fr", "subject": ["michel"], "kind": "place"},
    {"q": "Tour Eiffel", "lang": "fr", "subject": ["eiffel"], "kind": "place"},
    {"q": "port de Marseille", "lang": "fr", "subject": ["marseille"], "kind": "place"},
    {"q": "Lyon vieille ville", "lang": "fr", "subject": ["lyon"], "kind": "place"},
    {
        "q": "vignoble en Bourgogne",
        "lang": "fr",
        "subject": ["vigne", "vignoble", "vineyard", "bourgogne", "burgundy", "vine", "wine"],
        "kind": "place",
    },
    {
        "q": "forêt de pins des Landes",
        "lang": "fr",
        "subject": ["landes", "pin", "pine", "foret", "forest"],
        "kind": "place",
    },
    {
        "q": "mountain lake in the Alps",
        "lang": "en",
        "subject": ["lake", "lac", "alps", "alpes", "mountain"],
        "kind": "place",
    },
    {"q": "tramway à Bordeaux", "lang": "fr", "subject": ["tram", "tramway", "bordeaux"], "kind": "place"},
    {
        "q": "cyclist delivering food to office",
        "lang": "en",
        "subject": ["cyclist", "bike", "bicycle", "courier", "delivery", "velo"],
        "kind": "job",
    },
    {
        "q": "infirmière à l'hôpital",
        "lang": "fr",
        "subject": ["infirmiere", "nurse", "hopital", "hospital"],
        "kind": "job",
    },
    {
        "q": "électricien au travail",
        "lang": "fr",
        "subject": ["electricien", "electrician", "electrical"],
        "kind": "job",
    },
    {
        "q": "chef cuisinier en cuisine",
        "lang": "fr",
        "subject": ["chef", "cuisinier", "cook", "kitchen", "cuisine"],
        "kind": "job",
    },
    {
        "q": "farmer with tractor in a field",
        "lang": "en",
        "subject": ["farmer", "tractor", "field", "tracteur"],
        "kind": "job",
    },
    {
        "q": "boulangerie artisanale",
        "lang": "fr",
        "subject": ["boulangerie", "bakery", "boulanger", "baker", "pain", "bread"],
        "kind": "job",
    },
    {"q": "équipe en réunion", "lang": "fr", "subject": ["reunion", "meeting", "equipe", "team"], "kind": "abstract"},
    {"q": "teamwork meeting", "lang": "en", "subject": ["meeting", "team", "teamwork"], "kind": "abstract"},
    {
        "q": "cybersécurité",
        "lang": "fr",
        "subject": ["cyber", "security", "securite", "hacker", "padlock"],
        "kind": "abstract",
    },
    {"q": "innovation", "lang": "en", "subject": ["innovation"], "kind": "abstract"},
    {
        "q": "classroom with students",
        "lang": "en",
        "subject": ["classroom", "students", "class", "school"],
        "kind": "abstract",
    },
    {
        "q": "data center servers",
        "lang": "en",
        "subject": ["data", "server", "servers", "datacenter"],
        "kind": "object",
    },
    {
        "q": "offshore wind turbines",
        "lang": "en",
        "subject": ["wind", "turbine", "turbines", "eolien", "eolienne"],
        "kind": "object",
    },
    {
        "q": "panneaux solaires sur un toit",
        "lang": "fr",
        "subject": ["solaire", "solar", "panneau", "panel", "photovoltaique"],
        "kind": "object",
    },
    {
        "q": "ordinateur portable sur un bureau",
        "lang": "fr",
        "subject": ["ordinateur", "laptop", "computer", "portable"],
        "kind": "object",
    },
    {"q": "smartphone in hand", "lang": "en", "subject": ["smartphone", "phone", "mobile"], "kind": "object"},
    {"q": "vélo cargo", "lang": "fr", "subject": ["cargo", "velo", "bike", "bicycle"], "kind": "object"},
    {"q": "train à grande vitesse", "lang": "fr", "subject": ["train", "tgv"], "kind": "object"},
    {"q": "croissant", "lang": "fr", "subject": ["croissant"], "kind": "object"},
    {"q": "cup of coffee", "lang": "en", "subject": ["coffee", "cafe", "cup", "espresso"], "kind": "object"},
    {"q": "hydrogen fuel cell bus", "lang": "en", "subject": ["hydrogen", "bus", "hydrogene"], "kind": "object"},
    {"q": "Paris bike cargo statistics", "lang": "en", "subject": [], "kind": "statistic", "photo": False},
]

FREE = re.compile(r"^(?:CC0|CC BY(?:-SA)?(?: \d(?:\.\d)?)?|Domaine public|Public domain|Licence Pexels|"
                  r"Licence Unsplash|PDM)", re.I)  # fmt: skip


# Documents as the trained tool writes them (make_document: a title, sections of text), FR and EN. « subject »: a
# word of it in a picture's title = on the subject; « photo: False »: a working document, the right outcome is no
# picture at all. Measured by --docs: pictures per document, before (as adopted until 30/11: never illustrated) and
# after (birds.canvas.pictures: header + figures, here planned from the titles — no model in this measure).
DOCS: list[dict] = [
    {"lang": "fr", "words": "fais un document sur les vélos cargo à Paris", "title": "Les vélos cargo à Paris",
     "sections": ["Introduction", "Les pistes cyclables", "Les chiffres clés", "La livraison du dernier kilomètre",
                  "Conclusion"],
     "subject": ["velo", "bike", "bicycle", "cargo", "cycl", "piste", "paris", "livraison", "delivery", "bakfiets"]},
    {"lang": "fr", "words": "rédige un document sur le Mont-Saint-Michel", "title": "Le Mont-Saint-Michel",
     "sections": ["Histoire de l'abbaye", "La baie et les marées", "Visiter le village", "Informations pratiques"],
     "subject": ["michel", "abbaye", "abbey", "baie", "bay", "maree", "tide", "village"]},
    {"lang": "fr", "words": "écris un rapport sur les abeilles et la pollinisation",
     "title": "Les abeilles et la pollinisation",
     "sections": ["Résumé", "La ruche", "Les fleurs mellifères", "Les menaces", "Recommandations"],
     "subject": ["abeille", "bee", "apis", "ruche", "hive", "fleur", "flower", "pollin"]},
    {"lang": "fr", "words": "fais un document sur l'énergie solaire en France", "title": "L'énergie solaire en France",
     "sections": ["Contexte", "Les panneaux photovoltaïques", "Les centrales solaires", "Budget", "Perspectives"],
     "subject": ["solaire", "solar", "photovolta", "panneau", "panel", "centrale"]},
    {"lang": "fr", "words": "rédige un dossier sur le vignoble de Bourgogne", "title": "Le vignoble de Bourgogne",
     "sections": ["Les climats", "Les vendanges", "Les caves", "Chiffres clés"],
     "subject": ["bourgogne", "burgundy", "vigne", "vignoble", "vineyard", "vendange", "harvest", "cave", "cellar",
                 "wine", "vin"]},
    {"lang": "fr", "words": "document sur le loup en France", "title": "Le loup en France",
     "sections": ["Introduction", "Le retour du loup", "Les troupeaux et les bergers", "Le plan national", "Sources"],
     "subject": ["loup", "wolf", "canis", "lupus", "troupeau", "berger", "shepherd", "sheep", "mouton"]},
    {"lang": "en", "words": "write a document about the Roman Colosseum", "title": "The Roman Colosseum",
     "sections": ["Overview", "The arena", "The gladiators", "Restoration works", "Summary"],
     "subject": ["colosseum", "colosseo", "coliseum", "arena", "gladiator", "rome", "roman"]},
    {"lang": "en", "words": "write a report on coral reefs", "title": "Coral reefs",
     "sections": ["Background", "Reef fish", "Coral bleaching", "Recommendations"],
     "subject": ["coral", "reef", "fish", "bleach"]},
    {"lang": "en", "words": "make a document about electric trains in Europe", "title": "Electric trains in Europe",
     "sections": ["Overview", "High-speed lines", "Night trains", "Timeline", "Next steps"],
     "subject": ["train", "rail", "tgv", "ice", "locomotive", "station", "night", "speed"]},
    {"lang": "en", "words": "write a document about lighthouses of Brittany", "title": "Lighthouses of Brittany",
     "sections": ["Introduction", "The Ar-Men lighthouse", "Keepers and their work", "Visiting"],
     "subject": ["lighthouse", "phare", "brittany", "bretagne", "men", "keeper"]},
    # working documents: no photograph expected
    {"lang": "fr", "words": "rédige une note de cadrage pour un projet de CRM", "title": "Note de cadrage CRM",
     "sections": ["Objectifs", "Périmètre", "Planning", "Risques"], "subject": [], "photo": False},
    {"lang": "fr", "words": "rédige le compte rendu de la réunion budget", "title": "Compte rendu : réunion budget",
     "sections": ["Participants", "Décisions", "Actions"], "subject": [], "photo": False},
    {"lang": "fr", "words": "écris une lettre de résiliation d'abonnement", "title": "Résiliation de l'abonnement",
     "sections": ["Objet", "Demande"], "subject": [], "photo": False},
    {"lang": "en", "words": "write a business proposal for a website redesign", "title": "Website redesign proposal",
     "sections": ["Goals", "Scope", "Budget", "Timeline"], "subject": [], "photo": False},
]


def run_docs(docs: list[dict], plan: bool) -> list[dict]:
    """Each document as production adopts it (convert.from_tool, finish_doc, then — with ``plan`` — the picture
    plan and the real search, ``images.finder`` as the chat builds it); ``plan`` False is the path before."""
    import httpx

    from birds.canvas import convert, images, pictures, turn
    from birds.harness import Config
    from birds.harness import office_media as om

    proxied = bool(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"))
    cfg = Config(workspace=Path("."), audit_file=None, pin_dns=not proxied,
                 search_contact=os.environ.get("BIRD_CONTACT") or "https://www.askbird.io")  # fmt: skip
    rows = []
    for c in docs:
        args = {"title": c["title"], "sections": [{"heading": h, "content": "Texte de la section."}
                                                  for h in c["sections"]]}  # fmt: skip
        doc = convert.from_tool("make_document", args, c["lang"])
        turn.finish_doc(doc, "doc", c["words"], c["lang"], [])
        client = (
            httpx.Client(follow_redirects=False) if proxied else httpx.Client(trust_env=False, follow_redirects=False)
        )
        t0 = time.monotonic()
        planned = pictures.plan(doc, c["lang"]) if plan else 0
        until = time.monotonic() + 20.0  # turn.IMAGE_SECONDS
        found = images.resolve(doc, images.finder("server", fetch=om.Fetcher(client, cfg), deadline=until,
                                                  lang=c["lang"]), limit=turn.IMAGE_LIMIT, deadline=until)  # fmt: skip
        if plan:
            pictures.prune(doc)
            found = [e for e in found if e["id"] in (doc.get("media") or {})]
        client.close()
        pics = []
        for e in found:
            j = judge_row({"subject": c["subject"]}, e)
            pics.append({"query": e.get("query"), "header": (doc.get("cover") or {}).get("media") == e["id"],
                         **{k: j.get(k) for k in ("free", "relevant", "title", "licence", "credit", "bank")},
                         "source": bool(str(e.get("source") or "").startswith("https://"))})  # fmt: skip
        rows.append({"title": c["title"], "lang": c["lang"], "photo": c.get("photo", True),
                     "template": doc.get("template"), "planned": planned, "pictures": len(pics),
                     "header": any(p["header"] for p in pics), "seconds": round(time.monotonic() - t0, 1),
                     "pics": pics})  # fmt: skip
        r = rows[-1]
        print(f"{r['pictures']}/{planned} pictures{' +header' if r['header'] else ''} {r['seconds']:5.1f}s "
              f"{c['title'][:40]:40} " + " | ".join(("ok:" if p["relevant"] and p["free"] else "BAD:") +
                                                    str(p["title"])[:28] for p in pics), flush=True)  # fmt: skip
    return rows


def summary_docs(rows: list[dict]) -> dict:
    photo = [r for r in rows if r["photo"]]
    pics = [p for r in photo for p in r["pics"]]
    secs = sorted(r["seconds"] for r in photo)
    return {"documents": len(rows), "photo_documents": len(photo),
            "with_a_picture": sum(1 for r in photo if r["pictures"]),
            "with_a_header": sum(1 for r in photo if r["header"]),
            "pictures": len(pics), "pictures_per_document": round(len(pics) / max(1, len(photo)), 2),
            "planned": sum(r["planned"] for r in photo),
            "free": sum(1 for p in pics if p["free"]), "on_subject": sum(1 for p in pics if p["relevant"]),
            "credited_with_source": sum(1 for p in pics if p["credit"] and p["licence"] and p["source"]),
            "working_documents_left_alone": f"{sum(1 for r in rows if not r['photo'] and not r['pictures'])}/"
                                            f"{sum(1 for r in rows if not r['photo'])}",
            "median_s": secs[len(secs) // 2] if secs else None, "max_s": secs[-1] if secs else None}  # fmt: skip


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", " ", text)


def judge_row(case: dict, media: dict | None) -> dict:
    """What the measure keeps of one answer."""
    if not media:
        return {"found": False}
    title = fold(media.get("title", ""))  # never the alt text: it is the query itself
    words = set(title.split())
    subject = [fold(w).strip() for w in case.get("subject") or []]
    # after the subject's word: a plural, or a whole word (« cyber » + « securite »), never one or two letters that
    # make another word: « Renault Dauphine » is no « dauphin » (counted relevant before 29/11)
    relevant = any(w in words or any(x.startswith(w) and (x[len(w):] in ("s", "x", "es") or len(x) - len(w) > 2)
                                     for x in words) for w in subject if w)  # fmt: skip
    source = str(media.get("source") or "")
    host = re.sub(r"^https?://([^/]+).*$", r"\1", source)
    return {"found": True, "free": bool(FREE.match(str(media.get("licence") or ""))), "relevant": relevant,
            "title": str(media.get("title") or "")[:120], "licence": media.get("licence"),
            "credit": str(media.get("credit") or "")[:160], "host": host,
            "bank": "Openverse" if "Openverse" in str(media.get("credit")) else
            "Commons" if "Wikimedia Commons" in str(media.get("credit")) else
            "Pexels" if "Pexels" in str(media.get("credit")) else str(media.get("credit") or "").split(" — ")[-1][:40],
            "w": media.get("w"), "h": media.get("h")}  # fmt: skip


NO_LANG = False


def run_local(cases: list[dict]) -> list[dict]:
    import httpx

    from birds.canvas import images
    from birds.harness import Config
    from birds.harness import office_media as om

    proxied = bool(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"))
    cfg = Config(workspace=Path("."), audit_file=None, pin_dns=not proxied,
                 search_contact=os.environ.get("BIRD_CONTACT") or "https://www.askbird.io")  # fmt: skip
    rows = []
    for c in cases:
        client = (
            httpx.Client(follow_redirects=False) if proxied else httpx.Client(trust_env=False, follow_redirects=False)
        )
        t0 = time.monotonic()
        with images.tracing() as log:
            try:
                # NO_LANG: the chat's finder until 30/11 never passed the language on (no head-noun fallback)
                m = images.search_web(c["q"], om.Fetcher(client, cfg), [], "w1", deadline=time.monotonic() + 12,
                                      lang="" if NO_LANG else c["lang"])  # fmt: skip
            except TypeError:  # the measure « before »: search_web had no lang
                m = images.search_web(c["q"], om.Fetcher(client, cfg), [], "w1", deadline=time.monotonic() + 12)
        client.close()
        entry = images.to_entry(m, c["q"]) if m else None
        rows.append({"q": c["q"], "lang": c["lang"], "kind": c["kind"], "photo": c.get("photo", True),
                     "seconds": round(time.monotonic() - t0, 2), **judge_row(c, entry), "trace": log})  # fmt: skip
        print(_line(rows[-1]), flush=True)
    return rows


def run_remote(cases: list[dict], url: str, pause: float, burst: int = 1) -> list[dict]:
    """One query every ``pause`` seconds; with ``burst`` > 1, groups of that many at once (a deck asks its 6 to 8
    pictures together), then a pause."""
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    with httpx.Client(timeout=40.0) as client:
        if burst <= 1:
            rows = []
            for i, c in enumerate(cases):
                if i:
                    time.sleep(pause)
                rows.append(_ask(client, url, c))
            return rows
        rows = []
        with ThreadPoolExecutor(max_workers=burst) as pool:
            for i in range(0, len(cases), burst):
                if i:
                    time.sleep(pause)
                rows += list(pool.map(lambda c: _ask(client, url, c), cases[i:i + burst]))
        return rows


def _ask(client, url: str, c: dict) -> dict:
    t0 = time.monotonic()
    status, data = 0, {}
    try:
        r = client.post(url.rstrip("/") + "/api/canvas/image", json={"query": c["q"], "lang": c["lang"]},
                        headers={"Origin": url.rstrip("/")})  # fmt: skip
        status = r.status_code
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    except Exception as e:  # noqa: BLE001 - the measure records it
        data = {"error": type(e).__name__}
    media = data.get("media") if data.get("ok") else None
    row = {"q": c["q"], "lang": c["lang"], "kind": c["kind"], "photo": c.get("photo", True),
           "seconds": round(time.monotonic() - t0, 2), "http": status,
           **({"reason": data.get("reason") or data.get("error")} if not data.get("ok") else {}),
           **judge_row(c, media), **({"trace": data["trace"]} if data.get("trace") else {})}  # fmt: skip
    print(_line(row), flush=True)
    return row


def _line(r: dict) -> str:
    if r.get("found"):
        return (f"{'ok ' if r['relevant'] and r['free'] else 'BAD'} {r['seconds']:5.1f}s {r['q'][:38]:38} "
                f"{r['bank']:10} {r['title'][:50]}")  # fmt: skip
    why = " | ".join(f"{t['source']}:{t['status']}" + (f"({t.get('results')})" if "results" in t else "")
                     for t in r.get("trace") or [])  # fmt: skip
    return f"--- {r['seconds']:5.1f}s {r['q'][:38]:38} {r.get('reason', '')} {why[:120]}"


def summary(rows: list[dict]) -> dict:
    photo = [r for r in rows if r["photo"]]
    found = [r for r in photo if r.get("found")]
    good = [r for r in found if r.get("relevant") and r.get("free")]
    statuses: dict[str, int] = {}
    for r in rows:
        for t in r.get("trace") or []:
            k = f"{t['source']}:{t['status']}"
            statuses[k] = statuses.get(k, 0) + 1
    banks: dict[str, int] = {}
    for r in found:
        banks[r["bank"]] = banks.get(r["bank"], 0) + 1
    secs = sorted(r["seconds"] for r in photo)
    return {"queries": len(rows), "photo_queries": len(photo), "found": len(found), "found_rate": round(
            len(found) / max(1, len(photo)), 3), "free": sum(1 for r in found if r.get("free")),
            "relevant": sum(1 for r in found if r.get("relevant")), "good": len(good),
            "no_photo_respected": sum(1 for r in rows if not r["photo"] and not r.get("found")),
            "median_s": secs[len(secs) // 2] if secs else None, "p90_s": secs[int(len(secs) * 0.9)] if secs else None,
            "banks": banks, "source_status": statuses,
            "by_kind": {k: f"{sum(1 for r in found if r['kind'] == k)}/{sum(1 for r in photo if r['kind'] == k)}"
                        for k in sorted({r["kind"] for r in photo})}}  # fmt: skip


def refuse_hosts(hosts: list[str]) -> None:
    """Production's conditions here: the original hosts of Flickr refuse the hosting provider's addresses
    (``ConnectError@live.staticflickr.com``, docs/CANVAS.md § 12): their pictures fail as they do there."""
    from urllib.parse import urlsplit

    from birds.harness import guard

    real = guard.fetch_image

    def fetch_image(http, cfg, url, *a, **k):
        host = urlsplit(url).hostname or ""
        if any(host == h or host.endswith("." + h) for h in hosts):
            raise guard.FetchError("upstream", "ConnectError")
        return real(http, cfg, url, *a, **k)

    guard.fetch_image = fetch_image


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--local", action="store_true", help="search_web in this process (the production code path)")
    ap.add_argument("--url", help="the deployment to measure, e.g. https://www.askbird.io")
    ap.add_argument("--pause", type=float, default=4.0, help="seconds between two calls to the endpoint")
    ap.add_argument("--burst", type=int, default=1, help="queries sent together (a deck's pictures), endpoint only")
    ap.add_argument("--only", help="a regex: run the matching queries only")
    ap.add_argument("--refuse-host", action="append", default=[],
                    help="--local: picture hosts refused as the hosting provider sees them (e.g. staticflickr.com)")
    ap.add_argument("--out", help="write the JSON measure here")
    ap.add_argument("--no-lang", action="store_true",
                    help="--local: as the chat searched until 30/11/2026 (the language was not passed to the search)")
    ap.add_argument("--docs", choices=["before", "after"],
                    help="the fixed documents (make_document): pictures per document, before / after the picture plan")
    a = ap.parse_args()
    if a.docs:
        rows = run_docs(DOCS, a.docs == "after")
        out = {"date": time.strftime("%Y-%m-%d %H:%M"), "where": "local", "docs": a.docs,
               "summary": summary_docs(rows), "rows": rows}  # fmt: skip
        print(json.dumps(out["summary"], ensure_ascii=False, indent=1))
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    global NO_LANG
    NO_LANG = a.no_lang
    cases = [c for c in CASES if not a.only or re.search(a.only, c["q"], re.I)]
    if not a.local and not a.url:
        ap.error("--local or --url")
    if a.refuse_host:
        refuse_hosts(a.refuse_host)
    rows = run_local(cases) if a.local else run_remote(cases, a.url, a.pause, a.burst)
    out = {"date": time.strftime("%Y-%m-%d %H:%M"), "where": "local" if a.local else a.url,
           "burst": a.burst,
           "summary": summary(rows), "rows": rows}  # fmt: skip
    print(json.dumps(out["summary"], ensure_ascii=False, indent=1))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
