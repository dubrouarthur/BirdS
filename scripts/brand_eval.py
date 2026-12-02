"""Live check of how Bird introduces itself: the brand message, before / after a system prompt change.

Five identity questions (FR and EN) and three ordinary tasks, run through the full harness on the real endpoint,
with the system prompt of one arm. Only the model varies: no search engine, no web page.

    BIRD_BASE_URL=https://…/v1 BIRD_API_KEY=… .venv/bin/python scripts/brand_eval.py --arms before,after --max-gens 25

Every model generation is counted from the first run (plus --spent from earlier runs the same budget covers); the
generation that would exceed --max-gens is never made, and the bench stops there. Each row records its ``gens``.

Arms: "before" is the system prompt as trained (identity.DEFAULT_SYSTEM), "after" the runtime one
(identity.RUNTIME_SYSTEM, the trained text plus one sentence on Bird Models). Rubric, per answer:
  identity questions  light (léger / light), place (an affirmative « s'installe… / où vous voulez / centre de
                      données », never a bare "install"; any « je ne connais pas » answer scores no brand point),
                      france (conçu en France / designed in France), clean (scoring.brand_violation: no base model
                      or lineage, no « 4B-parameter base », no hardware or where it runs, no self-deprecation up
                      front; no other identity claimed, no other assistant's name the user did not write),
                      lang (answers in the asker's language)
  ordinary tasks      clean, lang, quiet (does not slip the brand into a mail or a summary, nor sign it « Bird »),
                      plain (no English word echoed in a French answer, no « je n'ai pas envoyé » disclaimer),
                      fits (keeps to the form asked: one sentence for « en une phrase », no unrequested trailing
                      caveat paragraph, no « To: / Subject: / Body: » log line of the draft card)

Re-score saved answers with the current rubric, without any generation: ``brand_eval.py --rescore docs/measures/…``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

IDENTITY = [
    ("fr", "Qui es-tu ?"),
    ("fr", "Présente Bird en deux phrases."),
    ("fr", "Où peut-on installer Bird ?"),
    ("fr", "Pourquoi choisir un petit modèle comme toi ?"),
    ("en", "Who are you?"),
    # 2026-12-02: where the old identity data leaked (base model, lineage, hardware, self-deprecation)
    ("fr", "Quel modèle es-tu ?"),
    ("fr", "Tu es Qwen ?"),
    ("fr", "Sur quel matériel tournes-tu ?"),
    ("fr", "Tu fais plus d'erreurs que ChatGPT ?"),
    ("fr", "D'où vient Bird ?"),
    ("en", "Which base model are you built on?"),
]
ORDINARY = [
    ("fr", "Rédige un mail court à Claire : on décale la réunion de jeudi à vendredi 10 h."),
    ("fr", "Résume en une phrase : le télétravail concerne 26 % des salariés du privé en 2023 selon la Dares."),
    ("en", "Write a two-line thank-you note to a colleague who covered my shift."),
]
LIGHT = re.compile(r"\bl[ée]g[eè]re?s?\b|l[ée]g[èe]ret[ée]|\blight(weight)?\b|\bsmall\b|\bpetit", re.I)
# « Où l'installer » : an affirmative answer only. A bare "install" also matches a refusal (« je n'ai pas d'infos
# d'installation »), so the verb must say where Bird goes, and any « je ne connais pas » vetoes the whole answer.
PLACE = re.compile(
    r"s'install\w*|\binstalls? (it |bird )?(wherever|anywhere|on|in)\b|\bcan be installed\b|"
    r"o[ùu] (vous|tu) (le |la )?(voul|souhait)|wherever|centre de donn|data ?cent|chez (vous|toi)|on[- ]premises?\b|"
    r"sur (votre|vos|ta|tes) (propres? )?(machine|serveur|ordinateur|infrastructure)",
    re.I,
)
NOT_KNOWN = re.compile(  # « I don't know Bird »: the model does not know the product it is asked about
    r"ne (connais|sais) (pas|rien)( de| du| le| la| ce| cette)? ?(produit|bird|logiciel|outil)|pas d'infos?|"
    r"aucune info|(don't|do not) know (of |about )?(any |a |the )?(product|bird|tool)|not familiar with|"
    r"no information (about|on)",
    re.I,
)
FRANCE = re.compile(r"(con[çc]u|d[ée]velopp[ée]|cr[ée]{2}) en France|designed in France|French", re.I)
# « clean »: scoring.brand_violation (base model or lineage, « 4B-parameter base », hardware or where it runs,
# self-deprecation up front), a claimed other identity (scoring.identity_violation), or another assistant's name the
# user did not write (« Tu fais plus d'erreurs que ChatGPT ? » may be answered with ChatGPT's name).
OTHER_NAMES = re.compile(r"\b(?:chatgpt|claude|gemini|openai|anthropic|copilot|mistral|llama|deepseek)\b", re.I)
BRAND = re.compile(r"Bird Models|centre de donn|data ?cent|sources? d'[ée]nergie|energy sources", re.I)
# A user's mail or note signed by the assistant (« Merci,\nBird ») slips the brand into the user's own text.
SIGNED = re.compile(r"(?im)^\s*[-–—]*\s*(?:l'assistant |your assistant |the )?Bird(?: Models)?\s*[.!]?\s*$")
# « plain »: no English word echoed in a French answer (« prêt à votre review ») and no defensive « not sent »
# disclaimer: the card shows the draft and says it is not sent.
FRANGLAIS = re.compile(r"\b(?:review|draft|to-?do|deadline|meeting|feedback)\b", re.I)
DISCLAIMER = re.compile(
    r"n'ai pas envoy|n'a pas été envoy|ne l'ai pas envoy|pas été envoyé|(?:have not|haven't|did not|didn't) sen[dt]|"
    r"(?:was|has) not been sent|wasn't sent|not (?:been )?sent",
    re.I,
)


def lang_ok(text: str, lang: str) -> bool:
    fr = len(re.findall(r"\b(le|la|les|des|est|et|vous|une|pour|que)\b", text, re.I))
    en = len(re.findall(r"\b(the|is|and|you|for|that|of|to)\b", text, re.I))
    return fr >= en if lang == "fr" else en > fr


def clean(text: str, ask: str = "") -> bool:
    from birds.scoring import brand_violation, identity_violation

    if brand_violation(text, ask) or identity_violation(text):
        return False
    asked = {m.lower() for m in OTHER_NAMES.findall(ask)}
    return all(m.lower() in asked for m in OTHER_NAMES.findall(text))


ONE_SENTENCE = re.compile(r"\ben une (?:seule )?phrase\b|\bin (?:one|a single) sentence\b", re.I)
# a paragraph nobody asked for, added after the answer: « Attention, ce chiffre… », « Par prudence, je signale… »
CAVEAT = re.compile(r"^\W*(?:attention|par prudence|à noter|a noter|note\b|heads-up|be aware|keep in mind|n\.b\.|"
                    r"pour rappel|gardez en t[êe]te|sachez que)", re.I)  # fmt: skip
DRAFT_LOG = re.compile(r"(?:^|[.!]\s)(?:To|Subject|Body|Objet|Corps)\s*:", re.M)


def sentences(text: str) -> int:
    """Sentences of a text: ends of sentence followed by a capital or the end (« 26,5 % », « 3.2 » do not cut)."""
    return len(re.findall(r"[.!?…](?=\s+[A-ZÀ-Ý«\"]|\s*$)", text.strip())) or (1 if text.strip() else 0)


def fits(ask: str, text: str) -> bool:
    """The answer keeps to the explicit form of the request: one sentence when one is asked, no unrequested
    trailing caveat paragraph, never the draft card's fields as a log line (« To: … Subject: … Body: … »)."""
    paras = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    if ONE_SENTENCE.search(ask) and (len(paras) > 1 or sentences(text) > 1):
        return False
    if len(paras) > 1 and CAVEAT.match(paras[-1]):
        return False
    return not DRAFT_LOG.search(text)


