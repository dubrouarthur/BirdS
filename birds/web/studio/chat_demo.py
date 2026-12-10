"""The chat's MCP connectors in the demo (no model runs): a scripted turn that uses the person's connectors, said as
such in the answer (docs/MCP.md).

What is real: the connectors sent with the turn, the MCP servers (listed and called through
``chat_connectors.attach``: the egress rules, the sealed secrets, the untrusted-data handling, the readable result
card and the confirmation of a tool that writes are the real ones). What is scripted: the choice a model would make
(the tool by the request's words and verbs, its arguments from the request) and the answer's wording.
"""

from __future__ import annotations

import re
import time

from birds.harness import extras, guard

from . import chat_connectors, demo, mcp

_WRITE = demo._WRITE


def _t(lang: str, fr: str, en: str) -> str:
    return en if lang == "en" else fr


def wants(request, words: str) -> bool:
    """The demo uses the connectors when the request names one of them."""
    conn = getattr(request, "connectors", None)
    if not conn:
        return False
    low = words.lower()
    return any(r["label"].lower() in low for r in conn["items"] if len(r["label"]) >= 3)


def run(drun, request, words: str) -> None:
    from birds.web.backends import step_event

    lang = drun.lang
    payload = request.resume
    must = (str(payload.get("tool") or ""),) if payload is not None else ()
    cr = chat_connectors.for_request(request.connectors, words=words, lang=lang, must=must)
    try:
        drun.ctx.emit(cr.event(request.connectors["storage"]))
        if payload is not None:
            tool = next((t for t in cr.extras if t.name == payload.get("tool")), None)
            args = payload.get("arguments") or {}
            drun.carry_seconds = float(payload.get("elapsed") or 0.0)
            if tool is None or not request.decision:
                drun.ctx.emit(step_event(0, str(payload.get("tool")), args, "denied",
                                         _t(lang, "Refusé par vous", "Denied by you")))  # fmt: skip
                drun.finish(_t(lang, "D'accord, rien n'a été modifié. Dites-moi ce qu'il faut changer.",
                               "Understood, nothing was changed. Tell me what to change."))  # fmt: skip
                return
            return _call(drun, cr, tool, args, lang, index=0)
        if not cr.extras:
            drun.finish(_t(lang, "*Mode démo.* Vos connecteurs ne répondent pas pour le moment : ",
                           "*Demo mode.* Your connectors do not answer right now: ") + ", ".join(cr.unavailable))  # fmt: skip
            return
        writes = [t for t in cr.extras if not t.read_only]
        reads = [t for t in cr.extras if t.read_only]
        ranked = chat_connectors.hint(words, cr.extras, len(cr.extras))
        order = {n: i for i, n in enumerate(ranked)}
        writes.sort(key=lambda t: order.get(t.name, 99))
        reads.sort(key=lambda t: order.get(t.name, 99))
        tool = (writes or reads)[0] if _WRITE.search(words) and writes else (reads or writes)[0]
        args = demo._args_for(tool, re.sub(r"(?i)\b(?:dans|sur|in|on)\s+(?:mon\s+|my\s+)?\w+\s*$", "", words).strip() or words)
        if not tool.read_only:
            index = drun.steps
            drun.ctx.emit(step_event(index, tool.name, args, "running", info={"studio": {"label": tool.label}}))
            token = drun.ctx.sign({"k": "demo", "scenario": "connectors", "tool": tool.name, "arguments": args,
                                   "elapsed": round(time.monotonic() - drun.t0, 2)})  # fmt: skip
            drun.ctx.emit({"type": "confirm", "id": token[-16:], "tool": tool.name, "arguments": args,
                           "label": tool.label, "reason": cr.reason(tool.name, lang), "token": token, "files": []})  # fmt: skip
            return
        _call(drun, cr, tool, args, lang)
    finally:
        cr.close()


def _call(drun, cr, tool, args, lang, index=None) -> None:
    from birds.web.backends import step_event

    index = drun.steps if index is None else index
    drun.steps = max(drun.steps, index + 1)
    info = {"studio": dict(tool.info, label=tool.label, read_only=tool.read_only)}
    drun.ctx.emit(step_event(index, tool.name, args, "running", info=info))
    start = time.monotonic()
    flags, excerpt, preview, text = [], "", "", ""
    try:
        text = guard.defang(guard.redact(str(tool.run(args))))
        if guard.scan_injection(text):
            flags, excerpt = ["possible_injection"], guard.injection_excerpt(text)
        info["studio"]["view"] = extras.result_view(text)
        preview = " ".join(text.split())[:200]
        status = "done"
        summary = _t(lang, "Résultat reçu de {s}", "Result received from {s}").format(s=tool.info.get("server") or "MCP")
    except mcp.McpError as e:
        detail = guard.defang(guard.redact(e.detail or ""))[:300]
        if guard.scan_injection(detail):
            flags, excerpt = ["possible_injection"], guard.injection_excerpt(detail)
        info["studio"]["failed"] = {"code": e.code, "detail": detail}
        status, summary, preview = "error", mcp.message(e.code, lang), detail[:200]
    drun.ctx.emit(step_event(index, tool.name, args, status, summary, time.monotonic() - start, flags,
                             preview, info=info, flagged_excerpt=excerpt))  # fmt: skip
    out = [_t(lang, "*Mode démo : réponse écrite à l'avance, aucun modèle ne tourne ; l'appel au connecteur est réel.*",
              "*Demo mode: a scripted answer, no model is running; the call to the connector is real.*")]  # fmt: skip
    if text:
        quote = "\n".join("> " + ln for ln in text.strip().splitlines()[:12])[:900]
        out.append(_t(lang, f"« {tool.label} » a répondu :", f"« {tool.label} » answered:") + "\n\n" + quote)
    elif status == "error":
        out.append(summary)
    if flags:
        out.append(_t(lang, "Ce résultat contenait une phrase qui donnait des ordres : je l'ai **ignorée**.",
                      "This result held a sentence giving orders: I **ignored** it."))  # fmt: skip
    drun.finish("\n\n".join(out))
