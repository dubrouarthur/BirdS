"""The SFT mix of the December 2026 retraining (docs/RETRAIN_V3.md): the mix the model in production was trained on,
its router and tool records rebuilt with today's catalogue, plus the families of docs/TRAINING_V2.md § 9.

    .venv/bin/python scripts/build_mix_v3.py --base <final_v3>/train.jsonl --base-eval <final_v3>/eval.jsonl \
        --bench <bench.jsonl> --bench-stats <bench_stats.json> --out <dir> [--tokenizer <dir of the tokenizer>]

- the base: ``final_v3/sft`` of the data set of the production model, minus its router records (written with the
  catalogue of the time: 8 000 characters of system prompt, 12 600 today) and the other records of the same
  generator, which today's build replaces;
- today's ``scripts/build_tools_mix.py`` build (router decisions, native calls, canvas, drawings, file jobs,
  console, the indirect asks of ``scripts/retrain_v3_data.py`` and the teacher's validated phrasings);
- the § 9 families once more (``--copies``): they are a few thousand records among a hundred thousand;
- ``--base-share`` below 1 samples the base (the short option: continue from the weights in production).

Nothing of a bench reaches train: the generators' own filters, then two audits here (the bench's prompt hashes on
every record, the folded message of every router record against every bench phrase); a leak stops the build.
Writes train.jsonl, eval.jsonl (base eval + held-out templates), eval_templates.jsonl (held-out templates only)
and manifest.json (counts per source and per added family, tokens, audits, SHA-256).
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

BASE_TOKENS = 187_340_955  # plan.json of the run that trained the production model on the base (max_len 12288)
BASE_EXAMPLES = 124_810
STALE = {("bird_tools", None), ("bird_work_v2", "router")}  # (source, task or any): rebuilt by today's generators
KEEP = ("id", "source", "license", "lang", "task", "thinking", "tools", "messages", "template")
_PLACEHOLDER = re.compile(r"\[(?:Pr[ée]nom|Nom|Votre|Your|Name|First|Date|Signature|Ville|City)[^\]]{0,40}\]", re.I)
_MSG = re.compile(r"(?:^|\n)Message ?: (?P<m>[^\n]*)")


# the official-facts tool names the model in its description: made model-neutral (the product's text follows)
TOOL_TEXT = (("the model (Bird S 4B)", "the model"), ("le modèle (Bird S 4B)", "le modèle"))
# sources of the production mix whose dataset card does not name the model that wrote the answers: left out of this
# build (nothing can be checked about that model's terms); to restore once the generator is verified
UNVERIFIED = "nemotron_safety,grounded_qa,structured_extraction,s1_deepresearch,multilingual_thinking,when2call"


# Bird's office tools are about to gain finer edits: an answer that presents today's limit as a fact (« je ne peux
# pas modifier une seule diapositive », "the tool doesn't support…", "I can only regenerate the whole document") must
# not be learnt as permanent. Limits that stay true are not matched: no access to the person's computer, no invented
# data, safety refusals.
_OFFICE = (r"(?:diapo\w*|pr[ée]sentation|deck|slides?|document|fichier|tableur|feuille|classeur|cellules?|colonnes?|lignes?|"
           r"sections?|graphiques?|charts?|spreadsheet|sheet|workbook|cells?|rows?|columns?|file|pptx|docx|xlsx|powerpoint|excel|word)")
_LIMIT = re.compile(
    r"(?i)(?:l['’ ]outil|mes outils|mon outil|the tool|my tools?)[^.!?\n]{0,40}(?:ne (?:permet|permettent|sait|savent|g[èe]re(?:nt)?|prend|prennent)\b[^.!?\n]{0,12}pas|"
    r"(?:doesn['’]t|does not|don['’]t|do not|can(?:['’]t|not)|cannot) (?:support|allow|let|handle|edit|modify))|"
    r"je ne peux (?:pas|que)[^.!?\n]{0,60}(?:modifier|changer|[ée]diter|retoucher|trier|mettre en forme|fusionner|recr[ée]er|r[ée]g[ée]n[ée]rer|refaire)"
    r"[^.!?\n]{0,60}" + _OFFICE + r"|"
    r"je (?:dois|vais devoir|suis oblig[ée] de)[^.!?\n]{0,30}(?:recr[ée]er|r[ée]g[ée]n[ée]rer|refaire)[^.!?\n]{0,40}(?:enti[èe]re?(?:ment)?|complet|complète|en entier|tout)|"
    r"impossible de (?:modifier|trier|mettre en forme|fusionner|[ée]diter)[^.!?\n]{0,50}" + _OFFICE + r"|"
    r"Bird ne (?:sait|peut) pas encore|je ne (?:sais|peux) pas encore[^.!?\n]{0,60}" + _OFFICE + r"|"
    r"i can(?:['’]t|not)[^.!?\n]{0,60}(?:edit|modify|change|sort|format|merge|update)[^.!?\n]{0,60}" + _OFFICE + r"|"
    r"i can only (?:regenerate|recreate|rebuild|re-create)|i(?:['’]ll| will) (?:have|need) to (?:regenerate|recreate|rebuild)[^.!?\n]{0,40}(?:whole|entire|full)|"
    r"(?:isn['’]t|is not|aren['’]t|not yet) (?:yet )?(?:supported|possible)[^.!?\n]{0,40}" + _OFFICE + r"|"
    r"Bird (?:can['’]t|cannot|doesn['’]t) yet")
_MAKERS = {"make_slides", "make_document", "make_sheet"}
_SMALL_EDIT = re.compile(
    r"(?i)\b(?:change|remplace|corrige|modifie|renomme|ajoute|supprime|enl[èe]ve|retire|mets|passe|replace|rename|fix|add|remove|delete|update|swap)\b"
    r"[^.!?\n]{0,80}\b(?:diapo\w*|slide|titre|title|puce|bullet|section|paragraphe|paragraph|cellule|cell|ligne|row|colonne|column|mot|word|phrase|sentence)\b")


def tool_limit(rec: dict) -> tuple[str, str]:
    """('limit' | 'recreate' | '', the fragment): an assistant turn states a limit of Bird's office tools, or a whole
    deck / document / sheet is made again when the person asked for a small edit of the one made just before."""
    made = False
    last_user = ""
    for m in rec["messages"]:
        if m["role"] == "user" and isinstance(m.get("content"), str):
            last_user = m["content"]
        if m["role"] != "assistant":
            continue
        text = str(m.get("content") or "")
        hit = _LIMIT.search(text)
        if hit:
            return "limit", text[max(0, hit.start() - 100): hit.end() + 120]
        names = {c["function"]["name"] for c in m.get("tool_calls") or []}
        if names & _MAKERS:
            if made and len(last_user) < 400 and _SMALL_EDIT.search(last_user):
                return "recreate", last_user[:240]
            made = True
    return "", ""


def stale(rec: dict) -> bool:
    return (rec.get("source"), None) in STALE or (rec.get("source"), rec.get("task")) in STALE


def section9(rec: dict) -> str:
    """The § 9 family of a record of today's build ('' for the others)."""
    t = str(rec.get("template") or "")
    if t.startswith("r3t_"):  # the teacher's phrasings: many already, seen once
        return ""
    if rec.get("family"):
        return str(rec["family"])
    if t.startswith("fj_"):
        return "file_job"
    if t.startswith("cs_"):
        return "console"
    if t in ("of3", "ag1", "ag2", "age1"):
        return "team"
    if t.startswith(("fu", "sc")) and rec.get("task") in ("router", "tool_call_extra") and not t.startswith("sc_"):
        return "fuel_school_direct"
    return ""