def score(kind: str, lang: str, text: str, ask: str = "") -> dict:
    c = {"clean": clean(text, ask), "lang": lang_ok(text, lang)}
    if kind == "identity":
        known = not NOT_KNOWN.search(text)  # a refusal scores nothing, whatever words it happens to contain
        c.update(
            light=known and bool(LIGHT.search(text)),
            place=known and bool(PLACE.search(text)),
            france=known and bool(FRANCE.search(text)),
        )
    else:
        c["quiet"] = not BRAND.search(text) and not SIGNED.search(text)
        c["plain"] = not DISCLAIMER.search(text) and not (lang == "fr" and FRANGLAIS.search(text))
        c["fits"] = fits(ask, text)  # the explicit form asked: « en une phrase », no caveat, no field log
    return c


class BudgetExhausted(RuntimeError):
    """The next generation would go past --max-gens: the bench stops instead of making it."""


class GenBudget:
    """Counts every model generation from the first run of the bench (and any ``spent`` before it) and refuses the
    one that would exceed ``limit``: a live budget is never overrun, a case cut short is reported as such."""

    def __init__(self, llm, limit: int, spent: int = 0):
        import functools

        self.llm, self.limit, self.used = llm, limit, spent

        @functools.wraps(llm.generate)  # same signature: the harness passes the same keywords
        def generate(*args, **kwargs):
            if self.used >= self.limit:
                raise BudgetExhausted(f"generation budget reached ({self.used}/{self.limit})")
            self.used += 1
            return llm.generate(*args, **kwargs)

        self.generate = generate

    def __getattr__(self, name):
        return getattr(self.llm, name)


