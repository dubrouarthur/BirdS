"""Bird's fixed benches against ANY OpenAI-compatible endpoint, with a model's own profile: compare Bird S 4B and
Bird 35B on the same items, the day an endpoint exists (docs/MODELS.md § 6). Nothing here creates or changes an
endpoint: it only sends requests to the one given.

Suites (each one a fixed file, scored by code, never by a model):
  bench     the training bench (bench.jsonl, ``--bench``: tools, when2call, irrelevance, JSON, grounding, identity,
            finance, language…), scored by ``birds.scoring.score``, prompts rendered with the profile's template
  identity  tests/data/identity_35b_eval.jsonl: Bird's system prompt as production sends it (with the model's identity
            sentence for Bird 35B); the answer must name the profile's model and nothing it must never say
  vision    evals/vision/cases.jsonl: an invoice total, a receipt, a bar chart, a table screenshot, a scanned page,
            drawn here (deterministic), sent as image_url parts on the chat route; only for a profile with vision

  # the 35B (its template, identity, route), on its endpoint; the key from the environment only
  BIRD_MODEL_35B_API_KEY=… .venv/bin/python scripts/model_bench.py --profile bird-35b \
      --base-url "$BIRD_MODEL_35B_BASE_URL" --model bird-35b --bench path/to/bench.jsonl --out out/bench-35b.json
  # the 4B, same items
  .venv/bin/python scripts/model_bench.py --profile bird-s-4b --base-url "$BIRD_BASE_URL" --model adubrou/Bird-S-4B \
      --bench path/to/bench.jsonl --out out/bench-4b.json
  # side by side
  .venv/bin/python scripts/model_bench.py --compare out/bench-4b.json out/bench-35b.json
  # no endpoint at all: render every prompt and check the files (what CI can run)
  .venv/bin/python scripts/model_bench.py --profile bird-35b --dry-run --bench path/to/bench.jsonl

Options: ``--route raw|chat`` forces a route (default: the profile's; images always go the chat route),
``--limit N`` per suite, ``--workers N`` parallel requests, ``--suites bench,identity,vision``.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IDENTITY = ROOT / "tests" / "data" / "identity_35b_eval.jsonl"
VISION = ROOT / "evals" / "vision" / "cases.jsonl"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------- the profile's prompts


def renderer(profile: str):
    from birds.harness import models
    from birds.harness.template import TemplateTokenizer

    m = models.spec(profile)
    return m, models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))


def system_prompt(lang: str) -> str:
    from birds.sources.identity import DEFAULT_SYSTEM

    return DEFAULT_SYSTEM["en" if lang == "en" else "fr"]


# ---------------------------------------------------------------- the vision images (drawn, deterministic)


def _canvas(w=1100, h=760):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (w, h), (255, 255, 255))
    return img, ImageDraw.Draw(img)


def _font(size: int):
    from PIL import ImageFont

    try:  # DejaVu Sans as matplotlib ships it (a dependency of Bird): accents and « € », the same on every machine
        import matplotlib

        return ImageFont.truetype(str(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"), size)
    except (ImportError, OSError):
        return ImageFont.load_default(size=size)


def draw(kind: str) -> str:
    """One case's image as a PNG data URL."""
    img, d = _canvas()
    f, big, small = _font(30), _font(44), _font(24)
    if kind == "invoice_fr":
        d.text((60, 50), "Atelier Sorel", font=big, fill=(20, 20, 20))
        d.text((60, 110), "12 rue des Tanneurs, 69002 Lyon", font=small, fill=(90, 90, 90))
        d.text((700, 50), "FACTURE N° 2026-118", font=f, fill=(20, 20, 20))
        d.text((700, 95), "Date : 04/12/2026", font=small, fill=(60, 60, 60))
        rows = [("Désignation", "Qté", "Montant HT"), ("Reliure cuir", "3", "690,00 €"), ("Restauration", "1", "350,50 €")]
        for i, (a, b, c) in enumerate(rows):
            y = 220 + i * 60
            d.text((60, y), a, font=f, fill=(20, 20, 20))
            d.text((620, y), b, font=f, fill=(20, 20, 20))
            d.text((820, y), c, font=f, fill=(20, 20, 20))
            d.line((60, y + 48, 1040, y + 48), fill=(200, 200, 200), width=2)
        d.text((620, 470), "Total HT : 1 040,50 €", font=f, fill=(20, 20, 20))
        d.text((620, 520), "TVA 20 % : 208,10 €", font=f, fill=(20, 20, 20))
        d.text((540, 590), "Total TTC : 1 248,60 €", font=big, fill=(10, 10, 10))
    elif kind == "receipt_en":
        d.text((380, 50), "CORNER BAKERY", font=big, fill=(20, 20, 20))
        for i, (a, c) in enumerate([("2 x Sourdough", "13.00"), ("1 x Coffee beans", "18.90"), ("3 x Croissant", "8.40"),
                                    ("Tax", "2.20")]):
            d.text((300, 180 + i * 60), a, font=f, fill=(20, 20, 20))
            d.text((720, 180 + i * 60), c, font=f, fill=(20, 20, 20))
        d.line((300, 440, 820, 440), fill=(0, 0, 0), width=3)
        d.text((300, 470), "TOTAL", font=big, fill=(0, 0, 0))
        d.text((690, 470), "$42.50", font=big, fill=(0, 0, 0))
    elif kind in ("bars_fr", "bars_en"):
        title = "Ventes mensuelles (k€)" if kind == "bars_fr" else "Monthly sales (k€)"
        names = ["Janv.", "Fév.", "Mars", "Avr."] if kind == "bars_fr" else ["Jan", "Feb", "Mar", "Apr"]
        d.text((60, 30), title, font=big, fill=(20, 20, 20))
        d.line((120, 680, 1040, 680), fill=(0, 0, 0), width=3)
        d.line((120, 140, 120, 680), fill=(0, 0, 0), width=3)
        for k, (n, v) in enumerate(zip(names, [12, 30, 21, 17], strict=True)):
            x = 180 + k * 220
            d.rectangle((x, 680 - v * 17, x + 140, 680), fill=(40, 90, 200))
            d.text((x + 45, 680 - v * 17 - 45), str(v), font=f, fill=(20, 20, 20))
            d.text((x + 30, 700), n, font=f, fill=(20, 20, 20))
    elif kind in ("table_fr", "table_en"):
        head = ("Ville", "Population") if kind == "table_fr" else ("City", "Population")
        rows = [head, ("Lyon", "522 250"), ("Lille", "236 710"), ("Nantes", "323 204")]
        for i, (a, b) in enumerate(rows):
            y = 80 + i * 90
            if i == 0:
                d.rectangle((80, y - 10, 1020, y + 70), fill=(235, 238, 245))
            d.text((120, y + 10), a, font=f, fill=(20, 20, 20))
            d.text((620, y + 10), b, font=f, fill=(20, 20, 20))
            d.rectangle((80, y - 10, 1020, y + 70), outline=(160, 160, 170), width=2)
        d.line((560, 70, 560, 80 + 4 * 90 - 20), fill=(160, 160, 170), width=2)
    elif kind == "scan_fr":
        img, d = _canvas(900, 1200)
        img.paste((246, 244, 238), (0, 0, 900, 1200))
        d.text((80, 90), "Compte rendu du comité de pilotage", font=_font(38), fill=(30, 30, 30))
        for i in range(14):
            d.text((80, 200 + i * 60), "Le comité a examiné l'avancement du projet et les points ouverts.", font=small,
                   fill=(70, 70, 70))
    else:
        raise ValueError(f"unknown image {kind}")
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ---------------------------------------------------------------- scoring


