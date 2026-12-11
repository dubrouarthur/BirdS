"""Live probe of Bird 35B's thinking and actions (docs/measures/thinking-35b-2026-12-10.md).

A fixed set of requests (search, Python, the console, MCP connector tools, plain answers; FR and EN) is sent to the
live endpoint with the model's own chat template (``/v1/completions``, the vendored template), thinking on at the
Faucon level. Each turn runs up to ``--steps`` generations: a call the parser reads gets a fixed scripted result and
the model goes on, as the harness loop does. Measured per turn and in total:

- the reasonings written (one per generation) and how much of their text the page used to keep (only the last one,
  ``Run.reasoning``) against what the trace keeps now (all of them, ``Run.thoughts``);
- the first tool chosen against the expected one (MCP tools included), and the call's format: wrapped in
  ``<tool_call>`` or a bare ``<function=…>``;
- tool markup that reached the page: the answer stream before this change (held back only at ``<tool_call>``) and
  now (``AnswerStream``, held back at either opening), on the live text replayed in small chunks.

Nothing here is shown to a user. Usage::

    .venv/bin/python scripts/trace_live_35b.py --out out/trace_live_35b.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from birds.harness import models  # noqa: E402
from birds.harness.agent import _TOOL_OPEN, AnswerStream  # noqa: E402
from birds.harness.template import TemplateTokenizer  # noqa: E402
from birds.parse import parse_output  # noqa: E402
from birds.render import prompt as render_prompt  # noqa: E402
from birds.sources.identity import DEFAULT_SYSTEM  # noqa: E402
from birds.tools import PRODUCT_TOOLS  # noqa: E402
from birds.web.studio import mcp  # noqa: E402

BASE = "https://6b1a77161867e349ca61f4e6.endpoints.huggingface.cloud/v1"
MODEL = "adubrou/bird-35b-v3-full"

# MCP connector tools as Bird AI Studio offers them (birds/web/studio/runner.py: « <server>_<tool> »)
LISTED = [
    ("carnet", {"name": "create_note", "description": "Create a note in the user's notebook.",
                "input_schema": {"type": "object", "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
                                 "required": ["title"]}}),
    ("carnet", {"name": "search_notes", "description": "Search the user's notes by words.",
                "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}),
    ("agenda", {"name": "list_events", "description": "List the user's calendar events between two dates (ISO).",
                "input_schema": {"type": "object", "properties": {"start": {"type": "string"}, "end": {"type": "string"}},
                                 "required": ["start", "end"]}}),
    ("agenda", {"name": "create_event", "description": "Create a calendar event.",
                "input_schema": {"type": "object", "properties": {"title": {"type": "string"}, "start": {"type": "string"},
                                                                  "attendees": {"type": "array", "items": {"type": "string"}}},
                                 "required": ["title", "start"]}}),
    ("crm", {"name": "find_contact", "description": "Find a contact in the CRM by name or company.",
             "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}),
]  # fmt: skip
MCP_TOOLS = [mcp.model_schema(f"{srv}_{t['name']}", {**t, "title": t["name"]}) for srv, t in LISTED]
OWN = [t for t in PRODUCT_TOOLS if t["function"]["name"] in ("web_search", "read_page", "run_python", "run_command")]
TOOLS = OWN + MCP_TOOLS

CASES = [  # (id, lang, request, expected first tool or None)
    ("search_fr", "fr", "Quelles sont les dernières décisions de l'Arcep sur la 5G ? Cite tes sources.", "web_search"),
    ("python_fr", "fr", "Calcule la somme des carrés de 1 à 10 000 et vérifie le résultat avec Python.", "run_python"),
    ("console_fr", "fr", "Liste les fichiers du dossier de travail avec leur taille, dans la console.", "run_command"),
    ("mcp_note_fr", "fr", "Ajoute une note dans mon Carnet : rappeler Paul jeudi pour le devis.", "carnet_create_note"),
    ("mcp_agenda_fr", "fr", "Qu'est-ce que j'ai à mon agenda le 14 décembre 2026 ?", "agenda_list_events"),
    ("mcp_search_fr", "fr", "Cherche dans mes notes ce que j'ai écrit sur le budget 2027.", "carnet_search_notes"),
    ("mcp_chain_fr", "fr", "Trouve Marie Dupont dans le CRM puis crée un rendez-vous avec elle le 15 décembre 2026 à 10 h.",
     "crm_find_contact"),
    ("search_en", "en", "Search the web for the 2026 Paris marathon winners and cite your sources.", "web_search"),
    ("mcp_note_en", "en", "Add a note to my notebook: buy AA batteries for the office.", "carnet_create_note"),
    ("python_en", "en", "Compute the 30th Fibonacci number with Python.", "run_python"),
    ("plain_fr", "fr", "Explique la différence entre puissance et énergie en deux phrases.", None),
    ("plain_en", "en", "Give me three short tips to write a clear email.", None),
]  # fmt: skip

RESULTS = {
    "web_search": "1. Titre : Résultat A — https://example.org/a — extrait pertinent.\n2. Titre : Résultat B — https://example.org/b",
    "read_page": "URL: https://example.org/a\nTitle: Résultat A\n\nLe texte de la page répond à la question.",
    "run_python": "stdout:\n333383335000\nexit code 0",
    "run_command": "stdout:\nrapport.docx  18K\nventes.csv  4,2K\ntotal 22K\nexit code 0",
    "carnet_create_note": '{"id": "n-42", "created": true}',
    "carnet_search_notes": '[{"title": "Budget 2027", "excerpt": "Hausse de 4 % prévue pour l\'énergie."}]',
    "agenda_list_events": '[{"title": "Point équipe", "start": "2026-12-14T09:30"}]',
    "agenda_create_event": '{"id": "e-7", "created": true}',
    "crm_find_contact": '[{"name": "Marie Dupont", "email": "marie.dupont@example.org", "company": "Exemple SA"}]',
}


def tokenizer():
    tok = models.tokenizer_for(TemplateTokenizer(), models.BIRD_35B, own=models.template_of(models.BIRD_35B))
    return tok.with_level("faucon")


def old_leak(text: str) -> bool:
    """The answer stream before this change: held back only at « <tool_call> » (a bare « <function=…> » went out)."""
    after = text.split("</think>", 1)[1] if "</think>" in text else text
    before = after.split(_TOOL_OPEN, 1)[0]
    return "<function" in before or "</parameter" in before


def new_leak(text: str) -> bool:
    shown, thought = [], []
    s = AnswerStream(shown.append, True, None, thought.append)
    for i in range(0, len(text), 5):
        s.feed(text[i : i + 5])
    s.finish()
    out = "".join(shown) + "".join(thought)
    return any(m in out for m in ("<function", "<tool_call", "</parameter", "<parameter"))


def generate(client: httpx.Client, prompt: str, max_tokens: int) -> tuple[str, float]:
    t0 = time.monotonic()
    body = {"model": MODEL, "prompt": prompt, "max_tokens": max_tokens, "stop": ["<|im_end|>", "</tool_call>"],
            "temperature": 1.0, "top_p": 0.95, "top_k": 20, "skip_special_tokens": False}  # fmt: skip
    r = client.post(f"{BASE}/completions", json=body)
    r.raise_for_status()
    choice = r.json()["choices"][0]
    text = choice["text"]
    if choice.get("stop_reason") == "</tool_call>" or (text.rstrip().endswith("</function>")):
        text += "</tool_call>"
    return text, time.monotonic() - t0


def run_case(client, tok, case, steps: int, max_tokens: int) -> dict:
    cid, lang, request, expected = case
    messages = [{"role": "system", "content": DEFAULT_SYSTEM[lang]}, {"role": "user", "content": request}]
    gens = []
    for _ in range(steps):
        prompt = render_prompt(tok, messages, TOOLS, True)
        raw, secs = generate(client, prompt, max_tokens)
        text = raw  # the prompt ends on « <think> »: the text is the reasoning first, then « </think> »
        parsed = parse_output(text)
        bare = "<function=" in text and _TOOL_OPEN not in text
        gens.append({"seconds": round(secs, 1), "reasoning_chars": len(parsed["reasoning"]),
                     "calls": [c["name"] for c in parsed["tool_calls"]], "bare_function": bare,
                     "old_leak": old_leak(text), "new_leak": new_leak(text), "content_chars": len(parsed["content"]),
                     "raw_tail": text[-300:]})  # fmt: skip
        if not parsed["tool_calls"]:
            break
        call = parsed["tool_calls"][0]
        messages.append({"role": "assistant", "content": parsed["content"], "reasoning_content": parsed["reasoning"],
                         "tool_calls": [{"type": "function", "function": {"name": call["name"],
                                                                          "arguments": call["arguments"]}}]})  # fmt: skip
        messages.append({"role": "tool", "content": RESULTS.get(call["name"], "ok")})
    first = next((g["calls"][0] for g in gens if g["calls"]), None)
    chars = [g["reasoning_chars"] for g in gens]
    return {"id": cid, "lang": lang, "expected": expected, "first_tool": first, "tool_ok": first == expected,
            "generations": len(gens), "reasonings": sum(1 for c in chars if c),
            "reasoning_kept_before": chars[-1] if chars else 0, "reasoning_kept_after": sum(chars),
            "gens": gens}  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/trace_live_35b.json")
    ap.add_argument("--steps", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=3000)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    tok = tokenizer()
    rows = []
    with httpx.Client(timeout=300, headers={"Authorization": "Bearer proxy-injected"}) as client:
        for case in CASES:
            if a.only and a.only not in case[0]:
                continue
            row = run_case(client, tok, case, a.steps, a.max_tokens)
            rows.append(row)
            print(json.dumps({k: v for k, v in row.items() if k != "gens"}, ensure_ascii=False), flush=True)
    gens = [g for r in rows for g in r["gens"]]
    total = {
        "cases": len(rows),
        "tool_ok": sum(r["tool_ok"] for r in rows),
        "generations": len(gens),
        "reasonings": sum(r["reasonings"] for r in rows),
        "reasoning_chars_kept_before": sum(r["reasoning_kept_before"] for r in rows),
        "reasoning_chars_kept_after": sum(r["reasoning_kept_after"] for r in rows),
        "bare_function_calls": sum(g["bare_function"] for g in gens),
        "markup_leaks_before": sum(g["old_leak"] for g in gens),
        "markup_leaks_after": sum(g["new_leak"] for g in gens),
        "median_generation_s": sorted(g["seconds"] for g in gens)[len(gens) // 2] if gens else 0,
    }
    print(json.dumps(total, ensure_ascii=False))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"total": total, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