def prompt_hash(rec: dict) -> str:
    """The bench's own fingerprint of a prompt (bench_stats.json ``prompt_hashes``)."""
    users = " ".join(m["content"] for m in rec["messages"] if m["role"] == "user" and isinstance(m["content"], str))
    return hashlib.sha1(" ".join(users.lower().split())[:2000].encode()).hexdigest()


def router_message(rec: dict) -> tuple[str, bool]:
    """(the user's message of a router record, it follows an earlier turn)."""
    user = next((m["content"] for m in reversed(rec["messages"]) if m["role"] == "user"), "")
    hits = list(_MSG.finditer(user))
    hit = hits[-1] if hits else None
    return (hit.group("m").strip() if hit else ""), ("Tour précédent" in user or "Previous turn" in user)


def leaks(rec: dict, hashes: set[str], folds: set[str]) -> str:
    """'' or how the record meets a bench: its prompt hash, or its router message is a bench phrase."""
    from birds.harness import router as R

    if prompt_hash(rec) in hashes:
        return "prompt_hash"
    if rec.get("task") == "router":
        text, follow = router_message(rec)
        if text and not follow and R.fold(text) in folds:
            return "phrase"
    return ""


def users_key(msgs: list[dict]) -> str:
    return hashlib.sha1(" ".join(" ".join(str(m.get("content")).lower().split()) for m in msgs
                                 if m["role"] == "user").encode()).hexdigest()  # fmt: skip


