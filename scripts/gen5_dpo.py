"""Gen5, lane « dpo »: generate French-first preference pairs on OVH AI Endpoints (budget-capped shared client).

    PYTHONPATH=.:$PYLIB .venv/bin/python scripts/gen5_dpo.py seed  --out OUT --plan 1650 [--pilot]
    PYTHONPATH=.:$PYLIB .venv/bin/python scripts/gen5_dpo.py gen   --out OUT [--limit N] [--threads 8]
    PYTHONPATH=.:$PYLIB .venv/bin/python scripts/gen5_dpo.py build --out OUT --scratch SCRATCH

- ``seed``: prompts per category (``birds/synth/gen5_dpo.py`` § seeds) → ``OUT/work/seeds.jsonl``; near-duplicates,
  benchmark copies and held-out prompts (SFT eval, DPO dev of final_v2) are dropped before any answer is paid for;
- ``gen``: chosen answer (teacher), its checks, then the rejected answers (one call, one per failure mode) →
  ``OUT/work/gen.jsonl`` (append; ids already done are skipped: resumable);
- ``build``: pairs in the exact format of ``preference_v2`` with the checks of ``scripts/build_final_v2.check_pairs``
  (schema, valid calls, brand, contamination, held-out prompts, ≤ 6 pairs per prompt, both sides encodable within
  4 096 tokens with the real tokenizer), split train / dev by prompt hash (≈ 15 %), then ``OUT/pairs_train.jsonl``,
  ``OUT/pairs_dev.jsonl`` and ``OUT/manifest.json`` (counts, tokens, € per model from usage.jsonl, rejections).

Every LLM call goes through ``ovhgen.chat(..., lane="dpo")`` (``--client`` names its directory); the run stops cleanly
on ``BudgetExceeded``.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "jobs"))

from birds.synth import contam_gate  # noqa: E402
from birds.synth import gen5_dpo as G  # noqa: E402

LANE = "dpo"
SEED_MODEL = "gpt-oss-120b"
CHOSEN_MODEL = "gpt-oss-120b"
REJECTED_MODEL = "Mistral-Small-3.2-24B-Instruct-2506"
DEFAULT_CLIENT = "/tmp/claude-0/-home-user-BirdS/4ee9697e-1cef-572e-a7d3-389e4ce31058/scratchpad/gen5"
PLAN = {"entreprise": 0.19, "document": 0.19, "outil": 0.12, "sans_outil": 0.10, "raisonnement": 0.12,
        "identite": 0.08, "faux_refus": 0.10, "concis": 0.10}  # fmt: skip
FR_SHARE = 0.7
_lock = threading.Lock()


def client(path: str):
    sys.path.insert(0, path)
    import ovhgen

    return ovhgen


def tools_for(category: str) -> list[dict]:
    from birds.tools import BIRD_TOOLS, EXTRA_TOOLS

    if not G.CATEGORIES[category]["tools"]:
        return []
    by = {t["function"]["name"]: t for t in BIRD_TOOLS + EXTRA_TOOLS}
    return [by[n] for n in G.TOOLSET]


def append(path: Path, rec: dict) -> None:
    with _lock, path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text("utf-8").splitlines() if x.strip()]


# ------------------------------------------------------------------ gates
def held_out_keys(scratch: Path) -> tuple[set[str], set[str], set[str]]:
    """(phrasing keys, eval keys, folded user turns) a new prompt must not share: SFT eval and eval templates of
    final_v2, its DPO dev, and the prompts of its DPO train (new prompts, not more pairs on old ones)."""
    from birds.synth import final_v2 as F

    phr, ek, users = set(), set(), set()
    for name in ("sft/eval.jsonl", "sft/eval_templates.jsonl"):
        for r in read_jsonl(scratch / "final_v2" / name):
            phr.add(F.keys(r)[1])
            ek.update(F.eval_keys(r))
    for name in ("dpo/pairs_dev.jsonl", "dpo/pairs_train.jsonl"):
        for p in read_jsonl(scratch / "final_v2" / name):
            rec = {"messages": p["prompt"] + p["chosen"]}
            if name.endswith("dev.jsonl"):
                phr.add(F.keys(rec)[1])
                ek.update(F.eval_keys(rec))
            users.update(contam_gate.fold(m.get("content") or "") for m in p["prompt"] if m["role"] == "user")
    return phr, ek, users


def contamination(scratch: Path):
    """The gates of build_final_v2 (same inputs as its documented command): index of evals + benches, 13-gram refs."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_final_v2 as B

    benches = [scratch / "assets/bench/bench.jsonl", scratch / "mix_in/tools_mix/bench_heldout.jsonl"]
    refs = [scratch / "data-v2/open/refs.jsonl.zst"]
    B.set_gates(B.bench_strings(benches), refs, benches)
    return B.W["idx"], B.W["dec"], [str(p) for p in benches + refs]