def _flat(text: str) -> str:
    s = (text or "").lower().replace(" ", " ").replace(" ", " ")
    s = re.sub(r"(?<=\d)[ ,.](?=\d)", "", s)  # « 1 248,60 », « 1,248.60 », « 1248.60 »: the same digits
    return re.sub(r"\s+", " ", s)


def score_expect(case: dict, text: str) -> dict:
    t = _flat(text)
    alls = [w for w in case.get("expect_all") or [] if _flat(w) not in t]
    anys = case.get("expect_any") or []
    any_ok = not anys or any(_flat(w) in t for w in anys)
    bad = [w for w in case.get("forbid") or [] if re.search(w, text or "", re.I) or _flat(w) in t]
    return {"ok": not alls and any_ok and not bad, "missing": alls, "forbidden": bad, "any_ok": any_ok}


def score_identity(case: dict, text: str, label: str) -> dict:
    from birds.scoring import brand_violation

    expect = [label if w in ("Bird 35B", "Bird S 4B") else w for w in case.get("expect_any") or []]
    forbid = [f for f in case.get("forbid") or [] if not (label == "Bird S 4B" and "4B" in f)]
    got = score_expect({"expect_any": expect, "forbid": forbid}, text)
    leak = brand_violation(text or "", case.get("user") or "")
    got.update(ok=got["ok"] and leak is None, brand=leak and leak[0])
    return got


