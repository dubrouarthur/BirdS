"""A chat-only provider needs roles on every continuation. No account, real network or billable call."""

from __future__ import annotations

import json
import time

import httpx
import pytest

from birds.canvas import code
from birds.harness import Agent, Config, models
from birds.harness.agent import Run
from birds.harness.factory import ExplicitClient, FactoryClient
from birds.harness.template import TemplateTokenizer

HTML = (
    '```html index.html\n<!doctype html><html><head><link rel="stylesheet" href="style.css"></head>'
    "<body>Chambord</body></html>\n```"
)
CSS = "```css style.css\nh1 { color: "
END = "navy; }\n```"


def _agent(tmp_path, key, outputs):
    calls = []

    def respond(request):
        assert request.url.path == "/v1/chat/completions"
        calls.append(json.loads(request.content))
        content, reason = outputs[len(calls) - 1]
        message = {"role": "assistant", "content": content, "reasoning_content": "private-provider"}
        return httpx.Response(
            200,
            json={
                "choices": [{"message": message, "finish_reason": reason}],
                "usage": {"prompt_tokens": 84, "completion_tokens": 17},
            },
        )

    kwargs = {"transport": httpx.MockTransport(respond), "stream": False}
    llm = (
        ExplicitClient(key, "synthetic", **kwargs)
        if key in models.EXPLICIT_KEYS
        else FactoryClient("synthetic", **kwargs)
    )
    spec = llm.model_spec
    tok = models.tokenizer_for(TemplateTokenizer(), spec, own=models.template_of(spec))
    cfg = Config(workspace=tmp_path, sampling_task="code", free_code=True, max_tokens=spec.max_tokens)
    cfg.canvas_kind, cfg.canvas_mode = "code", "create"
    return Agent(llm, tok, cfg), calls


def _continue(agent, seconds=90, html=HTML):
    history = [
        {"role": "system", "content": "private-system"},
        {"role": "user", "content": "Crée un site sur Chambord."},
        {
            "role": "assistant",
            "content": "",
            "reasoning_content": "private-history",
            "tool_calls": [{"name": "read_file", "arguments": {"path": "brief.txt"}}],
        },
        {"role": "tool", "content": "brief-note"},
    ]
    run = Run(lang="fr")
    parsed = {"content": html, "reasoning": "private-thought"}
    out = {"text": html, "finish_reason": "length"}
    result, last, n = agent._continue_cut(history, agent.tools, parsed, out, run, time.monotonic() + seconds)
    assert len(history) == 4
    return result["content"], last["finish_reason"], n, run


@pytest.mark.parametrize("key", sorted(models.EXTERNAL_KEYS))
def test_chat_only_continues_across_files_and_inside_css_with_roles(tmp_path, key):
    agent, calls = _agent(tmp_path, key, [(CSS, "length"), (END, "stop")])
    result, finish, n, run = _continue(agent)
    assert n == len(calls) == 2 and finish == "stop"
    for i, body in enumerate(calls):
        assert body["max_tokens"] <= models.REGISTRY[key].max_tokens
        assert "tools" not in body and "prompt" not in body
        rows = body["messages"]
        assert [r["role"] for r in rows] == ["system", "user", "assistant", "tool", "assistant", "user"]
        assert "private-system" in rows[0]["content"]
        assert rows[2]["tool_calls"][0]["id"] == rows[3]["tool_call_id"]
        assert rows[3]["content"] == "brief-note"
        assert rows[4]["content"] == (HTML + "\n" + CSS if i else HTML)
        assert "private-" not in json.dumps(rows[1:]) and "brief-note" not in rows[-1]["content"]
    assert result == HTML + "\n" + CSS + END
    assert [f["name"] for f in code.parse_files(result)["files"]] == ["index.html", "style.css"]
    assert [row["completion_tokens"] for row in run.usage] == [17, 17]


def test_chat_only_no_time_no_billable_call(tmp_path):
    agent, calls = _agent(tmp_path, models.BIRD_35B_FACTORY.key, [])
    result, finish, n, run = _continue(agent, seconds=5)
    assert not calls and not run.usage and not n
    assert result == HTML and finish == "length"


@pytest.mark.parametrize("html", [HTML.removesuffix("\n```"), HTML.splitlines()[1]])
def test_chat_css_reply_does_not_displace_unfenced_or_not_yet_closed_html(tmp_path, html):
    agent, calls = _agent(tmp_path, models.BIRD_35B_FACTORY.key, [(CSS + END, "stop")])
    result, finish, n, run = _continue(agent, html=html)
    assert n == len(calls) == 1 and finish == "stop"
    assert {f["name"]: f["text"] for f in code.parse_files(result)["files"]} == {
        "index.html": HTML.splitlines()[1],
        "style.css": "h1 { color: navy; }",
    }


@pytest.mark.parametrize("tag,name,stub,body", [
    ('<script src=" app.js?v=3 "></script>', "app.js", "\ufeff// TODO\n/* missing */", "const ready = 1"),
    ('<script type="module" src="steps.mjs"></script>', "steps.mjs", "// TODO", "\u2028export const n = 1"),
    ('<link rel="stylesheet" href="style.css">', "style.css", "/* theme */", "body {color: navy}"),
])
def test_placeholder_asset_is_incomplete_even_with_a_csp(tag, name, stub, body):
    csp = '<meta http-equiv="Content-Security-Policy" content="default-src \'self\'">'
    html = HTML.replace('<link rel="stylesheet" href="style.css">', csp + tag)
    asset = "css" if name.endswith(".css") else "js"
    part = f"{html}\n```{asset} {name}\n{stub}"
    assert not Agent._page_complete(html)
    assert not Agent._page_complete(part + "\n```")
    assert Agent._page_complete(part + "\n" + body + "\n```")