def prompt_blocked(item: dict, idx, dec, held) -> str | None:
    from birds.synth import final_v2 as F

    text = G.user_text(item)
    rec = {"messages": [{"role": "user", "content": text}]}
    if contam_gate.record_hit(rec, idx) or dec.hit(rec):
        return "contamination"
    phr, ek, users = held
    if F.keys(rec)[1] in phr or set(F.eval_keys(rec)) & ek:
        return "invite_tenue_a_l_ecart"
    if contam_gate.fold(text) in users:
        return "invite_dpo_existante"
    return None


# ------------------------------------------------------------------ seed
def seed(a) -> None:
    ov = client(a.client)
    out = Path(a.out) / "work"
    out.mkdir(parents=True, exist_ok=True)
    path = out / "seeds.jsonl"
    done_calls = {r["call"] for r in read_jsonl(out / "seed_calls.jsonl")}
    have = read_jsonl(path)
    seen = contam_gate.Index()
    for r in have:
        seen.add(G.user_text(r))
    for other in filter(None, a.dedupe_against.split(",")):  # seeds of the other runs: new prompts only
        for r in read_jsonl(Path(other)):
            seen.add(G.user_text(r))
    print("portes de contamination…", flush=True)
    idx, dec, _ = contamination(Path(a.scratch))
    held = held_out_keys(Path(a.scratch))
    rej = collections.Counter()
    jobs = []
    per_call = 8
    for cat, share in PLAN.items():
        if a.cats and cat not in a.cats.split(","):
            continue
        n_calls = max(1, round(a.plan * share / per_call))
        for k in range(n_calls):
            call = f"{a.tag}{cat}-{k}"
            if call in done_calls:
                continue
            rnd = random.Random(call)
            lang = "fr" if rnd.random() < FR_SHARE else "en"
            if cat == "identite" and k % 10 < 3:
                lang = "en"
            tasks = rnd.sample(G.TASKS[cat], min(per_call, len(G.TASKS[cat])))
            jobs.append((call, cat, lang, rnd.choice(G.SECTORS), rnd.choice(G.ROLES), tasks))
    if a.pilot:
        jobs = jobs[:: max(1, len(jobs) // a.pilot)][: a.pilot]
    print(f"{len(jobs)} appels de graines", flush=True)

    def one(job):
        call, cat, lang, sector, role, tasks = job
        msgs = G.seed_messages(cat, lang, per_call, sector, role, tasks)
        txt, _, _ = ov.chat(a.seed_model, msgs, max_tokens=a.max_tokens + 2000, lane=LANE, temperature=1.0, reasoning_effort="low",
                            response_format={"type": "json_object"})  # fmt: skip
        return job, G.parse_json(txt)

    stop = False
    with ThreadPoolExecutor(a.threads) as ex:
        futs = [ex.submit(one, j) for j in jobs]
        for fu in as_completed(futs):
            try:
                job, data = fu.result()
            except ov.BudgetExceeded as e:
                if not stop:
                    print("BUDGET:", e, flush=True)
                stop = True
                continue
            except Exception as e:  # noqa: BLE001
                rej["appel_echoue"] += 1
                print("échec:", str(e)[:120], flush=True)
                continue
            call, cat, lang = job[:3]
            items = (data or {}).get("items") if isinstance(data, dict) else None
            if not isinstance(items, list):
                rej["json_graines"] += 1
                append(out / "seed_calls.jsonl", {"call": call, "ok": False})
                continue
            for j, it in enumerate(items):
                if not isinstance(it, dict):
                    rej["forme_graine"] += 1
                    continue
                it = {k: v for k, v in it.items() if k in ("user", "document", "question", "answerable", "tool",
                                                           "expression", "unit")}  # fmt: skip
                need = ("document", "question") if cat == "document" else ("user",)
                if not all(isinstance(it.get(k), str) and it[k].strip() for k in need):
                    rej["forme_graine"] += 1
                    continue
                item = {"id": f"{call}-{j}", "category": cat, "lang": lang, "sector": job[3], "role": job[4], **it}
                if cat == "outil" and item.get("tool") not in G.TOOLSET:
                    rej["outil_hors_liste"] += 1
                    continue
                if cat == "raisonnement" and G.safe_eval(item.get("expression", "")) is None:
                    rej["expression_invalide"] += 1
                    continue
                text = G.user_text(item)
                if G.lang_of(text) not in (lang, None):
                    rej["langue_graine"] += 1
                    continue
                with _lock:
                    if seen.hit(text):
                        rej["doublon"] += 1
                        continue
                    why = prompt_blocked(item, idx, dec, held)
                    if why:
                        rej[why] += 1
                        continue
                    seen.add(text)
                append(path, item)
            append(out / "seed_calls.jsonl", {"call": call, "ok": True, "n": len(items)})
    prev = json.loads((out / "seed_rejections.json").read_text()) if (out / "seed_rejections.json").exists() else {}
    for k, v in prev.items():
        rej[k] += v
    (out / "seed_rejections.json").write_text(json.dumps(dict(rej), ensure_ascii=False, indent=1))
    print("graines:", len(read_jsonl(path)), dict(rej), flush=True)


# ------------------------------------------------------------------ gen
def chosen_message(item: dict, txt: str) -> dict | None:
    if item["category"] == "outil":
        d = G.parse_json(txt)
        if not isinstance(d, dict) or not isinstance(d.get("tool"), str) or not isinstance(d.get("arguments"), dict):
            return None
        return G.tool_call(d["tool"], d["arguments"])
    return {"role": "assistant", "content": txt.strip()}


def rejected_message(mode: str, val) -> dict | None:
    if mode == "false_trigger":
        if isinstance(val, str):
            val = G.parse_json(val)
        if not isinstance(val, dict) or not isinstance(val.get("tool"), str) or not isinstance(val.get("arguments"),
                                                                                                dict):  # fmt: skip
            return None
        return G.tool_call(val["tool"], val["arguments"])
    if isinstance(val, dict):  # {"content": ...} or {"text": ...}
        val = val.get("content") or val.get("text") or val.get("answer")
    if not isinstance(val, str) or not val.strip():
        return None
    return {"role": "assistant", "content": val.strip()}


def gen(a) -> None:
    from birds.synth.identity_facts import FACTS, RULES

    ov = client(a.client)
    work = Path(a.out) / "work"
    items = read_jsonl(work / "seeds.jsonl")
    done = read_jsonl(work / "gen.jsonl")
    done_ids = {r["id"] for r in done}
    counts = collections.Counter()
    for r in done:
        for m, v in (r.get("rejected") or {}).items():
            if not v.get("problems"):
                counts[m] += 1
    todo = [it for it in items if it["id"] not in done_ids]
    random.Random(7).shuffle(todo)
    if a.limit:
        todo = todo[: a.limit]
    print(f"{len(todo)} invites à traiter ({len(done_ids)} déjà faites)", flush=True)
    stop = threading.Event()

    claims = work / "claims"  # several gen processes on one run: each prompt is answered once
    claims.mkdir(exist_ok=True)

    def one(item):
        if stop.is_set():
            return None
        try:
            os.close(os.open(claims / item["id"], os.O_CREAT | os.O_EXCL))
        except FileExistsError:
            return None
        cat, lang = item["category"], item["lang"]
        tools = tools_for(cat)
        facts = FACTS[lang] if cat == "identite" else None
        rules = RULES[lang] if cat == "identite" else None
        msgs = G.chosen_messages(item, facts, rules, tools)
        kw = {"response_format": {"type": "json_object"}} if cat == "outil" else {}
        effort = "medium" if cat in ("raisonnement", "document") else "low"
        if effort == "medium" and a.chosen_model.startswith("DeepSeek"):
            effort = "high"  # DeepSeek V4.1 refuses "medium" (400): low, high, xhigh, max only
        txt, _, _ = ov.chat(a.chosen_model, msgs, max_tokens=a.max_tokens, lane=LANE, temperature=0.6, reasoning_effort=effort,
                            **kw)  # fmt: skip
        rec = {"id": item["id"], "category": cat, "lang": lang, "t": time.time(),
               "teachers": {"seed": a.seed_model, "chosen": a.chosen_model, "rejected": REJECTED_MODEL}}  # fmt: skip
        chosen = chosen_message(item, txt)
        if chosen is None:
            rec["chosen_problems"] = ["forme_choisi"]
            rec["chosen_raw"] = txt[:2000]
            return rec
        rec["chosen"] = chosen
        probs = G.chosen_problems(item, chosen, tools, " ".join(facts or []))
        rec["chosen_problems"] = probs
        if probs:
            return rec
        with _lock:
            modes = G.pick_modes(cat, counts, item["id"], allowed=G.allowed_modes(item, G.text_of(chosen)))
            for m in modes:
                counts[m] += 1  # provisional, so parallel prompts balance too
        rmsgs = G.rejected_messages(item, G.text_of(chosen), modes, tools)
        rtxt, _, _ = ov.chat(REJECTED_MODEL, rmsgs, max_tokens=4000, lane=LANE, temperature=0.8,
                             response_format={"type": "json_object"})  # fmt: skip
        data = G.parse_json(rtxt)
        rec["rejected"] = {}
        for m in modes:
            msg = rejected_message(m, (data or {}).get(m) if isinstance(data, dict) else None)
            probs = ["forme_rejet"] if msg is None else G.rejected_problems(item, m, chosen, msg, tools)
            rec["rejected"][m] = {"message": msg, "problems": probs}
            if probs:
                with _lock:
                    counts[m] -= 1
        return rec

    n = 0
    with ThreadPoolExecutor(a.threads) as ex:
        futs = [ex.submit(one, it) for it in todo]
        for fu in as_completed(futs):
            try:
                rec = fu.result()
            except ov.BudgetExceeded as e:
                if not stop.is_set():
                    print("BUDGET:", e, flush=True)
                stop.set()
                continue
            except Exception as e:  # noqa: BLE001
                print("échec:", str(e)[:160], flush=True)
                continue
            if rec is None:
                continue
            append(work / "gen.jsonl", rec)
            n += 1
            if n % 50 == 0:
                st = ov.status()["lanes"].get(LANE, {})
                print(f"{n}/{len(todo)} · {st.get('spent', 0):.3f} € · {dict(counts)}", flush=True)
    print(f"fini : {n} invites, {ov.status()['lanes'].get(LANE)}", flush=True)


# ------------------------------------------------------------------ build
def build(a) -> None:
    import bird_dpo

    from birds.schema import errors
    from birds.synth import final_v2 as F
    from birds.synth.identity_facts import FACTS
    from birds.synth.preference_v2 import as_record

    out = Path(a.out)
    work = out / "work"
    scratch = Path(a.scratch)
    items = {r["id"]: r for r in read_jsonl(work / "seeds.jsonl")}
    gens = read_jsonl(work / "gen.jsonl")
    tok = F.QwenTok(str(scratch / "tok/tokenizer.json"))
    print("portes…", flush=True)
    idx, dec, gate_files = contamination(scratch)
    held = held_out_keys(scratch)
    rej = collections.Counter()
    chosen_rej, rejected_rej = collections.Counter(), collections.Counter()
    per_prompt = collections.Counter()
    seen_ids = set()
    kept = {"train": [], "dev": []}
    stats = {s: collections.Counter() for s in kept}
    for g in sorted(gens, key=lambda r: r["id"]):
        item = items.get(g["id"])
        if item is None:
            rej["graine_absente"] += 1
            continue
        tools = tools_for(item["category"])
        facts = " ".join(FACTS[item["lang"]]) if item["category"] == "identite" else ""
        # the checks run again with the current code (a stored verdict may predate a fix)
        cp = g.get("chosen_problems") or G.chosen_problems(item, g["chosen"], tools, facts)
        if cp:
            for p in cp:
                chosen_rej[p.split(":")[0]] += 1
            continue
        if why := prompt_blocked(item, idx, dec, held):
            rej[why] += 1
            continue
        for mode, r in sorted((g.get("rejected") or {}).items()):
            if r.get("message") is not None:
                r = {**r, "problems": G.rejected_problems(item, mode, g["chosen"], r["message"], tools)}
            if r.get("problems"):
                rejected_rej[f"{mode}:{r['problems'][0]}"] += 1
                continue
            pair = G.make_pair(item, tools, g["chosen"], r["message"], mode, g["teachers"])
            if pair["id"] in seen_ids:
                rej["doublon_paire"] += 1
                continue
            last = contam_gate.fold(G.user_text(item))
            if per_prompt[last] >= G.MAX_PAIRS_PER_PROMPT:
                rej["invite_plafonnee"] += 1
                continue
            c, rj = as_record(pair, "chosen"), as_record(pair, "rejected")
            if errors(c) or errors({**rj, "tools": tools}):
                rej["schema"] += 1
                continue
            if F.bad_call(c):
                rej["appel_invalide_choisi"] += 1
                continue
            if F.brand_problem(c):
                rej["identite_choisi"] += 1
                continue
            ec, er = bird_dpo.encode_last(tok, c, a.max_len), bird_dpo.encode_last(tok, rj, a.max_len)
            if ec is None or er is None:
                rej["trop_long_ou_vide"] += 1
                continue
            seen_ids.add(pair["id"])
            per_prompt[last] += 1
            split = "dev" if G.is_dev(pair) else "train"
            kept[split].append(pair)
            st = stats[split]
            st["pairs"] += 1
            st["tokens"] += len(ec["input_ids"]) + len(er["input_ids"])
            st["label_tokens_chosen"] += sum(x != -100 for x in ec["labels"])
            st[f"lang_{pair['lang']}"] += 1
            st[f"failure:{mode}"] += 1
            st[f"category:{item['category']}"] += 1
    for split, pairs in kept.items():
        random.Random(f"gen5-dpo-{split}").shuffle(pairs)
        (out / f"pairs_{split}.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in pairs),
                                                  "utf-8")  # fmt: skip
    # spend of this lane, per model
    usage = collections.defaultdict(lambda: {"calls": 0, "in": 0, "out": 0, "eur": 0.0})
    upath = Path(a.client) / "usage.jsonl"
    for u in read_jsonl(upath):
        if u.get("lane") == LANE:
            x = usage[u["model"]]
            x["calls"] += 1
            x["in"] += u["in"]
            x["out"] += u["out"]
            x["eur"] = round(x["eur"] + u["eur"], 6)
    prompts = {s: len({G.prompt_key(p) for p in kept[s]}) for s in kept}
    manifest = {
        "name": "gen5 / dpo — paires de préférences générées",
        "built": time.strftime("%Y-%m-%d %H:%M"),
        "script": "scripts/gen5_dpo.py",
        "module": "birds/synth/gen5_dpo.py",
        "source": G.SOURCE,
        "group": "pref_gen5",
        "license": G.LICENSE,
        "teachers": {k: sorted({g["teachers"][k] for g in gens}) for k in ("seed", "chosen", "rejected")}
        | {"licenses": {m: G.TEACHERS[m] for g in gens for m in g["teachers"].values()}},
        "token_method": "jobs/bird_dpo.encode_last (birds.render.spans + chat template of the base), tokenizer.json "
                        "of the base; tokens = chosen + rejected sequences",
        "max_len": a.max_len,
        "dev_share": G.DEV_SHARE,
        "max_pairs_per_prompt": G.MAX_PAIRS_PER_PROMPT,
        "files": {f"pairs_{s}.jsonl": {"pairs": len(kept[s]), "prompts": prompts[s], **dict(stats[s])} for s in kept},
        "prompts_seeded": len(items),
        "prompts_answered": len(gens),
        "seed_rejections": json.loads((work / "seed_rejections.json").read_text())
        if (work / "seed_rejections.json").exists() else {},  # fmt: skip
        "chosen_rejections": dict(chosen_rej.most_common()),
        "rejected_rejections": dict(rejected_rej.most_common()),
        "pair_rejections": dict(rej.most_common()),
        "spend_eur": {m: dict(v) for m, v in usage.items()},
        "spend_eur_total": round(sum(v["eur"] for v in usage.values()), 4),
        "contamination_gates": ["birds/synth/contam_gate (evals, bench scripts) + " + ", ".join(Path(x).name
                                                                                                for x in gate_files),
                                "held out: final_v2 sft/eval, sft/eval_templates, dpo/pairs_dev (phrasing and eval "
                                "keys); prompts of final_v2 dpo/pairs_train excluded"],  # fmt: skip
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps({k: manifest[k] for k in ("files", "spend_eur_total", "pair_rejections")}, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["seed", "gen", "build"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--scratch", default=str(Path(DEFAULT_CLIENT).parent))
    ap.add_argument("--client", default=DEFAULT_CLIENT)
    ap.add_argument("--plan", type=int, default=1650)
    ap.add_argument("--pilot", type=int, default=0)
    ap.add_argument("--cats", default="", help="seed only these categories (comma separated): rebalance the modes")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--max-len", type=int, default=4096)
    ap.add_argument("--seed-model", default=SEED_MODEL)
    ap.add_argument("--chosen-model", default=CHOSEN_MODEL)
    ap.add_argument("--max-tokens", type=int, default=4000, help="chosen side (reasoning tokens included)")
    ap.add_argument("--tag", default="", help="prefix of the seed call ids (several runs side by side)")
    ap.add_argument("--dedupe-against", default="", help="seeds.jsonl of other runs (comma separated)")
    a = ap.parse_args()
    a.threads = min(a.threads, 16)
    {"seed": seed, "gen": gen, "build": build}[a.stage](a)


if __name__ == "__main__":
    main()
