"""Assemble the FINAL phase-A training set of Bird S 4B: SFT (train + held-out eval) and DPO pairs, ready to train.

    PYTHONPATH=.:$PYLIB .venv/bin/python scripts/build_final_v2.py --scratch SCRATCH --out SCRATCH/final_v2 \
        --tokenizer SCRATCH/tok/tokenizer.json --bench SCRATCH/assets/bench/bench.jsonl \
        --bench SCRATCH/mix_in/tools_mix/bench_heldout.jsonl --refs SCRATCH/data-v2/open/refs.jsonl.zst \
        [--manifest-copy docs/data/final_v2/manifest.json --sample docs/data/final_v2/sample.jsonl]

``$PYLIB`` holds ``tokenizers`` (and ``zstandard`` for the refs file). Inputs, all local (nothing is generated, no
teacher, no inference): ``mix_v2/`` (Bird-native procedural families; its v1 recall is replaced by the cleaned
``data-v2/existing``), ``qa/clean.jsonl`` (filtered open-weight teacher examples, converted here), ``corporate_v2/``,
``pref3/`` (chosen sides for the SFT, pairs for the DPO), ``data-v2/existing/`` and ``data-v2/open_more/<source>/``.

Rules, applied to every record (a record that breaks one is dropped and counted, never only warned about):

1. one common format, ``birds/schema.py`` valid, every tool call valid against its offered schema;
2. identity and brand: no other model identity, no base-model name the user did not write, Bird's brand rules
   (``birds.scoring.brand_violation``) on Bird's own answers, ``identity_facts.record_problems`` on identity records;
   a French teacher example reasons in French;
3. contamination, zero overlap: ``birds/synth/contam_gate.py`` (evals/, bench/, every bench and eval script, plus the
   user turns of each ``--bench`` file: exact, 8-gram, containment, MinHash ≥ 0.8) and 13-gram hits against the eval
   references of the open sets (``--refs``: BFCL, When2Call test, τ², …) and the ``--bench`` files;
4. encodable: every example (one per user turn, ``birds.render.expand``) encodes with the base's chat template and
   tokenizer (``birds.render.encode``, what ``jobs/bird_job.py`` runs) within ``--max-len`` (12 288, the long slice);
5. deduplication across ALL sources: normalized first user turn + answer hash; one phrasing at most 3 times;
6. families capped (``birds.synth.final_v2.PLAN``, order = priority), drawn with seed 0; 1 % of every family (by hash
   of its user turns) plus the held-out template families of mix_v2 go to ``sft/eval.jsonl``, never to train.

Outputs: ``sft/train.jsonl``, ``sft/eval.jsonl``, ``dpo/pairs_train.jsonl``, ``dpo/pairs_dev.jsonl``,
``manifest.json`` (counts per block / family / source / language / reasoning, tokens measured with the real tokenizer,
rejections by reason, SHA-256) and ``README.md`` (French).
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import multiprocessing as mp
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "jobs"))

from birds.schema import errors  # noqa: E402
from birds.synth import (
    contam_gate,  # noqa: E402
    identity_facts,  # noqa: E402
)
from birds.synth import final_v2 as F  # noqa: E402

CODE_VERSION = "final_v2-7"


# ------------------------------------------------------------------ inputs
def input_files(a) -> list[tuple[str, Path]]:
    s = Path(a.scratch)
    files = [
        ("mix", Path(a.mix_v2 or s / "mix_v2") / "train.jsonl"),
        ("mix_eval", Path(a.mix_v2 or s / "mix_v2") / "eval.jsonl"),
        ("qa", Path(a.qa or s / "qa" / "clean.jsonl")),
        ("corp", Path(a.corporate or s / "corporate_v2" / "train.jsonl")),
        ("pref", Path(a.pref or s / "pref3") / "sft_chosen.jsonl"),
        ("ex", Path(a.existing or s / "data-v2" / "existing") / "train.jsonl"),
    ]
    om = Path(a.open_more or s / "data-v2" / "open_more")
    files += [("om", p) for p in sorted(om.glob("*/part-*.jsonl"))]
    return [(pool, p) for pool, p in files if p.exists()]


def _index_file(args) -> tuple[int, dict, int]:
    fid, pool, path = args
    groups: dict[str, list[int]] = collections.defaultdict(list)
    n = 0
    with open(path, "rb") as f:
        while True:
            off = f.tell()
            line = f.readline()
            if not line:
                break
            if not line.strip():
                continue
            n += 1
            rec = json.loads(line)
            g = F.group_of(pool, rec) or f"?{pool}:{rec.get('source')}"
            groups[g].append(off)
    return fid, dict(groups), n


# ------------------------------------------------------------------ per-record check (worker side)
W: dict = {}


def set_gates(bench_strings, refs, bench_files) -> None:
    """Contamination indexes, built once in the parent: the forked workers share them."""
    from birds.synth.open_more_v2 import Decontaminator, load_refs

    W["idx"] = contam_gate.build_index(extra=bench_strings) if bench_strings else contam_gate.default_index()
    dec = Decontaminator()
    for p in list(refs) + list(bench_files):
        load_refs(dec, Path(p))
    W["dec"] = dec


def _init_worker(files, tokenizer, max_len):
    W["files"] = files
    W["fh"] = {}
    W["tok"] = F.QwenTok(tokenizer)  # one per process, created after the fork
    W["max_len"] = max_len


def read_rec(fid: int, off: int) -> dict:
    fh = W["fh"].get(fid)
    if fh is None:
        fh = W["fh"][fid] = open(W["files"][fid][1], "rb")  # noqa: SIM115 - kept open for the worker's life
    fh.seek(off)
    return json.loads(fh.readline())


def load(pool: str, raw: dict) -> tuple[dict, str, str]:
    """(normalized record, group, block). Raises ValueError when the record cannot be converted."""
    rec = F.convert_qa(raw) if pool == "qa" else raw
    group = F.group_of(pool, rec)
    if group is None or group not in F.PLAN:
        raise ValueError("hors_plan")
    block = F.PLAN[group][0]
    rec = F.normalize(rec, group, block)
    if group in F.EMAIL_SCRUB:
        rec, n = F.scrub_emails(rec)
        if n:
            rec["meta"] = {**(rec.get("meta") or {}), "emails_replaced": n}
    if not group.startswith(F.BIRD_NATIVE) and F.trace_lang_problem(rec):
        rec = F.strip_english_trace(rec)  # without its trace, a reasoning record becomes plain recall
        block = rec["block"] = "rappel" if block == "reflexion" else block
    return rec, group, block


def check(job: tuple[int, int]) -> dict:
    fid, off = job
    pool = W["files"][fid][0]
    out = {"k": f"{fid}:{off}"}
    try:
        rec, group, block = load(pool, read_rec(fid, off))
    except (ValueError, KeyError) as e:
        out["reason"] = "conversion" if str(e) != "hors_plan" else "hors_plan"
        return out
    out.update(id=rec["id"], source=rec.get("source"), license=rec.get("license"), lang=rec.get("lang"),
               thinking=bool(rec.get("thinking")), group=group, block=block)  # fmt: skip
    pair, phr = F.keys(rec)
    out.update(pair=pair, phr=phr, ans=F.final_answer_key(rec), ek=F.eval_keys(rec))
    if (rec.get("meta") or {}).get("emails_replaced"):
        out["emails"] = rec["meta"]["emails_replaced"]
    if errors(rec):
        out["reason"] = "schema"
    elif why := F.quality_problem(rec, group):
        out["reason"] = why
    elif F.bad_call(rec):
        out["reason"] = "appel_invalide"
    elif group == "mix:identity" and identity_facts.record_problems(rec):
        out["reason"] = "regles_identite"
    elif why := F.brand_problem(rec):
        out["reason"] = why
    elif why := F.trace_lang_problem(rec):  # a Bird-native or teacher French record reasoning in English
        out["reason"] = why
    elif hit := contam_gate.record_hit(rec, W["idx"]):
        out["reason"] = "contamination_" + hit.split(":")[0]
    elif hit := W["dec"].hit(rec):
        out["reason"] = "contamination_refs"
        out["ref"] = hit
    if "reason" in out:
        return out
    if (rec.get("meta") or {}).get("trace_removed"):
        out["trace_en"] = True
    why, st = F.encode_check(W["tok"], rec, W["max_len"])
    out.update(st)
    if why:
        out["reason"] = why
    return out


# ------------------------------------------------------------------ DPO pairs
def check_pairs(path: Path, tok, idx, dec, max_len: int, rej: collections.Counter,
                held_out: set[str] = frozenset()) -> tuple[list[str], dict]:  # fmt: skip
    """Pairs kept: valid, clean chosen side, encodable; a prompt (all user turns) of ``held_out`` (DPO dev, SFT eval) is
    dropped, and one last user turn gives at most ``MAX_PAIRS_PER_PROMPT`` pairs."""
    import bird_dpo

    from birds.synth.preference_v2 import as_record

    kept, st = [], collections.Counter()
    per_prompt = collections.Counter()
    with path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            p = json.loads(line)
            phr = F.keys({"messages": p["prompt"] + p["chosen"]})[1]
            if phr in held_out:
                rej["invite_tenue_a_l_ecart"] += 1
                continue
            last = next((m.get("content") or "" for m in reversed(p["prompt"]) if m["role"] == "user"), "")
            if per_prompt[contam_gate.fold(last)] >= F.MAX_PAIRS_PER_PROMPT:
                rej["invite_plafonnee"] += 1
                continue
            c, r = as_record(p, "chosen"), as_record(p, "rejected")
            if errors(c) or errors(r):
                rej["schema"] += 1
                continue
            if F.bad_call(c):
                rej["appel_invalide_choisi"] += 1
                continue
            if F.brand_problem(c):
                rej["identite_choisi"] += 1
                continue
            if contam_gate.record_hit(c, idx) or dec.hit(c):
                rej["contamination"] += 1
                continue
            ec, er = bird_dpo.encode_last(tok, c, max_len), bird_dpo.encode_last(tok, r, max_len)
            if ec is None or er is None:
                rej["trop_long_ou_vide"] += 1
                continue
            per_prompt[contam_gate.fold(last)] += 1
            kept.append(line.rstrip("\n"))
            st["pairs"] += 1
            st["tokens"] += len(ec["input_ids"]) + len(er["input_ids"])
            st[f"lang_{p.get('lang')}"] += 1
            st[f"failure:{p.get('failure')}"] += 1
            st["thinking"] += bool(p.get("thinking"))
    return kept, dict(st)


def pair_prompt_keys(path: Path) -> set[str]:
    out = set()
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                p = json.loads(line)
                out.add(F.keys({"messages": p["prompt"] + p["chosen"]})[1])
    return out


# ------------------------------------------------------------------ helpers
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def file_sig(path: Path) -> str:
    st = path.stat()
    return f"{path}:{st.st_size}:{int(st.st_mtime)}"


def bench_strings(paths) -> list[str]:
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    out += [str(m.get("content") or "") for m in rec.get("messages") or [] if m.get("role") == "user"]
    return out


def git_oid(path: Path) -> str:
    try:
        return subprocess.run(["git", "hash-object", str(path)], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


# ------------------------------------------------------------------ build
def build(a) -> dict:
    t0 = time.time()
    out = Path(a.out)
    (out / "sft").mkdir(parents=True, exist_ok=True)
    (out / "dpo").mkdir(parents=True, exist_ok=True)
    files = input_files(a)
    print(f"{len(files)} fichiers d'entrée", flush=True)

    # 1. index: offsets of every line, by family
    ctx = mp.get_context("fork")
    groups: dict[str, list[tuple[int, int]]] = collections.defaultdict(list)
    pool_lines = collections.Counter()
    with ctx.Pool(a.workers) as pool:
        for fid, gr, n in pool.imap_unordered(_index_file, [(i, p, str(f)) for i, (p, f) in enumerate(files)]):
            pool_lines[files[fid][0]] += n
            for g, offs in gr.items():
                groups[g] += [(fid, o) for o in offs]
    for g in groups:
        groups[g].sort()
    print(f"index: {sum(map(len, groups.values()))} lignes, {len(groups)} familles ({time.time() - t0:.0f}s)", flush=True)

    # 2. candidates: seeded order inside each family, a margin above the cap for the rejections
    eval_groups = sorted(g for g in groups if g.startswith("mix:") and g in F.PLAN)
    mix_eval_fids = {i for i, (p, _) in enumerate(files) if p == "mix_eval"}
    cands: dict[str, list[tuple[int, int]]] = {}
    for g, (_, cap) in F.PLAN.items():
        lines = [x for x in groups.get(g, []) if x[0] not in mix_eval_fids]
        cands[g] = F.shuffled(lines, a.seed, g)[: min(len(lines), math.ceil(cap * a.margin) + 100)]
    ev_cands = [x for g in eval_groups for x in groups[g] if x[0] in mix_eval_fids]

    # 3. checks (parallel, cached)
    cache_path = Path(a.cache) if a.cache else None
    sigs = {str(i): file_sig(f) for i, (_, f) in enumerate(files)}
    sig = hashlib.sha1(json.dumps([CODE_VERSION, a.max_len, sigs, a.bench, a.refs], sort_keys=True).encode()).hexdigest()
    cache: dict[str, dict] = {}
    if cache_path and cache_path.exists():
        with cache_path.open(encoding="utf-8") as f:
            head = json.loads(f.readline())
            if head.get("sig") == sig:
                cache = {m["k"]: m for m in map(json.loads, f)}
    jobs = sorted({x for v in cands.values() for x in v} | set(ev_cands))
    todo = [j for j in jobs if f"{j[0]}:{j[1]}" not in cache]
    print(f"vérifications : {len(jobs)} candidats, {len(todo)} à calculer ({time.time() - t0:.0f}s)", flush=True)
    bstr = bench_strings(a.bench or [])
    set_gates(bstr, a.refs or [], a.bench or [])
    print(f"portes de contamination prêtes ({time.time() - t0:.0f}s)", flush=True)
    if todo:
        with ctx.Pool(a.workers, _init_worker, ([(p, str(f)) for p, f in files], a.tokenizer, a.max_len)) as pool:
            for k, m in enumerate(pool.imap_unordered(check, todo, chunksize=64)):
                cache[m["k"]] = m
                if k % 20000 == 0:
                    print(f"  {k}/{len(todo)} ({time.time() - t0:.0f}s)", flush=True)
        if cache_path:
            with cache_path.open("w", encoding="utf-8") as f:
                f.write(json.dumps({"sig": sig}) + "\n")
                f.writelines(json.dumps(m, ensure_ascii=False) + "\n" for m in cache.values())
    print(f"vérifications faites ({time.time() - t0:.0f}s)", flush=True)

    # 4. selection, in the order of PLAN (priority), deduplicated across all sources
    rej: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    seen_pair, per_phr, ids = set(), collections.Counter(), set()
    train_sel, eval_sel = [], []  # (fid, off, final id, meta)
    dpo_dev_keys = pair_prompt_keys(Path(a.pref or Path(a.scratch) / "pref3") / "pairs_dev.jsonl")

    def unique_id(m):
        i = m["id"]
        if i in ids:
            i = f"{i}~{m['k'].replace(':', '-')}"
        ids.add(i)
        return i

    eval_phr, eval_ek = set(), set()
    tmpl_sel = []  # held-out template families of mix_v2: a separate diagnostic file, not the train-like eval
    for j in ev_cands:
        m = cache[f"{j[0]}:{j[1]}"]
        if m.get("reason"):
            rej["eval:" + (m.get("group") or "?")][m["reason"]] += 1
            continue
        if m["pair"] in seen_pair:
            rej["eval:" + m["group"]]["doublon"] += 1
            continue
        seen_pair.add(m["pair"])
        eval_phr.add(m["phr"])
        eval_ek.update(m.get("ek") or ())
        tmpl_sel.append((j[0], j[1], unique_id(m), m))
    same_ans = collections.Counter()
    for g, (_, cap) in F.PLAN.items():
        n_train = 0
        ans_cap = F.SAME_ANSWER_CAP.get(g, F.MAX_SAME_ANSWER)
        for j in cands[g]:
            m = cache[f"{j[0]}:{j[1]}"]
            if n_train >= cap:
                break
            if m.get("reason"):
                rej[g][m["reason"]] += 1
                continue
            if m["pair"] in seen_pair:
                rej[g]["doublon"] += 1
                continue
            if per_phr[m["phr"]] >= F.MAX_PER_PHRASING:
                rej[g]["formulation_x3"] += 1
                continue
            if g == "pref_chosen" and m["phr"] in dpo_dev_keys:
                rej[g]["invite_du_dev_dpo"] += 1
                continue
            if m["phr"] in eval_phr or eval_ek.intersection(m.get("ek") or ()):
                rej[g]["invite_en_eval"] += 1
                continue
            if m.get("ans") and same_ans[(g, m["ans"])] >= ans_cap:
                rej[g]["reponse_identique"] += 1
                continue
            seen_pair.add(m["pair"])
            per_phr[m["phr"]] += 1
            if m.get("ans"):
                same_ans[(g, m["ans"])] += 1
            if F.in_eval(m["phr"]):
                eval_phr.add(m["phr"])
                eval_ek.update(m.get("ek") or ())
                eval_sel.append((j[0], j[1], unique_id(m), m))
                continue
            train_sel.append((j[0], j[1], unique_id(m), m))
            n_train += 1
    # a train request that also sits in eval (another target, or the same first turn / document) flatters the eval loss
    before = len(train_sel)
    train_sel = [x for x in train_sel if x[3]["phr"] not in eval_phr and not eval_ek.intersection(x[3].get("ek") or ())]
    if before > len(train_sel):
        rej["*"]["invite_en_eval_apres_coup"] += before - len(train_sel)
    print(f"sélection : {len(train_sel)} train, {len(eval_sel)} eval, {len(tmpl_sel)} éval gabarits "
          f"({time.time() - t0:.0f}s)", flush=True)  # fmt: skip

    # 5. write (train shuffled, seed 0), re-reading each line from its source
    fhs = {}

    def rec_of(fid, off, rid):
        fh = fhs.get(fid) or fhs.setdefault(fid, open(files[fid][1], "rb"))  # noqa: SIM115
        fh.seek(off)
        rec, _, _ = load(files[fid][0], json.loads(fh.readline()))
        rec["id"] = rid
        return rec

    def write(path: Path, sel) -> None:
        with path.open("w", encoding="utf-8") as f:
            for fid, off, rid, _ in sel:
                f.write(json.dumps(rec_of(fid, off, rid), ensure_ascii=False) + "\n")

    train_sel = F.shuffled(train_sel, a.seed, "train")
    write(out / "sft" / "train.jsonl", train_sel)
    write(out / "sft" / "eval.jsonl", eval_sel)
    write(out / "sft" / "eval_templates.jsonl", tmpl_sel)
    for fh in fhs.values():
        fh.close()

    # final re-check of the written files: schema, ids, contamination on a sample (the build fails, never only warns)
    idx = W["idx"]
    seen = set()
    with (out / "sft" / "train.jsonl").open(encoding="utf-8") as f:
        for k, line in enumerate(f):
            r = json.loads(line)
            assert not errors(r), (r["id"], errors(r))
            assert r["id"] not in seen, r["id"]
            seen.add(r["id"])
            if k % 13 == 0:
                contam_gate.assert_clean([r], idx)
    print(f"fichiers SFT écrits et revérifiés ({time.time() - t0:.0f}s)", flush=True)

    # 6. DPO pairs
    idx, dec = W["idx"], W["dec"]
    tok = F.QwenTok(a.tokenizer)
    dpo_rej: dict[str, collections.Counter] = {}
    dpo_stats = {}
    sft_eval_phr = {x[3]["phr"] for x in eval_sel + tmpl_sel}
    for name in ("pairs_train", "pairs_dev"):
        dpo_rej[name] = collections.Counter()
        held = (dpo_dev_keys | sft_eval_phr) if name == "pairs_train" else set()
        kept, st = check_pairs(Path(a.pref or Path(a.scratch) / "pref3") / f"{name}.jsonl", tok, idx, dec,
                               a.dpo_max_len, dpo_rej[name], held)  # fmt: skip
        (out / "dpo" / f"{name}.jsonl").write_text("".join(x + "\n" for x in kept), "utf-8")
        dpo_stats[name] = st
    print(f"DPO : {dpo_stats['pairs_train'].get('pairs')} + {dpo_stats['pairs_dev'].get('pairs')} paires "
          f"({time.time() - t0:.0f}s)", flush=True)  # fmt: skip

    manifest = make_manifest(a, files, pool_lines, groups, train_sel, eval_sel, tmpl_sel, rej, dpo_stats, dpo_rej, out,
                             t0, idx)  # fmt: skip
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", "utf-8")
    (out / "README.md").write_text(readme_md(manifest), "utf-8")
    if a.manifest_copy:
        Path(a.manifest_copy).parent.mkdir(parents=True, exist_ok=True)
        Path(a.manifest_copy).write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", "utf-8")
        (Path(a.manifest_copy).parent / "README.md").write_text(readme_md(manifest), "utf-8")
    if a.sample:
        write_sample(Path(a.sample), out / "sft" / "train.jsonl", a.sample_n, a.seed)
    return manifest


def write_sample(path: Path, train: Path, n: int, seed: int) -> None:
    """n records drawn at random (seed), one pass over the file (reservoir)."""
    import random

    rng = random.Random(f"{seed}:sample")
    res: list[str] = []
    with train.open(encoding="utf-8") as f:
        for k, line in enumerate(f):
            if len(res) < n:
                res.append(line)
            elif (j := rng.randrange(k + 1)) < n:
                res[j] = line
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(res), "utf-8")


# ------------------------------------------------------------------ manifest and README
def _agg(sel) -> dict:
    keys = ("records", "examples", "tokens", "label_tokens", "fr", "en", "thinking", "thinking_tokens", "long",
            "long_tokens", "long_padded", "trace_en", "emails_replaced")  # fmt: skip
    d = dict.fromkeys(keys, 0)
    for *_, m in sel:
        d["records"] += 1
        d["examples"] += m["examples"]
        d["tokens"] += m["tokens"]
        d["label_tokens"] += m["labels"]
        d[m["lang"]] += 1
        d["thinking"] += m["thinking"]
        d["thinking_tokens"] += m["tokens"] if m["thinking"] else 0
        lg = m["longest"] > F.SHORT_LEN
        d["long"] += lg
        d["long_tokens"] += m["tokens"] if lg else 0
        d["long_padded"] += lg and m["labels"] < 0.05 * m["tokens"]  # long by its tool catalog, not by what it teaches
        d["emails_replaced"] += m.get("emails", 0)
        d["trace_en"] += bool(m.get("trace_en"))
    return d


def _by(sel, key) -> dict:
    groups = collections.defaultdict(list)
    for x in sel:
        groups[key(x[3])].append(x)
    return {k: _agg(v) for k, v in sorted(groups.items())}


def provenance(a, sources) -> dict:
    """Upstream repository, licence, generator and attribution of every source of the set (README « Sources »)."""
    om_path = Path(a.open_more or Path(a.scratch) / "data-v2" / "open_more") / "manifest.json"
    om = json.loads(om_path.read_text("utf-8"))["sources"] if om_path.exists() else {}
    out = {}
    for src in sorted(sources):
        if src in om:
            o = om[src]
            out[src] = {"repo": o.get("repo"), "license": o.get("license"), "generator": o.get("generator") or "",
                        "attribution": o.get("attribution") or "", "verified": "confirm" not in (o.get("generator") or "")}  # fmt: skip
        else:
            p = F.PROVENANCE.get(src) or {"repo": "?", "license": "?", "generator": "non documenté", "verified": False}
            out[src] = {"attribution": "", **p}
    return out


def make_manifest(a, files, pool_lines, groups, train_sel, eval_sel, tmpl_sel, rej, dpo_stats, dpo_rej, out, t0,
                  idx) -> dict:  # fmt: skip
    tot = _agg(train_sel)
    r = max(tot["records"], 1)
    by_block = _by(train_sel, lambda m: m["block"])
    bird = _agg([x for x in train_sel if x[3]["group"].startswith(F.BIRD_NATIVE)])
    ent_doc = sum(by_block.get(b, {}).get("records", 0) for b in ("entreprise", "documents"))
    ent_doc_sel = [x for x in train_sel if x[3]["block"] in ("entreprise", "documents")]
    ent_doc_fr = sum(x[3]["lang"] == "fr" for x in ent_doc_sel)
    ent_doc_bird = sum(x[3]["group"].startswith(F.BIRD_NATIVE) for x in ent_doc_sel)
    lic = collections.Counter(x[3]["license"] for x in train_sel)
    found_out = {g: len(v) for g, v in sorted(groups.items()) if g not in F.PLAN and g not in F.EXCLUDED}
    files_meta = {}
    for p in ("sft/train.jsonl", "sft/eval.jsonl", "sft/eval_templates.jsonl", "dpo/pairs_train.jsonl",
              "dpo/pairs_dev.jsonl"):  # fmt: skip
        fp = out / p
        files_meta[p] = {"sha256": sha256(fp), "bytes": fp.stat().st_size,
                         "lines": sum(1 for _ in fp.open(encoding="utf-8"))}  # fmt: skip
    rej_total = collections.Counter()
    for c in rej.values():
        rej_total.update(c)
    tokpath = Path(a.tokenizer)
    return {
        "name": "Bird S 4B, jeu final v2 (phase A)",
        "built": F.now_stamp(),
        "script": "scripts/build_final_v2.py",
        "seed": a.seed,
        "token_method": "tokens réels : chaque exemple (un par tour de la personne, birds.render.expand) rendu avec le "
        "gabarit de conversation de la base (birds/harness/chat_template.jinja) et encodé avec son tokenizer.json "
        "(birds.render.encode, le calcul de jobs/bird_job.py) ; tokens = somme des longueurs des exemples, "
        "label_tokens = tokens appris (réponses de l'assistant)",
        "tokenizer_sha256": sha256(tokpath),
        "chat_template_git_oid": git_oid(ROOT / "birds" / "harness" / "chat_template.jinja"),
        "max_len": a.max_len,
        "short_len": F.SHORT_LEN,
        "training": {
            "sft": {"max_len": a.max_len, "batch_tokens": max(16384, a.max_len), "lora_r": 64, "lora_alpha": 64,
                    "lr": 1e-4, "warmup": 0.03, "epochs": 1},
            "dpo": {"max_len": a.dpo_max_len, "lora_r": 16, "lora_alpha": 32, "lr": 5e-6, "beta": 0.1, "rpo_alpha": 0.2},
        },  # fmt: skip
        "totals": {
            **tot,
            "fr_share": round(tot["fr"] / r, 3),
            "thinking_share": round(tot["thinking"] / r, 3),
            "thinking_token_share": round(tot["thinking_tokens"] / max(tot["tokens"], 1), 3),
            "long_share": round(tot["long"] / r, 3),
            "enterprise_documents_share": round(ent_doc / r, 3),
            "enterprise_documents_share_fr": round(ent_doc_fr / r, 3),
            "enterprise_documents_share_bird_native": round(ent_doc_bird / r, 3),
            "bird_native": bird,
            "bird_native_share": round(bird["records"] / r, 3),
        },
        "targets": {"records": 110000, "tokens": 210e6, "enterprise_documents_share": 0.59, "fr_share_min": 0.45,
                    "thinking_share": 0.33, "blocks": F.BLOCKS},  # fmt: skip
        "blocks": by_block,
        "groups": _by(train_sel, lambda m: m["group"]),
        "sources": _by(train_sel, lambda m: m["source"]),
        "licenses": dict(lic.most_common()),
        "eval": {**_agg(eval_sel), "share": F.EVAL_SHARE, "blocks": _by(eval_sel, lambda m: m["block"])},
        "eval_templates": {**_agg(tmpl_sel), "groups": _by(tmpl_sel, lambda m: m["group"])},
        "selection": {"max_per_phrasing": F.MAX_PER_PHRASING, "max_same_answer": F.MAX_SAME_ANSWER,
                      "same_answer_cap": F.SAME_ANSWER_CAP, "dpo_max_pairs_per_prompt": F.MAX_PAIRS_PER_PROMPT},
        "provenance": provenance(a, {x[3]["source"] for x in train_sel + eval_sel + tmpl_sel}),
        "rejections": {"total": dict(rej_total.most_common()), "by_group": {g: dict(c.most_common())
                                                                          for g, c in sorted(rej.items())}},  # fmt: skip
        "plan": {g: {"block": b, "cap": c, "pool": sum(files[x[0]][0] != "mix_eval" for x in groups.get(g, []))} for g, (b, c) in F.PLAN.items()},
        "excluded": {g: {"reason": why, "lines": len(groups.get(g, []))} for g, why in F.EXCLUDED.items()},
        "not_in_plan": found_out,
        "pool_lines": dict(pool_lines),
        "inputs": {f"{p}:{Path(f).name}" if p != "om" else f"om:{Path(f).parent.name}/{Path(f).name}": file_sig(Path(f))
                   for p, f in files},  # fmt: skip
        "contamination": {"index_files": idx.files, "index_strings": len(idx.exact),
                          "bench": [{"file": Path(b).name, "sha256": sha256(Path(b))} for b in a.bench or []],
                          "refs": [{"file": Path(x).name, "sha256": sha256(Path(x))} for x in a.refs or []]},  # fmt: skip
        "dpo": {"stats": dpo_stats, "rejections": {k: dict(v) for k, v in dpo_rej.items()}},
        "files": files_meta,
        "seconds": round(time.time() - t0),
    }


def _n(x: float) -> str:
    return f"{int(round(x)):,}".replace(",", " ")


def _m(x: float) -> str:
    return f"{x / 1e6:.1f} M".replace(".", ",")


def _p(x: float) -> str:
    return f"{100 * x:.0f} %"


def train_commands(m: dict) -> list[str]:
    tr, dp = m["training"]["sft"], m["training"]["dpo"]
    return [
        "# 1. SFT LoRA, 1 époque ; le banc tourne à la fin et écrit out/bird-s-v2-sft/bench_sft.json",
        f"python jobs/bird_job.py train --data final_v2/sft --out out/bird-s-v2-sft --max-len {tr['max_len']} "
        f"--batch-tokens {tr['batch_tokens']} --grad-accum 4 --lora-r {tr['lora_r']} --lora-alpha {tr['lora_alpha']} "
        f"--lr {tr['lr']:g} --warmup {tr['warmup']} --epochs 1 --bench /bench/bench.jsonl --tag sft",
        "# 2. DPO sur l'adaptateur SFT retenu ; la porte (birds/gate.py) compare au banc SFT, code 3 si elle refuse",
        f"python jobs/bird_dpo.py --sft-adapter out/bird-s-v2-sft/adapter-best --data final_v2/dpo "
        f"--out out/bird-s-v2-dpo --max-len {dp['max_len']} --beta {dp['beta']} --rpo-alpha {dp['rpo_alpha']} "
        f"--lr {dp['lr']:g} --lora-r {dp['lora_r']} --lora-alpha {dp['lora_alpha']} --bench /bench/bench.jsonl "
        "--baseline out/bird-s-v2-sft/bench_sft.json",
    ]


def readme_md(m: dict) -> str:
    t, tg = m["totals"], m["targets"]
    d_tr, d_dev = m["dpo"]["stats"]["pairs_train"], m["dpo"]["stats"]["pairs_dev"]
    et = m["eval_templates"]
    lines = [
        "# Bird S 4B — jeu d'entraînement final v2 (phase A)",
        "",
        f"Construit le {m['built']} par `{m['script']}` (graine {m['seed']}), sans aucune génération : uniquement des "
        "données déjà produites, filtrées et vérifiées. Tous les chiffres ci-dessous sont lus dans `manifest.json`.",
        "",
        "## En bref",
        "",
        f"- **SFT** : {_n(t['records'])} conversations, {_n(t['examples'])} exemples (un par tour de la personne), "
        f"**{_m(t['tokens'])} tokens** par époque, dont {_m(t['label_tokens'])} appris (réponses de Bird).",
        f"- Français : **{_p(t['fr_share'])}** des conversations ; réflexion : {_p(t['thinking_share'])} des "
        f"conversations ({_p(t['thinking_token_share'])} des tokens) ; tranche longue (> {_n(m['short_len'])} tokens, "
        f"≤ {_n(m['max_len'])}) : {_n(t['long'])} conversations ({_p(t['long_share'])}), dont {_n(t['long_padded'])} "
        "longues surtout par leur catalogue d'outils (moins de 5 % de tokens appris).",
        f"- Entreprise et documents : **{_p(t['enterprise_documents_share'])}** des conversations "
        f"({_p(t['enterprise_documents_share_fr'])} en français, {_p(t['enterprise_documents_share_bird_native'])} "
        f"Bird natif) ; couche Bird native (familles procédurales, corporate, professeurs, côtés choisis) : "
        f"{_p(t['bird_native_share'])}.",
        f"- Éval tenue à l'écart (`sft/eval.jsonl`) : {_n(m['eval']['records'])} conversations "
        f"({_m(m['eval']['tokens'])} tokens), {_p(m['eval']['share'])} de chaque famille, jamais vues en train (même "
        "formulation, même premier tour ou même document exclus). Diagnostic à part (`sft/eval_templates.jsonl`) : "
        f"{_n(et['records'])} conversations des familles de gabarits tenues à l'écart de mix_v2 (surtout le routeur).",
        f"- **DPO** : {_n(d_tr.get('pairs', 0))} paires d'entraînement et {_n(d_dev.get('pairs', 0))} de développement "
        f"({_m(d_tr.get('tokens', 0))} tokens, deux côtés) ; aucune invite du dev DPO ni de l'éval SFT dans le train, "
        f"{m['selection']['dpo_max_pairs_per_prompt']} paires au plus par invite.",
        "",
        "Méthode de comptage : " + m["token_method"] + ".",
        "",
        "## Blocs du plan directeur (passe à 100 €)",
        "",
        "| bloc | conversations | cible | tokens | cible | appris | réflexion | FR |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for b, info in tg["blocks"].items():
        d = m["blocks"].get(b, {"records": 0, "tokens": 0, "label_tokens": 0, "thinking": 0, "fr": 0})
        rr = max(d["records"], 1)
        lines.append(f"| {info['label']} | {_n(d['records'])} | {_n(info['records'])} | {_m(d['tokens'])} | "
                     f"{_m(info['tokens'])} | {_m(d['label_tokens'])} | {_p(d['thinking'] / rr)} | {_p(d['fr'] / rr)} |")  # fmt: skip
    lines.append(f"| **Total** | **{_n(t['records'])}** | {_n(tg['records'])} | **{_m(t['tokens'])}** | "
                 f"{_m(tg['tokens'])} | {_m(t['label_tokens'])} | {_p(t['thinking_share'])} | {_p(t['fr_share'])} |")  # fmt: skip
    lines += ["", "## Familles", "", "| famille | bloc | conversations | tokens | appris | FR | réflexion | longues |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]  # fmt: skip
    for g, d in sorted(m["groups"].items(), key=lambda kv: -kv[1]["tokens"]):
        rr = max(d["records"], 1)
        lines.append(f"| `{g}` | {m['plan'][g]['block']} | {_n(d['records'])} | {_m(d['tokens'])} | "
                     f"{_m(d['label_tokens'])} | {_p(d['fr'] / rr)} | {_p(d['thinking'] / rr)} | {_n(d['long'])} |")  # fmt: skip
    sel = m["selection"]
    lines += ["", "## Règles appliquées à chaque conversation", "",
              "1. Un seul format (`birds/schema.py`), chaque appel d'outil valide contre le schéma offert, clés en "
              "trop refusées comme le fait le garde du harnais (`birds/harness/guard.validate_args`).",
              "2. Identité et marque : aucune autre identité de modèle (« As ChatGPT », politiques d'OpenAI prises "
              "à son compte, « Open Assistant », date de coupure annoncée…), aucun nom du modèle de base que la "
              "personne n'a pas écrit, règles de marque de Bird sur ses propres réponses ; un exemple français "
              "réfléchit en français (sinon la trace est retirée, ou l'exemple écarté s'il est Bird natif).",
              f"3. Contamination nulle : porte `contam_gate` ({_n(m['contamination']['index_files'])} fichiers d'éval et "
              f"de banc, {_n(m['contamination']['index_strings'])} chaînes, plus "
              + ", ".join(f"`{b['file']}`" for b in m["contamination"]["bench"])
              + ") et 13-grammes contre les références d'éval des jeux ouverts ("
              + ", ".join(f"`{b['file']}`" for b in m["contamination"]["refs"]) + ").",
              f"4. Encodable : chaque exemple passe `birds.render.encode` avec le vrai tokenizer dans "
              f"{_n(m['max_len'])} tokens ; `jobs/bird_job.py` n'écarte donc rien.",
              f"5. Dédoublonnage sur toutes les sources (premier tour normalisé + empreinte de la réponse) ; une "
              f"formulation {sel['max_per_phrasing']} fois au plus ; une même réponse rédigée {sel['max_same_answer']} "
              "fois au plus par famille (" + ", ".join(f"`{k}` : {v}" for k, v in sel["same_answer_cap"].items()) + ").",
              "6. Qualité : calculs recalculés (sommes et produits entiers faux écartés), articles de loi abrogés "
              "(L441-6 pour les retards de paiement), transfert vers un humain que Bird ne sait pas faire, réponses "
              "d'un ou deux mots de FineWeb2-QA, langue de la réponse, adresses e-mail personnelles remplacées par "
              f"`personneN@example.com` ({_n(t['emails_replaced'])} dans le train).",
              f"7. Familles plafonnées (`birds/synth/final_v2.py`, `PLAN`), tirées avec la graine 0 ; "
              f"{_p(m['eval']['share'])} de chaque famille forment l'éval.",
              "", "## Rejets", "", "| motif | nombre |", "|---|---:|"]  # fmt: skip
    lines += [f"| {k} | {_n(v)} |" for k, v in m["rejections"]["total"].items()]
    lines += ["", "## Sources et licences", "",
              "Chaque ligne porte sa licence (`license`) et sa source (`source`). Attribution due aux auteurs "
              "ci-dessous (CC BY 4.0 et ODC-By l'exigent). « Générateur » : modèle qui a écrit les réponses, selon la "
              "fiche du jeu ; « à vérifier » quand la fiche ne le nomme pas.", "",
              "| source | conversations | dépôt | licence | générateur | attribution |", "|---|---:|---|---|---|---|"]  # fmt: skip
    for src, pv in m["provenance"].items():
        nrec = m["sources"].get(src, {}).get("records", 0)
        gen = pv.get("generator") or "—"
        if not pv.get("verified"):
            gen += " (**à vérifier**)"
        lines.append(f"| `{src}` | {_n(nrec)} | `{pv.get('repo')}` | {pv.get('license')} | {gen} | "
                     f"{pv.get('attribution') or '—'} |")  # fmt: skip
    lines += ["", "Licences des lignes du train : " + ", ".join(f"{k} {_n(v)}" for k, v in m["licenses"].items()) + "."]
    lines += ["", "## Sources écartées", ""] + [f"- `{k}` ({_n(v['lines'])} lignes) : {v['reason']}"
                                                for k, v in m["excluded"].items()]
    lines += ["", "## Lacunes connues (à combler en phase B, avec génération)", "",
              f"- Tokens : {_m(t['tokens'])} pour une cible de {_m(tg['tokens'])} ; les documents restent loin de leur "
              "cible (sources locales courtes ; Luciole_RAG, AgentPublic et les docx/pptx sinabis ne sont pas "
              "convertis), aucune citation [n] dans les documents français.",
              "- Tranche longue : pas de long contexte documentaire, pas de traces natives longues, pas "
              "d'auto-distillation (il faut de l'inférence) ; la plupart des conversations longues le sont par leur "
              "catalogue d'outils.",
              "- Couche Bird native : familles procédurales encore très gabaritées (decks à 4 diapositives, routeur "
              "dont la réponse reprend souvent l'indice du harnais) ; varier les gabarits et ajouter des indices "
              "faux à corriger demande de régénérer ces familles.",
              "- Outils ouverts presque tous en anglais ; catalogue Bird déséquilibré (météo et change très présents, "
              "mémoire et wikipedia rares).",
              "- Qualité du français de certaines sources ouvertes (FineWeb2-QA, aya, smoltalk2 aya) non jugée : le "
              "juge quality_v3 demande de l'inférence ; seuls des filtres mécaniques sont appliqués.",
              "- Contamination : contrôlée contre les bancs présents localement ; persona et les suites finance / "
              "skills de bird-bench ne le sont pas. `mix_v2/eval.jsonl` et `data-v2/existing/eval.jsonl` ne sont plus "
              "des éval propres pour ce jeu (leurs lignes reviennent par data-v2/existing).",
              "- En mode réflexion, le tour appris qui suit un résultat d'outil a souvent une trace vide "
              "(`corp:corporate_mail/chart/sheet`, garde-fous) : le modèle apprend à répondre sans réfléchir après "
              "un outil ; à confirmer contre le comportement du harnais (sinon retirer ces tours de la perte).",
              "", "## Entraîner", "",
              "Mémoire hôte : `jobs/bird_job.py` charge `train.jsonl` puis garde chaque exemple encodé en listes "
              "Python ; prévoir **10 à 12 Go de RAM** sur la machine d'entraînement. Le rang 64 et le taux 1e-4 sont à "
              "confirmer d'abord par un essai de 1 000 exemples (`--max-examples 1000`).", "",
              "```bash", *train_commands(m), "```", "",
              "## Fichiers", "", "| fichier | lignes | octets | SHA-256 |", "|---|---:|---:|---|"]  # fmt: skip
    for p, f in m["files"].items():
        lines.append(f"| `{p}` | {_n(f['lines'])} | {_n(f['bytes'])} | `{f['sha256']}` |")
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scratch", default=".", help="directory holding the inputs (mix_v2/, qa/, data-v2/…)")
    ap.add_argument("--mix-v2")
    ap.add_argument("--qa")
    ap.add_argument("--corporate")
    ap.add_argument("--pref")
    ap.add_argument("--existing")
    ap.add_argument("--open-more")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tokenizer", required=True, help="tokenizer.json of the base model")
    ap.add_argument("--bench", action="append", help="benchmark JSONL whose user turns join the contamination gate")
    ap.add_argument("--refs", action="append", help="eval references ({origin, text} JSONL, .zst allowed)")
    ap.add_argument("--max-len", type=int, default=F.MAX_LEN)
    ap.add_argument("--dpo-max-len", type=int, default=4096)
    ap.add_argument("--margin", type=float, default=1.3, help="candidates checked per family = cap × margin + 100")
    ap.add_argument("--cache", default=None, help="JSONL cache of the per-record checks (re-runs only recompute news)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--manifest-copy", default=None)
    ap.add_argument("--sample", default=None)
    ap.add_argument("--sample-n", type=int, default=30)
    a = ap.parse_args(argv)
    m = build(a)
    print(json.dumps({k: m["totals"][k] for k in ("records", "examples", "tokens", "fr_share", "thinking_share",
                                                    "long_share", "enterprise_documents_share")}))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