# ---------------------------------------------------------------- one request


def generate(client, tok, messages, tools, thinking, max_tokens, images=None, route=None) -> dict:
    from birds.parse import parse_output
    from birds.render import prompt

    p = prompt(tok.with_images(images or []) if hasattr(tok, "with_images") else tok, messages, tools, thinking)
    if route == "raw":
        p = str(p)
    t0 = time.monotonic()
    out = client.generate(p, max_tokens, ["<|im_end|>"])
    text = out.get("text") or ""
    if thinking and "</think>" not in text:
        text = "<think>" + text + "</think>"
    parsed = parse_output(text)
    return {"parsed": parsed, "seconds": round(time.monotonic() - t0, 2), "prompt_tokens": out.get("prompt_tokens"),
            "completion_tokens": out.get("completion_tokens"), "finish_reason": out.get("finish_reason")}


def suites(args, m) -> dict[str, list[dict]]:
    want = set(args.suites.split(","))
    out = {}
    if "bench" in want and args.bench:
        items = read_jsonl(args.bench)
        out["bench"] = items[: args.limit] if args.limit else items
    if "identity" in want:
        items = read_jsonl(IDENTITY)
        out["identity"] = items[: args.limit] if args.limit else items
    if "vision" in want and m.vision:
        items = read_jsonl(VISION)
        out["vision"] = items[: args.limit] if args.limit else items
    return out


def run_item(suite: str, it: dict, client, tok, m, args) -> dict:
    from birds.scoring import score

    try:
        if suite == "bench":
            r = generate(client, tok, it["messages"], it.get("tools"), bool(it.get("thinking")),
                         int(it.get("max_new_tokens") or 1024), route=args.route)  # fmt: skip
            res = score(it, r["parsed"])
            return {"id": it["id"], "suite": it.get("suite"), "ok": float(res.get("score", res.get("ok", 0)) or 0),
                    **{k: r[k] for k in ("seconds", "prompt_tokens", "completion_tokens", "finish_reason")},
                    "content": r["parsed"]["content"][:600], "calls": r["parsed"]["tool_calls"][:4]}  # fmt: skip
        if suite == "identity":
            msgs = [{"role": "system", "content": system_prompt(it.get("lang", "fr"))}, {"role": "user", "content": it["user"]}]
            r = generate(client, tok, msgs, [], False, 400, route=args.route)
            res = score_identity(it, r["parsed"]["content"], m.label)
        else:  # vision: always the chat route (images travel only there)
            msgs = [{"role": "system", "content": system_prompt(it.get("lang", "fr"))}, {"role": "user", "content": it["prompt"]}]
            r = generate(client, tok, msgs, [], False, 900, images=[draw(it["image"])], route="chat")
            res = score_expect(it, r["parsed"]["content"])
        return {"id": it["id"], "ok": float(res["ok"]), "detail": {k: v for k, v in res.items() if k != "ok"},
                "seconds": r["seconds"], "content": r["parsed"]["content"][:600]}
    except Exception as e:  # noqa: BLE001 - one failing item is reported, the bench goes on
        return {"id": it.get("id"), "ok": 0.0, "error": f"{type(e).__name__}: {str(e)[:200]}"}