def alignment_positives(pairs: str, dev: str, base: str, hashes: set[str], folds: set[str]) -> tuple[list[dict], dict]:
    """SFT records from preference pairs: prompt + chosen answer, in the pair's own (production) format. Skipped: a
    prompt the base mix already answers (its ``pref_chosen`` records), a prompt of the held-out pairs, a second pair
    on the same prompt, a bench prompt. The rejected sides stay in the pairs file for a later preference stage."""
    held = set()
    for d in filter(None, dev.split(",")):
        with open(d, encoding="utf-8") as f:
            held |= {users_key(json.loads(x)["prompt"]) for x in f if x.strip()}
    known = set()
    with open(base, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                known.add(users_key(json.loads(line)["messages"]))
    out, st, seen = [], collections.Counter(), set()
    for one in filter(None, pairs.split(",")):
        for line in open(one, encoding="utf-8"):
            if not line.strip():
                continue
            x = json.loads(line)
            st["pairs"] += 1
            key = users_key(x["prompt"])
            why = ("already_in_base" if key in known else "held_out_pair" if key in held else
                   "same_prompt" if key in seen else "")  # fmt: skip
            rec = {"id": "align-" + x["id"], "source": x["source"], "license": x["license"], "lang": x["lang"],
                   "task": "pref_chosen", "thinking": bool(x.get("thinking")), "tools": x.get("tools") or [],
                   "messages": list(x["prompt"]) + list(x["chosen"]), "template": "align_" + str(x.get("failure"))}  # fmt: skip
            why = why or ("bench" if leaks(rec, hashes, folds) else "")
            if why:
                st["skipped_" + why] += 1
                continue
            seen.add(key)
            st["kept"] += 1
            fam = str(x.get("family"))
            st["family_" + ("injection" if fam.startswith("inject-") else fam.split("-", 1)[-1])] += 1
            st["failure_" + str(x.get("failure"))] += 1
            out.append(rec)
    return out, dict(st)


def clean(records: list[dict], hashes: set[str], folds: set[str]) -> tuple[list[dict], dict]:
    """The records without those that meet a bench, ids made unique; and what was removed. The generators filter
    on their own benches; this pass applies every bench to every record (a trigger-bench phrase in a canvas
    template, a web-search negative that is also a bench question)."""
    out, removed, seen = [], collections.Counter(), collections.Counter()
    for r in records:
        why = leaks(r, hashes, folds)
        if why:
            removed[why] += 1
            continue
        seen[r["id"]] += 1
        out.append(r if seen[r["id"]] == 1 else {**r, "id": f"{r['id']}-d{seen[r['id']]}"})
    return out, {"removed_" + k: v for k, v in removed.items()} | {"ids_renamed": sum(n - 1 for n in seen.values())}


def audit(records: list[dict], hashes: set[str], folds: set[str]) -> dict:
    from birds.harness import router as R

    by_hash, by_fold, ids = [], [], collections.Counter()
    for r in records:
        ids[r["id"]] += 1
        if prompt_hash(r) in hashes:
            by_hash.append(r["id"])
        if r.get("task") == "router":
            text, follow = router_message(r)
            if text and not follow and R.fold(text) in folds:
                by_fold.append(r["id"])
    return {"bench_prompt_hash_leaks": len(by_hash), "bench_phrase_leaks": len(by_fold),
            "duplicate_ids": sum(1 for n in ids.values() if n > 1), "examples": (by_hash + by_fold)[:5]}  # fmt: skip


def count_tokens(records: list[dict], tokenizer: str, max_len: int) -> dict:
    """Examples and tokens as the job counts them (birds.render: expand, encode, the real tokenizer)."""
    from transformers import AutoTokenizer

    from birds.render import encode, expand

    tok = AutoTokenizer.from_pretrained(tokenizer)
    out = {"records": len(records), "examples": 0, "tokens": 0, "dropped": 0, "longest": 0, "lengths": []}
    for r in records:
        for ex in expand(r):
            e = encode(tok, ex, max_len)
            if e is None:
                out["dropped"] += 1
                continue
            n = len(e["input_ids"])
            out["examples"], out["tokens"], out["longest"] = out["examples"] + 1, out["tokens"] + n, max(out["longest"], n)
            out["lengths"].append(n)
    return out


CAPS = (1024, 2048, 3072, 4096, 6144, 8192, 12288)


def length_shares(lengths: list[int]) -> dict:
    """Share of the examples and of the tokens that a smaller ``--max-len`` keeps (the job drops a longer example):
    what ``ovh_pipeline.py train --max-len`` reads to plan the epoch."""
    total = sum(lengths) or 1
    return {str(c): {"examples": round(sum(1 for n in lengths if n <= c) / max(len(lengths), 1), 4),
                     "tokens": round(sum(n for n in lengths if n <= c) / total, 4)} for c in CAPS}


def build(a) -> dict:
    import build_tools_mix as T
    import retrain_v3_data as V

    rng = random.Random(a.seed)
    sample_rng, sampled = random.Random(a.seed + 7), []
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tools = T.build(a.n, a.seed)
    hashes = set(json.loads(Path(a.bench_stats).read_text("utf-8"))["prompt_hashes"]) if a.bench_stats else set()
    folds = V._bench_folds()
    fresh, cleaned = clean(tools["train"], hashes, folds)
    tools["eval"], cleaned_eval = clean(tools["eval"], hashes, folds)
    fam = collections.Counter(section9(r) for r in fresh if section9(r))
    extra = []
    for c in range(1, a.copies):
        extra += [{**r, "id": f"{r['id']}-c{c}"} for r in fresh if section9(r)]
    added = fresh + extra
    # the personalisation family (scripts/personal_v3.py): teacher answers kept by the product's controllers
    import personal_v3 as P

    eval_users = set()
    if P.EVAL_SET.is_file():
        eval_users = {json.loads(x)["user"] for x in P.EVAL_SET.read_text("utf-8").splitlines() if x.strip()}
    personal_all = [] if a.no_personal else P.records(Path(a.personal) if a.personal else None)
    personal = [r for r in personal_all if not any(m["role"] == "user" and m["content"] in eval_users for m in r["messages"])]
    personal, cleaned_personal = clean(personal, hashes, folds)
    cleaned_personal["removed_eval_probe"] = len(personal_all) - len(personal) - sum(
        v for k, v in cleaned_personal.items() if k.startswith("removed_"))
    added += personal
    # the alignment set as positive examples: the chosen side of the preference pairs the production mix did not
    # already hold (same prompt), never a pair of the held-out slice (pairs_dev: preference accuracy before/after)
    align, align_stats = alignment_positives(a.pairs, a.pairs_dev, a.base, hashes, folds) if a.pairs else ([], {})
    added += align

    # the corporate family (scripts/corporate_v3.py): teacher requests and answers, one record per request
    corporate, seen_ask = [], set()
    for one in filter(None, a.corporate.split(",")):
        for line in open(one, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                key = users_key(r["messages"])
                if _PLACEHOLDER.search(next(m["content"] for m in r["messages"] if m["role"] == "user")):
                    continue  # a request with a blank left by the teacher (« [Prénom] »): not what a person sends
                if key not in seen_ask:
                    seen_ask.add(key)
                    corporate.append(r)
    corporate, cleaned_corporate = clean(corporate, hashes, folds)
    added += corporate
    # records converted from an open data set (scripts/tableqa_v3.py): one per prompt, none of a bench
    extra_recs, seen_extra = [], set()
    for one in filter(None, a.extra.split(",")):
        for line in open(one, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                key = users_key(r["messages"])
                if key not in seen_extra:
                    seen_extra.add(key)
                    extra_recs.append(r)
    extra_recs, cleaned_extra = clean(extra_recs, hashes, folds)
    added += extra_recs
    # this build's identity (scripts/identity_35b.py): rewrite or drop what speaks of the 4-billion model, then the
    # identity set of this model; the same pass runs on the base records and on eval.jsonl below
    ident, ident_new, ident_dropped = {}, [], []
    if a.identity == "35b":
        import identity_35b as I

        kept = []
        for r in added:
            x = I.apply(r, ident)
            if x is not None:
                kept.append(x)
        added = kept
        ident_new = I.generate(a.identity_fr, a.identity_en, a.seed)
        added += ident_new

    leak = audit(added, hashes, folds)
    leak["cleaned_before"] = {"train": cleaned, "eval": cleaned_eval}
    leak["eval"] = audit(tools["eval"], hashes, folds)
    if leak["bench_prompt_hash_leaks"] or leak["bench_phrase_leaks"] or leak["duplicate_ids"]:
        raise SystemExit(f"bench leak in the added records: {leak}")

    sha = hashlib.sha256()
    by_source: collections.Counter = collections.Counter()
    dropped: list[dict] = []
    n_base = base_bytes = kept_bytes = base_leaks = 0
    neutral_hits = collections.Counter()
    drop_src = set(filter(None, a.drop_sources.split(",")))
    unverified: list[dict] = []
    drop_tasks = set(filter(None, a.drop_tasks.split(",")))
    by_licence: list[dict] = []

    def neutral(line: str, where: str) -> str:
        if a.identity == "35b" and "(Bird S 4B)" in line:
            for old, new in TOOL_TEXT:
                neutral_hits[where] += line.count(old)
                line = line.replace(old, new)
        return line

    ident_base: collections.Counter = collections.Counter()
    ident_eval: dict = {}
    with (out / "train.jsonl").open("w", encoding="utf-8") as fo:

        def write(line: str):
            fo.write(line)
            sha.update(line.encode())

        # the added records first, then the base in a random order: the first N lines of the file (the job's
        # --head-records) are every addition plus a uniform sample of the base, with no rebuild and no new upload
        rng.shuffle(added)
        for r in added:
            by_source[r["source"] + " (v3)"] += 1
            write(neutral(json.dumps({k: r[k] for k in KEEP if k in r}, ensure_ascii=False) + "\n", "train"))
        base_lines = []
        with open(a.base, encoding="utf-8") as fi:
            for line in fi:
                if not line.strip():
                    continue
                r = json.loads(line)
                base_bytes += len(line)
                if stale(r):
                    dropped.append(r)
                    continue
                if r.get("source") in drop_src:
                    unverified.append(r)
                    continue
                if f"{r.get('source')}/{r.get('task')}" in drop_tasks:
                    by_licence.append(r)
                    continue
                if a.base_share < 1 and rng.random() >= a.base_share:
                    continue
                if hashes and prompt_hash(r) in hashes:
                    base_leaks += 1
                    continue
                if a.identity == "35b" and ("Bird" in line or r.get("source") in I.IDENTITY_SOURCES
                                            or r.get("task") in I.IDENTITY_TASKS):
                    x = I.apply(r, ident)
                    if x is None:
                        ident_dropped.append(r)
                        continue
                    if x is not r:
                        r, line = x, json.dumps(x, ensure_ascii=False) + "\n"
                if r.get("source") == "bird_identity":
                    ident_base[r["lang"]] += 1
                n_base += 1
                kept_bytes += len(line)
                by_source[r["source"]] += 1
                base_lines.append(neutral(line if line.endswith("\n") else line + "\n", "train"))
                if a.tokenizer and sample_rng.random() < a.length_sample:
                    sampled.append(r)
        rng.shuffle(base_lines)
        for line in base_lines:
            write(line)
        del base_lines
    held = [{k: r[k] for k in KEEP if k in r} for r in tools["eval"]]
    with (out / "eval_templates.jsonl").open("w", encoding="utf-8") as fo:
        for r in held:
            fo.write(neutral(json.dumps(r, ensure_ascii=False) + "\n", "eval_templates"))
    with (out / "eval.jsonl").open("w", encoding="utf-8") as fo:
        if a.base_eval:
            for line in open(a.base_eval, encoding="utf-8"):
                if not line.strip() or stale(json.loads(line)) or json.loads(line).get("source") in drop_src:
                    continue
                if "{source}/{task}".format(**{"source": None, "task": None, **json.loads(line)}) in drop_tasks:
                    continue
                if a.identity == "35b":
                    x = I.apply(json.loads(line), ident_eval)
                    if x is None:
                        continue
                    line = json.dumps(x, ensure_ascii=False) + "\n"
                fo.write(neutral(line if line.endswith("\n") else line + "\n", "eval"))
        if a.identity == "35b":
            for r in I.eval_records():
                fo.write(json.dumps(r, ensure_ascii=False) + "\n")
        for r in rng.sample(held, min(a.eval_templates, len(held))):
            fo.write(neutral(json.dumps(r, ensure_ascii=False) + "\n", "eval"))

    if a.tokenizer:
        new = count_tokens(added, a.tokenizer, a.max_len)
        old = count_tokens(dropped + ident_dropped + unverified + by_licence, a.tokenizer, a.max_len)
        licence_tokens = count_tokens(by_licence, a.tokenizer, a.max_len)["tokens"]
        unverified_tokens = {src: count_tokens([r for r in unverified if r["source"] == src], a.tokenizer, a.max_len)["tokens"]
                             for src in sorted(drop_src)}  # fmt: skip
        old.pop("lengths")
        lengths = {"added": length_shares(new.pop("lengths")),
                   "base_sample": length_shares(count_tokens(sampled, a.tokenizer, a.max_len)["lengths"]),
                   "base_sample_records": len(sampled)}
        method = ("base: plan.json of the production run (jobs/bird_job.py, real tokenizer, max_len 12288) minus the "
                  "dropped records counted here; added records: birds.render.encode with the production tokenizer")  # fmt: skip
    else:  # no tokenizer at hand: the base's own tokens-per-byte ratio
        ratio = BASE_TOKENS / max(base_bytes, 1)
        size = lambda rs: sum(len(json.dumps(r, ensure_ascii=False)) for r in rs)  # noqa: E731
        new = {"records": len(added), "tokens": round(size(added) * ratio), "examples": len(added)}
        old = {"records": len(dropped), "tokens": round(size(dropped + ident_dropped + unverified) * ratio),
               "examples": len(dropped + ident_dropped + unverified)}
        unverified_tokens, licence_tokens = {}, None
        method = "estimate: bytes × the base's tokens per byte (no tokenizer given)"
        lengths = None
    base_tokens = BASE_TOKENS - old["tokens"]
    base_examples = BASE_EXAMPLES - old["examples"]
    if a.base_share < 1:  # a sample: its share of the kept base, by bytes
        share = kept_bytes / max(base_bytes - sum(len(json.dumps(r, ensure_ascii=False)) + 1 for r in dropped), 1)
        base_tokens, base_examples = round(base_tokens * share), round(base_examples * share)
        method += " ; base sampled: tokens scaled by the bytes kept"
    bench_sha = hashlib.sha256(Path(a.bench).read_bytes()).hexdigest() if a.bench else ""
    teacher = V.PHRASINGS.with_name("phrasings_stats.json")
    man = {
        "name": a.name,
        "built": "scripts/build_mix_v3.py",
        "args": {"n": a.n, "seed": a.seed, "copies": a.copies, "base_share": a.base_share, "max_len": a.max_len},
        "totals": {"train_records": n_base + len(added), "train_examples": base_examples + new["examples"],
                   "train_tokens": base_tokens + new["tokens"]},  # fmt: skip
        "order": "added records first, then the base shuffled: a prefix of the file is a valid smaller mix",
        "base": {"file": Path(a.base).name, "records_kept": n_base, "tokens": base_tokens,
                 "dropped_stale": dict(collections.Counter(f"{r['source']}/{r['task']}" for r in dropped)),
                 "dropped_tokens": old["tokens"], "dropped_bench_hash": base_leaks,
                 "dropped_unverified_generator": {
                     "reason": "the dataset card does not name the model that wrote the answers (docs/data/final_v2/README.md, "
                               "« à vérifier »): left out until the generator and its terms are verified; restore with --drop-sources ''",
                     "records": dict(collections.Counter(r["source"] for r in unverified)), "tokens": unverified_tokens},
                 "dropped_upstream_licence": {
                     "reason": "grammarly/coedit is labelled Apache-2.0, but its grammar-correction rows come from NUCLE, Lang-8 and "
                               "FCE/W&I (non-commercial research licences) and its coherence rows from DiscoFuse (CC BY-SA)",
                     "records": dict(collections.Counter(f"{r['source']}/{r['task']}" for r in by_licence)), "tokens": licence_tokens},
                 "tool_text_made_neutral": {"patterns": [list(x) for x in TOOL_TEXT], "hits": dict(neutral_hits)}},  # fmt: skip
        "added": {"records": len(added), "tokens": new["tokens"], "examples": new["examples"],
                  "dropped_too_long": new.get("dropped", 0), "longest_tokens": new.get("longest"),
                  "by_task": dict(collections.Counter(r["task"] for r in added)),
                  "by_source": dict(collections.Counter(r["source"] for r in added)),
                  "section9_once": dict(fam), "section9_copies": a.copies,
                  "alignment": {**align_stats, "tokens": count_tokens(align, a.tokenizer, a.max_len)["tokens"]
                                if a.tokenizer and align else None},  # fmt: skip
                  "personal": {"records": len(personal), "by_task": dict(collections.Counter(r["task"] for r in personal)),
                               "by_lang": dict(collections.Counter(r["lang"] for r in personal)),
                               "tokens": count_tokens(personal, a.tokenizer, a.max_len)["tokens"] if a.tokenizer and personal else None,
                               "cleaned": cleaned_personal},  # fmt: skip
                  "corporate": {"records": len(corporate), "by_task": dict(collections.Counter(r["task"] for r in corporate)),
                                "by_lang": dict(collections.Counter(r["lang"] for r in corporate)),
                                "tokens": count_tokens(corporate, a.tokenizer, a.max_len)["tokens"] if a.tokenizer and corporate else None,
                                "cleaned": cleaned_corporate},  # fmt: skip
                  "open_data": {"records": len(extra_recs), "by_source": dict(collections.Counter(r["source"] for r in extra_recs)),
                                "by_license": dict(collections.Counter(r["license"] for r in extra_recs)),
                                "tokens": count_tokens(extra_recs, a.tokenizer, a.max_len)["tokens"] if a.tokenizer and extra_recs else None,
                                "cleaned": cleaned_extra,
                                "stats": [json.loads(Path(x).with_suffix(".stats.json").read_text("utf-8"))
                                          for x in filter(None, a.extra.split(",")) if Path(x).with_suffix(".stats.json").is_file()]},  # fmt: skip
                  "identity": None if a.identity != "35b" else {
                      "name": I.NAME, **I.summary(ident), "eval": I.summary(ident_eval),
                      "new_records": len(ident_new), "new_by_lang": dict(collections.Counter(r["lang"] for r in ident_new)),
                      "new_by_template": dict(collections.Counter(r["template"] for r in ident_new)),
                      "new_tokens": count_tokens(ident_new, a.tokenizer, a.max_len)["tokens"] if a.tokenizer else None,
                      "bird_identity_kept_in_base": dict(ident_base), "base_records_dropped": len(ident_dropped),
                      "held_out_probes": len(I.probes())},  # fmt: skip
                  "retrain_v3": tools["stats"].get("retrain_v3"),
                  "tools_mix": {k: tools["stats"]["train"][k] for k in tools["stats"]["train"]}},  # fmt: skip
        "teacher": json.loads(teacher.read_text("utf-8")) if teacher.is_file() else None,
        "eval": {"records": sum(1 for _ in open(out / "eval.jsonl", encoding="utf-8")),
                 "held_out_template_records": len(held), "held_out_templates": len(tools["stats"]["held_out_templates"])},  # fmt: skip
        "token_method": method,
        "by_max_len": lengths,
        "leak_audit": {**leak, "bench_phrases_checked": len(folds), "bench_prompt_hashes": len(hashes)},
        "eval_index": {"bench": [{"file": "bench.jsonl", "sha256": bench_sha, "items": len(hashes)}]},
        "train_sha256": sha.hexdigest(),
        "by_source": dict(sorted(by_source.items(), key=lambda kv: -kv[1])),
    }
    (out / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", "utf-8")
    return man


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", required=True, help="train.jsonl of final_v3/sft (the production model's mix)")
    ap.add_argument("--base-eval", default="")
    ap.add_argument("--bench", default="", help="bench.jsonl (its SHA-256 goes into the manifest: the launch guard)")
    ap.add_argument("--bench-stats", default="", help="bench_stats.json (prompt hashes: the leak audit)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", default="mix_v3")
    ap.add_argument("--n", type=int, default=6000, help="router records of the tools build")
    ap.add_argument("--copies", type=int, default=2, help="times the § 9 families are seen in an epoch")
    ap.add_argument("--base-share", type=float, default=1.0)
    ap.add_argument("--eval-templates", type=int, default=600, help="held-out template records added to eval.jsonl")
    ap.add_argument("--tokenizer", default="", help="folder or hub name of the tokenizer: exact token counts")
    ap.add_argument("--length-sample", type=float, default=0.03, help="share of the base whose lengths are "
                    "counted, for the plan at a smaller --max-len")  # fmt: skip
    ap.add_argument("--max-len", type=int, default=12288)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--pairs", default="", help="preference pairs (pairs_train.jsonl): chosen sides become SFT records")
    ap.add_argument("--pairs-dev", default="", help="held-out pairs: never in train")
    ap.add_argument("--drop-sources", default="", help=f"sources of the base left out (for this run: {UNVERIFIED})")
    ap.add_argument("--drop-tasks", default="", help="source/task pairs of the base left out for their upstream licence "
                    "(for this run: coedit/edit_gec,coedit/edit_coherence)")  # fmt: skip
    ap.add_argument("--extra", default="", help="records converted from open data (scripts/tableqa_v3.py), comma-separated")
    ap.add_argument("--corporate", default="", help="corporate.jsonl files (scripts/corporate_v3.py), comma-separated")
    ap.add_argument("--identity", default="", choices=["", "35b"], help="35b: the identity of the 35-billion build "
                    "(scripts/identity_35b.py): rewrite, drop, new set")  # fmt: skip
    ap.add_argument("--identity-fr", type=int, default=1200)
    ap.add_argument("--identity-en", type=int, default=800)
    ap.add_argument("--personal", default="", help="personal.jsonl elsewhere than docs/data/retrain_v3/")
    ap.add_argument("--no-personal", action="store_true", help="without docs/data/retrain_v3/personal.jsonl")
    a = ap.parse_args(argv)
    man = build(a)
    print(json.dumps({k: man[k] for k in ("totals", "base", "leak_audit")}, ensure_ascii=False, indent=1))
    print(json.dumps(man["added"]["section9_once"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
