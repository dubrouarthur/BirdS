"""A prompt the harness extends keeps the chat route when the chat route can say the same thing (11/12/2026).

Live on Bird 35B Fast (llama.cpp): « </think> » is a special token the server does not print on /v1/completions,
so a thinking generation on the raw route read as reasoning only and its answer was thrown away. Every agent step
went ``prompt + opener``: a plain ``str``, hence the raw route even with the model set to « chat »."""

from birds.harness.models import BIRD_35B_FAST, Rendered


def _prompt() -> Rendered:
    p = Rendered("<|im_start|>user\nBonjour<|im_end|>\n<|im_start|>assistant\n<think>\n")
    p.chat = {"messages": [{"role": "user", "content": "Bonjour"}], "tools": [], "images": [],
              "kwargs": {"enable_thinking": True, "reasoning_effort": "high", "preserve_thinking": True}}
    return p


def test_an_empty_opener_keeps_the_prompt_and_its_chat_payload():
    p = _prompt()
    out = p + ""
    assert out is p and out.chat["kwargs"]["enable_thinking"] is True


def test_closing_the_reasoning_keeps_the_chat_route_with_reasoning_off():
    p = _prompt()
    out = p + "J'ai assez réfléchi.\n</think>\n\n"
    assert isinstance(out, Rendered) and str(out).endswith("</think>\n\n")
    assert out.chat["kwargs"] == {"enable_thinking": False, "reasoning_effort": "off"}
    assert out.chat["messages"] == p.chat["messages"]
    assert p.chat["kwargs"]["enable_thinking"] is True  # the first prompt is untouched


def test_an_answer_to_continue_or_a_reasoning_opener_goes_the_raw_route():
    p = _prompt()
    for more in ("Méthode :\n1. ", "pensée\n</think>\n\nLe début de la réponse"):
        out = p + more
        assert type(out) is str and getattr(out, "chat", None) is None


def test_a_prompt_without_chat_payload_is_plain_text():
    assert type(Rendered("abc") + "") is str


def test_bird_35b_fast_answers_on_the_chat_route_by_default():
    assert BIRD_35B_FAST.route == "chat"