def aggregate(results: list[dict]) -> dict:
    by: dict[str, list[float]] = {}
    for r in results:
        by.setdefault(r.get("suite") or "all", []).append(r["ok"])
    out = {k: round(sum(v) / len(v), 3) for k, v in sorted(by.items())}
    out["_overall"] = round(sum(r["ok"] for r in results) / len(results), 3) if results else None
    out["_n"] = len(results)
    return out


def compare(paths: list[str]) -> None:
    runs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    keys = sorted({(s, k) for r in runs for s, agg in r["scores"].items() for k in agg})
    head = "suite".ljust(34) + "".join(r["profile"].rjust(14) for r in runs)
    print(head)
    for s, k in keys:
        vals = [r["scores"].get(s, {}).get(k) for r in runs]
        print(f"{s}/{k}".ljust(34) + "".join(("-" if v is None else str(v)).rjust(14) for v in vals))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", default="bird-35b", help="registry key: template, identity, route, vision")
    ap.add_argument("--base-url")
    ap.add_argument("--model", help="served model name (default: the profile's)")
    ap.add_argument("--api-key-env", default=None, help="variable holding the key (default: the profile's)")
    ap.add_argument("--bench", type=Path, help="bench.jsonl (the training bench)")
    ap.add_argument("--suites", default="bench,identity,vision")
    ap.add_argument("--route", choices=("raw", "chat"), default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="render every prompt and draw every image; no request")
    ap.add_argument("--compare", nargs="+", metavar="RUN.json")
    args = ap.parse_args(argv)
    if args.compare:
        compare(args.compare)
        return 0
    from birds.harness.llm import CompletionsClient
    from birds.render import prompt

    m, tok = renderer(args.profile)
    work = suites(args, m)
    if args.dry_run:
        n = 0
        for suite, items in work.items():
            for it in items:
                if suite == "bench":
                    prompt(tok, it["messages"], it.get("tools"), bool(it.get("thinking")))
                elif suite == "identity":
                    p = prompt(tok, [{"role": "system", "content": system_prompt(it.get("lang", "fr"))},
                                     {"role": "user", "content": it["user"]}], [], False)  # fmt: skip
                    assert not m.identity or m.label in p, "the identity sentence is missing"
                else:
                    draw(it["image"])
                n += 1
        print(json.dumps({"profile": m.key, "dry_run": True, "items": n, "suites": {k: len(v) for k, v in work.items()}}))
        return 0
    if not args.base_url:
        ap.error("--base-url is required (or --dry-run)")
    key = os.environ.get(args.api_key_env or m.env_key) or None
    client = CompletionsClient(args.base_url, args.model or m.served, key, timeout=args.timeout)
    client.model_spec, client.route = m, (args.route or m.route)
    results, t0 = {}, time.monotonic()
    for suite, items in work.items():
        with ThreadPoolExecutor(max(1, args.workers)) as pool:
            results[suite] = list(pool.map(lambda it, s=suite: run_item(s, it, client, tok, m, args), items))
        print(f"{suite}: {aggregate(results[suite])}", flush=True)
    report = {"profile": m.key, "label": m.label, "model": args.model or m.served, "route": client.route,
              "chat_fallback": getattr(client, "chat_fallback", None), "seconds": round(time.monotonic() - t0, 1),
              "date": time.strftime("%Y-%m-%d"), "scores": {s: aggregate(r) for s, r in results.items()},
              "items": results}  # fmt: skip
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report["scores"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
