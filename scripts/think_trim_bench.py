"""Multi-step tool turns near the model's window: what happens to the turn's reasoning (docs/measures/
thinking-kimi-reasoning-trim-2026-12-10.md).

A fixed set of 12 requests (FR/EN), each needing 3 to 6 calls of read-only connector tools whose results are fixed
(``ExtraTool``: a CRM, orders, stock, documents, an agenda, notes; 1 500-3 000 characters each), run through the real
``Agent`` at the Faucon level (reasoning on). Two modes:

- ``--offline``: Bird S 4B as served (its vendored template, ``--max-model-len 8192``, ``max_tokens`` 1 536), the
  model replaced by a scripted one behind a vLLM-like endpoint (``httpx.MockTransport``): it refuses a request whose
  prompt + ``max_tokens`` exceeds 8 192 tokens with vLLM's own message, cuts an output at ``max_tokens`` (« length »),
  writes ~4 200 characters of reasoning per step (Faucon) then the next planned call, or the answer. Tokens are
  counted at 3.4 characters each (the client's estimate starts at 3, then measures).
- ``--live``: Bird 35B Fast (``bird-35b-fast``, llama.cpp, its own template on ``/v1/completions``), behind a
  transport that serves it with a smaller window (``--window``, default 16 384: a Bird local started with
  ``-c 16384``): a prompt longer than the window is refused with llama.cpp's own message (counted with the
  endpoint's ``/tokenize``), an output stops at the window (« length »). The client knows the window as Bird local's
  probe gives it (``context_limit``).

Per turn: stop reason, useful final answer (it names the expected figure), tool steps done / planned, refusals
(the endpoint said the context was full), ``Run.shrunk``, ``Run.think_trimmed`` (when the harness has it),
``Run.think_cut``, prompt tokens per generation, wall time. Nothing here is shown to a user.

Usage::

    .venv/bin/python scripts/think_trim_bench.py --offline --out out/think_trim_offline.json
    .venv/bin/python scripts/think_trim_bench.py --live --out out/think_trim_live.json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from birds.harness import Config, models  # noqa: E402
from birds.harness import agent as A  # noqa: E402
from birds.harness.extras import ExtraTool  # noqa: E402
from birds.harness.llm import CompletionsClient  # noqa: E402
from birds.harness.template import TemplateTokenizer  # noqa: E402

LIVE_BASE = "https://6b1a896bd145e095af096365.endpoints.huggingface.cloud"
LIVE_MODEL = "bird-35b-fast"

# ------------------------------------------------------------------ the tools (fixed results)

CLIENTS = {
    "dupont": ("C-101", "Dupont Énergie SARL", "Lyon"), "martin": ("C-102", "Martin & Fils", "Nantes"),
    "leroy": ("C-103", "Leroy Bâtiment", "Lille"), "moreau": ("C-104", "Moreau Transports", "Bordeaux"),
    "fournier": ("C-105", "Fournier Agri", "Rennes"), "girard": ("C-106", "Girard Santé", "Marseille"),
}  # fmt: skip
ORDERS = {"C-101": [1240, 860, 2310], "C-102": [450, 1900], "C-103": [3200, 780, 640, 1110],
          "C-104": [990, 2050], "C-105": [1500, 1500, 300], "C-106": [4100]}  # fmt: skip
STOCK = {"A-17": 42, "B-08": 0, "C-33": 315, "D-02": 7, "E-91": 128, "F-50": 19}
DOCS = {
    "contrat-2026": "Contrat-cadre de fourniture 2026. Durée : 24 mois. Préavis de résiliation : 90 jours.",
    "politique-voyage": "Politique voyage. Train obligatoire sous 4 h de trajet. Plafond hôtel : 140 € la nuit.",
    "rapport-q3": "Rapport du troisième trimestre. Chiffre d'affaires : 4,8 M€. Marge brute : 31 %.",
    "charte-it": "Charte informatique. Mots de passe de 14 caractères minimum. Double authentification exigée.",
}

FILL_FR = ("Ligne de journal sans rapport avec la demande : synchronisation nocturne terminée, index reconstruit, "
           "aucune anomalie relevée par le contrôle automatique. ")  # fmt: skip


def _pad(text: str, size: int) -> str:
    """A realistic result: the useful lines first, then the rest of what the server returns (logs, metadata)."""
    out = text
    while len(out) < size:
        out += "\n" + FILL_FR
    return out[:size]


def _norm(v) -> str:
    return re.sub(r"[^a-z0-9-]", "", str(v or "").lower().split()[0] if str(v or "").split() else "")


def crm_find(args: dict) -> str:
    key = _norm(args.get("name"))
    hit = next((c for k, c in CLIENTS.items() if k in key or key in k), None)
    if hit is None:
        return json.dumps({"results": []})
    cid, name, city = hit
    return _pad(json.dumps({"results": [{"id": cid, "name": name, "city": city, "segment": "PME",
                                         "since": "2019-03-01"}]}, ensure_ascii=False), 1500)  # fmt: skip


def crm_orders(args: dict) -> str:
    cid = str(args.get("customer_id") or "").strip().upper()
    rows = ORDERS.get(cid)
    if rows is None:
        return json.dumps({"error": f"unknown customer {cid}"})
    body = json.dumps({"customer_id": cid, "orders": [{"n": i + 1, "amount_eur": a} for i, a in enumerate(rows)],
                       "total_eur": sum(rows)})  # fmt: skip
    return _pad(body, 2000)


def stock_lookup(args: dict) -> str:
    sku = str(args.get("sku") or "").strip().upper()
    if sku not in STOCK:
        return json.dumps({"error": f"unknown sku {sku}"})
    return _pad(json.dumps({"sku": sku, "on_hand": STOCK[sku], "warehouse": "Vénissieux"}, ensure_ascii=False), 1500)


def docs_read(args: dict) -> str:
    doc = str(args.get("doc_id") or "").strip().lower()
    if doc not in DOCS:
        return json.dumps({"error": f"unknown document {doc}", "available": sorted(DOCS)})
    return _pad(DOCS[doc], 3000)


def agenda_list(args: dict) -> str:
    day = str(args.get("date") or "")[:10]
    events = {"2026-12-14": ["09:30 Point équipe", "14:00 Revue budget"], "2026-12-15": ["10:00 Client Dupont"],
              "2026-12-16": ["11:00 Comité de direction", "16:30 Formation sécurité"]}.get(day, [])  # fmt: skip
    return _pad(json.dumps({"date": day, "events": events}, ensure_ascii=False), 1500)


def notes_search(args: dict) -> str:
    q = str(args.get("query") or "").lower()
    hits = [n for n in ("Budget 2027 : +4 % sur l'énergie.", "Salon de Lyon : stand B12.", "Recrutement : 2 postes.")
            if any(w in n.lower() for w in q.split())]  # fmt: skip
    return _pad(json.dumps({"query": q, "notes": hits}, ensure_ascii=False), 1500)


def _schema(name: str, desc: str, props: dict) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": d} for k, d in props.items()},
        "required": list(props)}}}  # fmt: skip


TOOLS = [
    ("crm_find_contact", "Find a customer in the CRM by name; returns its id (C-…).", {"name": "customer name"}, crm_find),
    ("crm_list_orders", "List a customer's orders and their total, by customer id (C-…).",
     {"customer_id": "customer id"}, crm_orders),
    ("stock_lookup", "Units on hand for one product reference (SKU).", {"sku": "product reference"}, stock_lookup),
    ("docs_read", "Read one internal document by its id.", {"doc_id": "document id"}, docs_read),
    ("agenda_list_events", "The user's calendar events of one day.", {"date": "day, YYYY-MM-DD"}, agenda_list),
    ("notes_search", "Search the user's notes by words.", {"query": "words"}, notes_search),
]  # fmt: skip


def extras() -> list[ExtraTool]:
    return [ExtraTool(name=n, schema=_schema(n, d, p), run=f, read_only=True, label=n, origin="mcp:Bench")
            for n, d, p, f in TOOLS]  # fmt: skip


# ------------------------------------------------------------------ the requests (each needs 3+ calls)

# (id, lang, request, planned calls [(tool, args)], what a useful final answer contains)
CASES = [
    ("orders3_fr", "fr", "Trouve Dupont, Martin et Leroy dans le CRM puis donne le total des commandes de chacun.",
     [("crm_find_contact", {"name": "Dupont"}), ("crm_list_orders", {"customer_id": "C-101"}),
      ("crm_find_contact", {"name": "Martin"}), ("crm_list_orders", {"customer_id": "C-102"}),
      ("crm_find_contact", {"name": "Leroy"}), ("crm_list_orders", {"customer_id": "C-103"})], "5730"),
    ("stock4_fr", "fr", "Vérifie le stock des références A-17, B-08, C-33 et D-02 et dis-moi lesquelles sont à "
     "commander (moins de 20 unités).",
     [("stock_lookup", {"sku": "A-17"}), ("stock_lookup", {"sku": "B-08"}), ("stock_lookup", {"sku": "C-33"}),
      ("stock_lookup", {"sku": "D-02"})], "D-02"),
    ("docs3_fr", "fr", "Lis le contrat-2026, la politique-voyage et le rapport-q3 et résume la règle clé de chacun.",
     [("docs_read", {"doc_id": "contrat-2026"}), ("docs_read", {"doc_id": "politique-voyage"}),
      ("docs_read", {"doc_id": "rapport-q3"})], "90"),
    ("agenda3_fr", "fr", "Qu'est-ce que j'ai à l'agenda les 14, 15 et 16 décembre 2026 ? Compte les rendez-vous.",
     [("agenda_list_events", {"date": "2026-12-14"}), ("agenda_list_events", {"date": "2026-12-15"}),
      ("agenda_list_events", {"date": "2026-12-16"})], "5"),
    ("mix4_fr", "fr", "Trouve Moreau dans le CRM, donne le total de ses commandes, puis vérifie le stock de E-91 et "
     "cherche dans mes notes ce que j'ai écrit sur le budget.",
     [("crm_find_contact", {"name": "Moreau"}), ("crm_list_orders", {"customer_id": "C-104"}),
      ("stock_lookup", {"sku": "E-91"}), ("notes_search", {"query": "budget"})], "3040"),
    ("orders4_fr", "fr", "Compare le total des commandes de Fournier et de Girard (cherche-les d'abord dans le CRM).",
     [("crm_find_contact", {"name": "Fournier"}), ("crm_list_orders", {"customer_id": "C-105"}),
      ("crm_find_contact", {"name": "Girard"}), ("crm_list_orders", {"customer_id": "C-106"})], "4100"),
    ("orders3_en", "en", "Look up Dupont, Moreau and Girard in the CRM, then give each one's order total.",
     [("crm_find_contact", {"name": "Dupont"}), ("crm_list_orders", {"customer_id": "C-101"}),
      ("crm_find_contact", {"name": "Moreau"}), ("crm_list_orders", {"customer_id": "C-104"}),
      ("crm_find_contact", {"name": "Girard"}), ("crm_list_orders", {"customer_id": "C-106"})], "4410"),
    ("stock5_en", "en", "Check stock for SKUs A-17, C-33, D-02, E-91 and F-50 and list the ones under 20 units.",
     [("stock_lookup", {"sku": "A-17"}), ("stock_lookup", {"sku": "C-33"}), ("stock_lookup", {"sku": "D-02"}),
      ("stock_lookup", {"sku": "E-91"}), ("stock_lookup", {"sku": "F-50"})], "F-50"),
    ("docs3_en", "en", "Read charte-it, politique-voyage and contrat-2026 and give me the one number that matters in each.",
     [("docs_read", {"doc_id": "charte-it"}), ("docs_read", {"doc_id": "politique-voyage"}),
      ("docs_read", {"doc_id": "contrat-2026"})], "14"),
    ("mix3_en", "en", "Find Leroy in the CRM, total their orders, and check what's on my calendar on 2026-12-15.",
     [("crm_find_contact", {"name": "Leroy"}), ("crm_list_orders", {"customer_id": "C-103"}),
      ("agenda_list_events", {"date": "2026-12-15"})], "5730"),
    ("notes3_fr", "fr", "Cherche dans mes notes « budget », « salon » et « recrutement » et fais une synthèse.",
     [("notes_search", {"query": "budget"}), ("notes_search", {"query": "salon"}),
      ("notes_search", {"query": "recrutement"})], "B12"),
    ("mix5_fr", "fr", "Lis le rapport-q3, trouve Martin et Fournier dans le CRM avec leurs totaux de commandes.",
     [("docs_read", {"doc_id": "rapport-q3"}), ("crm_find_contact", {"name": "Martin"}),
      ("crm_list_orders", {"customer_id": "C-102"}), ("crm_find_contact", {"name": "Fournier"}),
      ("crm_list_orders", {"customer_id": "C-105"})], "3300"),
]  # fmt: skip

# ------------------------------------------------------------------ offline: Bird S 4B, scripted, vLLM-like

CPT = 3.4  # characters per token of the scripted endpoint
WINDOW_4B = 8192
REASON_FR = ("Je reprends ce que demande la personne et ce que j'ai déjà obtenu. Il faut vérifier chaque élément, "
             "garder les chiffres exacts des résultats d'outils, ne rien inventer, et choisir l'appel suivant. ")
REASON_EN = ("I go back over what the person asked and what I already have. Each item must be checked, the exact "
             "figures of the tool results kept, nothing invented, and the next call chosen. ")


def _call(name: str, args: dict) -> str:
    body = "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in args.items())
    return f"<tool_call>\n<function={name}>\n{body}</function>\n</tool_call>"


class Scripted:
    """The scripted 4B behind a vLLM-like endpoint: one per turn (its plan)."""

    def __init__(self, case, reason_chars: int = 4200):
        self.case, self.reason_chars = case, reason_chars
        self.refusals, self.prompt_tokens, self.lengths = 0, [], 0

    def step(self, prompt: str) -> int:
        last_user = prompt.rfind(self.case[2][:40])
        return prompt[last_user:].count("<tool_response>") if last_user >= 0 else 0

    def output(self, prompt: str) -> str:
        _, lang, _, plan, key = self.case
        k = self.step(prompt)
        tail = _call(*plan[k]) if k < len(plan) else (
            f"Voici le résultat vérifié : {key}." if lang == "fr" else f"Here is the checked result: {key}.")
        lead = prompt.rstrip().endswith("</think>")  # budget forcing: the reasoning was closed by the harness
        if lead:
            return tail
        base = REASON_FR if lang == "fr" else REASON_EN
        reason = (f"Étape {k + 1}. " if lang == "fr" else f"Step {k + 1}. ") + base * 60
        return reason[: self.reason_chars] + "</think>\n\n" + tail

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prompt, max_tokens = body["prompt"], int(body["max_tokens"])
        n_in = math.ceil(len(prompt) / CPT)
        if n_in + max_tokens > WINDOW_4B:
            self.refusals += 1
            msg = (f"This model's maximum context length is {WINDOW_4B} tokens. However, you requested "
                   f"{n_in + max_tokens} tokens ({n_in} in the messages, {max_tokens} in the completion). "
                   "Please reduce the length of the messages or completion.")  # fmt: skip
            return httpx.Response(400, json={"object": "error", "message": msg, "type": "BadRequestError",
                                             "code": 400})  # fmt: skip
        self.prompt_tokens.append(n_in)
        text = self.output(prompt)
        n_out = math.ceil(len(text) / CPT)
        finish = "stop"
        if n_out > max_tokens:
            text, n_out, finish = text[: int(max_tokens * CPT)], max_tokens, "length"
            self.lengths += 1
        return httpx.Response(200, json={"choices": [{"text": text, "finish_reason": finish, "index": 0}],
                                         "usage": {"prompt_tokens": n_in, "completion_tokens": n_out}})  # fmt: skip


def _config(tmp: Path, extra: dict) -> Config:
    fields = set(Config.__dataclass_fields__)
    return Config(workspace=tmp, audit_file=None, **{k: v for k, v in extra.items() if k in fields})


def run_offline(case) -> dict:
    sc = Scripted(case)
    llm = CompletionsClient("http://bench.invalid/v1", "bird", stream=False, transport=httpx.MockTransport(sc.handler),
                            sleep=lambda s: None)  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        cfg = _config(Path(tmp), {"max_tokens": 1536, "context_tokens": WINDOW_4B, "max_steps": 10,
                                  "timeout_s": 600.0})  # fmt: skip
        ag = A.Agent(llm, TemplateTokenizer(), cfg, extras=extras())
        t0 = time.monotonic()
        error = None
        try:
            run = ag.run(case[2], thinking=True, lang=case[1], reflexion="faucon")
        except Exception as e:  # noqa: BLE001 - measured: an error card for the person
            run, error = None, f"{type(e).__name__}: {getattr(e, 'kind', '')}"
        secs = time.monotonic() - t0
    return _row(case, run, error, secs, sc.refusals, sc.prompt_tokens, sc.lengths)


# ------------------------------------------------------------------ live: Bird 35B Fast with a smaller window


class SmallWindow(httpx.BaseTransport):
    """The live endpoint, served as if started with ``-c window`` (llama.cpp): longer prompts refused with its own
    message, outputs stopped at the window."""

    def __init__(self, window: int):
        self.window = window
        self.refusals, self.prompt_tokens, self.lengths = 0, [], 0
        self.client = httpx.Client(timeout=120, headers={"Authorization": "Bearer proxy-injected"})  # via the proxy

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/completions"):
            body = json.loads(request.content)
            r = self.client.post(f"{LIVE_BASE}/tokenize", json={"content": body.get("prompt", "")})
            n_in = len(r.json().get("tokens") or [])
            if n_in > self.window:
                self.refusals += 1
                return httpx.Response(400, json={"error": {
                    "code": 400, "type": "exceed_context_size_error", "n_prompt_tokens": n_in, "n_ctx": self.window,
                    "message": f"request ({n_in} tokens) exceeds the available context size ({self.window} tokens), "
                               "try increasing it"}})  # fmt: skip
            self.prompt_tokens.append(n_in)
            if int(body.get("max_tokens") or 0) > self.window - n_in:
                body["max_tokens"] = self.window - n_in
                self.lengths += 1
            r = self.client.post(str(request.url), json=body, timeout=600)
            return httpx.Response(r.status_code, headers={"content-type": r.headers.get("content-type", "")},
                                  content=r.content)  # fmt: skip
        r = self.client.send(httpx.Request(request.method, str(request.url)))
        return httpx.Response(r.status_code, headers={"content-type": r.headers.get("content-type", "")},
                              content=r.content)


def run_live(case, window: int) -> dict:
    m = models.BIRD_35B_FAST
    tr = SmallWindow(window)
    llm = CompletionsClient(f"{LIVE_BASE}/v1", LIVE_MODEL, "proxy-injected", stream=False, transport=tr, timeout=600)
    llm.model_spec, llm.route = m, "raw"
    llm.context_limit = window  # what Bird local's probe reads (capacity.read_context: llama.cpp n_ctx)
    tok = models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))
    with tempfile.TemporaryDirectory() as tmp:
        cfg = _config(Path(tmp), {**m.config(), "context_tokens": window, "timeout_s": 900.0})
        ag = A.Agent(llm, tok, cfg, extras=extras())
        t0 = time.monotonic()
        error = None
        try:
            run = ag.run(case[2], thinking=True, lang=case[1], reflexion="faucon")
        except Exception as e:  # noqa: BLE001 - measured
            run, error = None, f"{type(e).__name__}: {getattr(e, 'kind', '')} {str(e)[:120]}"
        secs = time.monotonic() - t0
    return _row(case, run, error, secs, tr.refusals, tr.prompt_tokens, tr.lengths)


# ------------------------------------------------------------------ rows and totals


def _row(case, run, error, secs, refusals, prompt_tokens, lengths) -> dict:
    cid, _, _, plan, key = case
    done = len(run.steps) if run is not None else 0
    answer = (run.answer if run is not None else "") or ""
    return {
        "id": cid, "planned": len(plan), "steps": done, "stop_reason": run.stop_reason if run else "error",
        "error": error, "useful": bool(run is not None and key in answer.replace(" ", "").replace(" ", "")),
        "refusals": refusals, "shrunk": run.shrunk if run else 0,
        "think_trimmed": getattr(run, "think_trimmed", 0) if run else 0, "think_cut": bool(run and run.think_cut),
        "length_cuts": lengths, "generations": len(prompt_tokens), "prompt_tokens": prompt_tokens,
        "seconds": round(secs, 1), "answer": answer[:240],
    }  # fmt: skip


def totals(rows: list[dict]) -> dict:
    pts = [p for r in rows for p in r["prompt_tokens"]]
    return {
        "turns": len(rows),
        "useful_answers": sum(r["useful"] for r in rows),
        "all_steps_done": sum(r["steps"] >= r["planned"] for r in rows),
        "steps_done": sum(min(r["steps"], r["planned"]) for r in rows),
        "steps_planned": sum(r["planned"] for r in rows),
        "stop_reasons": {k: sum(r["stop_reason"] == k for r in rows) for k in sorted({r["stop_reason"] for r in rows})},
        "errors": sum(bool(r["error"]) for r in rows),
        "context_refusals": sum(r["refusals"] for r in rows),
        "turns_with_refusal": sum(r["refusals"] > 0 for r in rows),
        "shrunk": sum(r["shrunk"] for r in rows),
        "think_trimmed": sum(r["think_trimmed"] for r in rows),
        "think_cut_turns": sum(r["think_cut"] for r in rows),
        "length_cuts": sum(r["length_cuts"] for r in rows),
        "generations": sum(r["generations"] for r in rows),
        "prompt_tokens_mean": round(statistics.mean(pts)) if pts else 0,
        "prompt_tokens_max": max(pts) if pts else 0,
        "seconds_median": statistics.median(r["seconds"] for r in rows) if rows else 0,
        "seconds_total": round(sum(r["seconds"] for r in rows), 1),
    }  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--offline", action="store_true")
    g.add_argument("--live", action="store_true")
    ap.add_argument("--window", type=int, default=16384)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    rows = []
    for case in CASES:
        if a.only and a.only not in case[0]:
            continue
        row = run_offline(case) if a.offline else run_live(case, a.window)
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k not in ("prompt_tokens", "answer")}, ensure_ascii=False),
              flush=True)  # fmt: skip
    total = totals(rows)
    print(json.dumps(total, ensure_ascii=False))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps({"total": total, "rows": rows}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