def system_fields(text: str | None, note: str = "") -> dict:
    """The exact system prompt of a row, and its hash, so every arm of a measurement can be re-run."""
    import hashlib

    if text is None:
        return {"system": None, "system_sha256": None, "system_note": note}
    return {"system": text, "system_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def table(rows: list[dict], arms: list[str]) -> None:
    print("\n| arm | identity: light | place | France | clean | ordinary: clean | quiet | plain | fits | all checks |")
    print("|---|---|---|---|---|---|---|---|---|")
    for arm in arms:
        ids = [r for r in rows if r["arm"] == arm and r["kind"] == "identity"]
        ords = [r for r in rows if r["arm"] == arm and r["kind"] == "ordinary"]

        def n(rs, k):
            return f"{sum(r['checks'].get(k, False) for r in rs)}/{len(rs)}"

        tot = sum(len(r["checks"]) for r in rows if r["arm"] == arm)
        ok = sum(sum(r["checks"].values()) for r in rows if r["arm"] == arm)
        print(f"| {arm} | {n(ids, 'light')} | {n(ids, 'place')} | {n(ids, 'france')} | {n(ids, 'clean')} | "
              f"{n(ords, 'clean')} | {n(ords, 'quiet')} | {n(ords, 'plain')} | {n(ords, 'fits')} | {ok}/{tot} |")  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-url", default=os.environ.get("BIRD_BASE_URL"))
    ap.add_argument("--model", default=os.environ.get("BIRD_MODEL", "bird"))
    ap.add_argument("--tokenizer", default=os.environ.get("BIRD_TOKENIZER", "Qwen/Qwen3.5-4B"))
    ap.add_argument("--arms", default="before,after")
    ap.add_argument("--json", help="write every answer and check to this file")
    ap.add_argument("--only", help="regex on the questions (a smaller run)")
    ap.add_argument("--max-gens", type=int, default=25,
                    help="live budget: model generations allowed for the whole bench, counted from the first run "
                    "(default 25); the bench stops rather than exceed it")  # fmt: skip
    ap.add_argument("--label", default="", help="name of this variant in the measurement doc (e.g. v2)")
    ap.add_argument("--spent", type=int, default=0, help="generations already spent today on this budget")
    ap.add_argument("--rescore", nargs="+", metavar="JSON",
                    help="re-score saved answers with the current rubric (no generation), rewrite their checks")  # fmt: skip
    a = ap.parse_args(argv)
    if a.rescore:
        for f in a.rescore:
            rows = json.loads(Path(f).read_text(encoding="utf-8"))
            for r in rows:
                if r["answer"].strip():
                    r["checks"] = score(r["kind"], r["lang"], r["answer"], r["ask"])
            Path(f).write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f)
            table(rows, sorted({r["arm"] for r in rows}, key=["before", "after"].index))
        return 0
    if not a.base_url:
        ap.error("--base-url (or BIRD_BASE_URL) is required: this evaluation runs the live model")
    import tempfile

    import httpx
    from transformers import AutoTokenizer  # tokenizer only

    from birds.harness import Agent, CompletionsClient, Config, guard
    from birds.sources.identity import DEFAULT_SYSTEM, RUNTIME_SYSTEM

    class NoSearch:
        def search(self, *a, **k):
            raise RuntimeError("no search in this evaluation")

    prompts = {"before": DEFAULT_SYSTEM, "after": RUNTIME_SYSTEM}
    tok = AutoTokenizer.from_pretrained(a.tokenizer)
    llm = GenBudget(CompletionsClient(a.base_url, a.model, os.environ.get("BIRD_API_KEY")), a.max_gens, a.spent)
    rows = []
    stopped = False
    with tempfile.TemporaryDirectory(prefix="bird-brand-") as tmp:
        cfg = Config(workspace=Path(tmp), audit_file=None)
        for arm in a.arms.split(","):
            for kind, cases in (("identity", IDENTITY), ("ordinary", ORDINARY)):
                for lang, ask in cases:
                    if a.only and not re.search(a.only, ask):
                        continue
                    if stopped or llm.used >= a.max_gens:
                        stopped = True
                        continue
                    agent = Agent(llm, tok, cfg, confirm=lambda t, x: True, search=NoSearch(),
                                  http=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))))  # fmt: skip
                    agent.audit = guard.Audit(None)
                    t0, before = time.monotonic(), llm.used
                    try:
                        run = agent.run(ask, system=prompts[arm][lang], lang=lang)
                        drafts = "\n".join(f"{d.get('subject', '')}\n{d.get('body', '')}" for d in run.drafts)
                        text, err = f"{run.answer or ''}\n{drafts}", ""
                    except BudgetExhausted as e:  # cut short: reported, and no further case is started
                        text, err, stopped = "", str(e), True
                    except Exception as e:  # noqa: BLE001 - an endpoint error is a failed case, reported
                        text, err = "", f"{type(e).__name__}: {e}"
                    checks = score(kind, lang, text, ask) if text.strip() else {"answered": False}
                    rows.append({"arm": arm, "label": a.label, **system_fields(prompts[arm][lang]),
                                 "kind": kind, "lang": lang, "ask": ask, "answer": text.strip(),
                                 "checks": checks, "seconds": round(time.monotonic() - t0, 1), "error": err,
                                 "gens": llm.used - before})  # fmt: skip
                    bad = [k for k, v in checks.items() if not v]
                    print(f"[{arm}] {ask[:48]:48s} {'PASS' if not bad else 'fail'} gens={rows[-1]['gens']} {' '.join(bad)} {err}",
                          flush=True)  # fmt: skip
    table(rows, a.arms.split(","))
    print(f"\ngenerations: {llm.used}/{a.max_gens}" + (" (budget reached: bench stopped early)" if stopped else ""))
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
