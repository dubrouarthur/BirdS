"""Bird AI Studio in the demo (no model runs): a scripted turn of a Studio agent, said as such in the answer.

What is real: the agent's validated payload, the skill index and SKILL.md bodies, the MCP server (listed and
called for real through ``runner.attach``, so the egress rules, the sealed token, the untrusted-data wrapping and
the confirmation of write tools are the real ones). What is scripted: the choices a model would make (the skill by
the word-overlap hint, the tool by the request's verbs, its arguments from the request) and the answer's wording.
"""

from __future__ import annotations

import re
import time

from birds.harness import extras, guard

from . import mcp, runner

_WRITE = re.compile(r"\b(?:cr[ée]e|cr[ée]er|ajoute|ajouter|enregistre|note|add|create|save|write)\b", re.I)


def _t(lang: str, fr: str, en: str) -> str:
    return en if lang == "en" else fr


def _args_for(tool, words: str) -> dict:
    """The demo's arguments: the request's words in the first required text field (a model would write them)."""
    props = tool.parameters.get("properties") or {}
    required = tool.parameters.get("required") or list(props)
    out = {}
    for key in required:
        spec = props.get(key) or {}
        if spec.get("type", "string") == "string":
            out[key] = " ".join(words.split())[:200] if not out else (words.split() or ["Bird"])[0][:60]
    return out


def run(drun, request) -> None:
    """``drun`` is the demo's _DemoRun (backends.py): its step, finish and sign helpers."""
    from birds.web.backends import own_words, step_event

    lang = drun.lang
    st = runner.for_request(request.studio)
    drun.lead = 0  # Studio has already shown its agent and tool activity. Stream the answer immediately.
    try:
        if request.resume is not None:
            return _resume(drun, request, st, lang)
        last = next((m["content"] for m in reversed(request.messages) if m["role"] == "user"), "")
        words = own_words(last)
        st.library = getattr(request, "knowledge", None)
        st.chosen = runner._hint(words, st.skills)
        st.pick = {"source": "demo"}
        drun.ctx.emit(st.event())
        from birds.web import knowledge_demo

        if knowledge_demo.match(request, words):  # the agent's sources (or a « # » base): the real search, cited
            return knowledge_demo.run(drun, words)
        tool = None
        if st.extras:
            drun.pause(0.1)  # let the tester see the tool selection
            writes = [t for t in st.extras if not t.read_only]
            reads = [t for t in st.extras if t.read_only]
            tool = (writes or reads)[0] if _WRITE.search(words) and writes else (reads or writes)[0]
        lines = []
        if st.chosen:
            lines.append(_t(lang, "Compétence appliquée : **{s}**.", "Skill applied: **{s}**.").format(
                s=", ".join(st.chosen)))
        if tool is None:
            drun.finish(_answer(lang, st, lines, words, None, ""))
            return
        args = _args_for(tool, words)
        if not tool.read_only:
            index = drun.steps
            drun.ctx.emit(step_event(index, tool.name, args, "running", info={"studio": {"label": tool.label}}))
            token = drun.ctx.sign({"k": "demo", "scenario": "studio", "tool": tool.name, "arguments": args,
                                   "elapsed": round(time.monotonic() - drun.t0, 2), "chosen": st.chosen})  # fmt: skip
            drun.ctx.emit({"type": "confirm", "id": token[-16:], "tool": tool.name, "arguments": args,
                           "label": tool.label, "reason": st.reason(tool.name, lang), "token": token,
                           "files": []})  # fmt: skip
            return
        _call(drun, st, tool, args, lang, lines, words)
    finally:
        st.close()


def _call(drun, st, tool, args, lang, lines, words, index=None) -> None:
    from birds.web.backends import step_event

    index = drun.steps if index is None else index
    drun.steps = max(drun.steps, index + 1)
    # the step's card, as the harness fills it (birds/harness/extras.py): who answered, with which tool, and a
    # readable view of the result (never the raw text a server returned)
    info = {"studio": dict(tool.info, label=tool.label, read_only=tool.read_only)}
    drun.ctx.emit(step_event(index, tool.name, args, "running", info=info))
    start = time.monotonic()
    flags, excerpt, preview = [], "", ""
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
        text, status, summary, preview = "", "error", mcp.message(e.code, lang), detail[:200]
    drun.ctx.emit(step_event(index, tool.name, args, status, summary, time.monotonic() - start, flags,
                             preview, info=info, flagged_excerpt=excerpt))  # fmt: skip
    drun.finish(_answer(lang, st, lines, words, tool, text, flagged=bool(flags)))


def _resume(drun, request, st, lang) -> None:
    from birds.web.backends import step_event

    payload = request.resume
    st.chosen = [c for c in payload.get("chosen") or [] if isinstance(c, str)]
    drun.ctx.emit(st.event())
    drun.carry_seconds = float(payload.get("elapsed") or 0.0)
    tool = next((t for t in st.extras if t.name == payload.get("tool")), None)
    args = payload.get("arguments") or {}
    if tool is None or not request.decision:
        drun.ctx.emit(step_event(0, str(payload.get("tool")), args, "denied", _t(lang, "Refusé par vous", "Denied by you")))
        drun.finish(_t(lang, "D'accord, rien n'a été modifié sur le serveur. Dites-moi ce qu'il faut changer.",
                       "Understood, nothing was changed on the server. Tell me what to change."))  # fmt: skip
        return
    _call(drun, st, tool, args, lang, [], "", index=0)


def _answer(lang, st, lines, words, tool, text, flagged=False) -> str:
    name = st.agent["name"]
    out = [_t(lang, f"*Mode démo : réponse écrite à l'avance pour l'agent {name}, aucun modèle ne tourne.*",
              f"*Demo mode: a scripted answer for the agent {name}, no model is running.*")]  # fmt: skip
    out += lines
    if tool is not None:
        if text:
            quote = "\n".join("> " + ln for ln in text.strip().splitlines()[:12])[:900]
            out.append(_t(lang, f"« {tool.label} » a répondu :", f"« {tool.label} » answered:") + "\n\n" + quote)
        if flagged:
            out.append(_t(lang, "Ce résultat contenait une phrase qui donnait des ordres : je l'ai **ignorée**.",
                          "This result held a sentence giving orders: I **ignored** it."))  # fmt: skip
    elif st.agent["instructions"]:
        out.append(_t(lang, "Avec un modèle, je suivrais les consignes de l'agent pour répondre à : ",
                      "With a model, I would follow the agent's instructions to answer: ") + f"« {words[:160]} »")  # fmt: skip
    if st.unavailable:
        out.append(_t(lang, "Serveur indisponible pour ce tour : ", "Server unavailable for this turn: ")
                   + ", ".join(st.unavailable))  # fmt: skip
    return "\n\n".join(out)
