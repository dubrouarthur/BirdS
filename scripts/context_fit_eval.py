"""Offline context fit for Bird 35B Fast (default), Full, or both with the same input and token budget.

Replays the long-conversation set (evals/compaction/long_chats.json, 8 conversations) turn by turn, each turn as the
newest, through the real path of the agent's first step: ``prepare_turn`` (history window), the model's own template
with the full tool catalogue (``birds.render.prompt``), then ``CompletionsClient.generate`` against a fake server
that counts the prompt with the model's tokenizer and refuses, as vLLM does, any request whose prompt plus
``max_tokens`` passes the simulated context. This measures prompt sizes, not inference speed or answer quality.

Two sets: the 8 conversations as recorded (about 8 300 tokens each), and the same 8 « allongées » (each followed by
the 22 ordinary turns of the 7 others: 178 turns, about 60 000 tokens), so that the history passes the served context.

Arms (one client per arm, shared by the 8 conversations, as one server process shares it):
  before  the profile's history budget (48 000 tokens), the context learnt from refusals only
  after   ``models_web.build_extra`` with the profile's context: budget fitted, context known from the start

Also scored: the context meter's estimate (``history_tokens_est``, what the page shows) against the history's tokens
counted by the tokenizer (the rendered prompt minus the same prompt without history).

  .venv/bin/python scripts/context_fit_eval.py [--context 32768] [--tokenizer path/tokenizer.json] [--json out.json]
  .venv/bin/python scripts/context_fit_eval.py --profile both --context 160000 --arms after --every 40

Needs the ``tokenizers`` package and the model's tokenizer.json (the Hugging Face cache by default). Offline: no
endpoint is called.
"""

from __future__ import annotations

import argparse
import glob
import json
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from birds.harness import Agent, Config, llm, models  # noqa: E402
from birds.render import prompt as render_prompt  # noqa: E402
from birds.web import models_web  # noqa: E402
from birds.web.backends import prepare_turn  # noqa: E402
from birds.web.server import harness_config  # noqa: E402
from birds.web.settings import Settings  # noqa: E402

SET = ROOT / "evals" / "compaction" / "long_chats.json"
TOKENIZER = "~/.cache/huggingface/hub/models--Qwen--Qwen4-35B-A3B/snapshots/*/tokenizer-compat/tokenizer.json"
STOP = ["<|im_end|>"]
PROFILES = {"fast": models.BIRD_35B_FAST, "full": models.BIRD_35B}


def conversations(extended: bool) -> list[dict]:
    cases = json.loads(SET.read_text(encoding="utf-8"))["cases"]
    out = []
    for c in cases:
        turns = list(c["turns"])
        if extended:  # the ordinary turns of the 7 others (their facts, turns 1-2, are left out)
            turns += [t for o in cases if o is not c for t in o["turns"][2:]]
        out.append({"id": c["id"], "lang": c["lang"], "turns": turns, "probes": [p["q"] for p in c["probes"]]})
    return out


class Fake:
    """A server serving ``context`` tokens: vLLM's refusal when prompt + max_tokens passes it."""

    def __init__(self, tok, context: int):
        self.tok, self.context = tok, context
        self.requests = self.refused = 0
        self.granted: list[int] = []
        self.prompt_tokens: list[int] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        n = len(self.tok.encode(body["prompt"]).ids)
        want = int(body["max_tokens"])
        self.requests += 1
        if n + want > self.context:
            self.refused += 1
            msg = (f"'max_tokens' or 'max_completion_tokens' is too large: {want}. This model's maximum context length "
                   f"is {self.context} tokens and your request has {n} input tokens ({want} > {self.context} - {n}).")
            return httpx.Response(400, json={"error": {"message": msg, "code": 400}})
        self.granted.append(want)
        self.prompt_tokens.append(n)
        return httpx.Response(200, json={"choices": [{"text": "D'accord.", "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": n, "completion_tokens": 3}})  # fmt: skip


def backend(context: int | None, profile: str = "fast"):
    """Build the real profile with a synthetic environment, never the operator's endpoint or credentials."""
    spec = PROFILES[profile]
    env = {"BIRD_BASE_URL": "https://default.invalid", spec.env_base: "https://model.invalid"}
    if context is not None:
        env[spec.env_context] = str(context)
    return models_web.build_extra(Settings.from_env(env), harness_config, lambda s: None)[spec.key]


def run_arm(name: str, b, fake: Fake, convs: list[dict], tok, every: int, cpt: float | None = None) -> dict:
    spec = models.REGISTRY[b.model_key]
    client = llm.CompletionsClient("http://fake/v1", b.model, transport=httpx.MockTransport(fake), stream=False)
    client.model_spec = spec
    for attr in ("context_limit", "chars_per_token"):
        if getattr(b.llm, attr, None):
            setattr(client, attr, getattr(b.llm, attr))
    if cpt:
        client.chars_per_token = cpt
    agent = Agent(client, b.tok, Config(workspace=Path(tempfile.gettempdir()), audit_file=None, **b.config))
    max_tokens = int(b.config.get("max_tokens") or spec.max_tokens)
    full = retries = turns = 0
    meter: list[tuple[int, int]] = []
    by_lang: dict[str, list[float]] = {}
    prompt_err: list[float] = []
    peak = 0
    for c in convs:
        msgs: list[dict] = []
        asks = [t["user"] for t in c["turns"]] + c["probes"][:1]
        for k, ask in enumerate(asks):
            history = [m for t in c["turns"][:k] for m in ({"role": "user", "content": t["user"]},
                                                           {"role": "assistant", "content": t["assistant"]})]  # fmt: skip
            msgs = [*history, {"role": "user", "content": ask}]
            if k % every and k != len(asks) - 1:
                continue
            system, kept, user, stats = prepare_turn(msgs, c["lang"], c["lang"], [], [], b.history_tokens,
                                                     b.msg_cap_tokens)  # fmt: skip
            prompt = render_prompt(b.tok, [{"role": "system", "content": system}, *kept,
                                           {"role": "user", "content": user}], agent.tools, True)  # fmt: skip
            bare = render_prompt(b.tok, [{"role": "system", "content": system},
                                         {"role": "user", "content": user}], agent.tools, True)  # fmt: skip
            n_prompt = len(tok.encode(str(prompt)).ids)
            real = n_prompt - len(tok.encode(str(bare)).ids)
            if stats["history_tokens_est"] >= 500 and real > 0:
                meter.append((stats["history_tokens_est"], real))
                by_lang.setdefault(c["lang"], []).append((stats["history_tokens_est"] - real) / real)
            peak = max(peak, n_prompt)
            # the client's own estimate of the whole prompt (what it clamps max_tokens with)
            prompt_err.append((len(str(prompt)) / (getattr(client, "chars_per_token", None) or 3) - n_prompt) / n_prompt)
            before = fake.refused
            turns += 1
            try:
                client.generate(str(prompt), max_tokens, STOP)
            except llm.EndpointError as e:
                if e.kind != "context_full":
                    raise
                full += 1
            retries += fake.refused - before
    errs = [abs(e - r) / r for e, r in meter if r]
    return {"arm": name, "model": spec.key, "served_context": fake.context, "max_tokens": max_tokens,
            "history_tokens": b.history_tokens, "msg_cap": b.msg_cap_tokens,
            "context_limit": getattr(client, "context_limit", None), "turns": turns, "requests": fake.requests,
            "refused": fake.refused, "context_full": full, "retried_turns_refusals": retries,
            "granted_min": min(fake.granted) if fake.granted else None,
            "granted_median": int(statistics.median(fake.granted)) if fake.granted else None,
            "granted_full": sum(1 for g in fake.granted if g >= max_tokens), "answered": len(fake.granted),
            "peak_prompt_tokens": peak,
            "meter_n": len(errs), "meter_within_10": sum(1 for e in errs if e <= 0.10),
            "meter_mean_err": round(statistics.mean(errs), 4) if errs else None,
            "meter_max_err": round(max(errs), 4) if errs else None,
            "meter_bias": round(statistics.mean([(e - r) / r for e, r in meter if r]), 4) if meter else None,
            "meter_bias_by_lang": {k: round(statistics.mean(v), 4) for k, v in sorted(by_lang.items())},
            "prompt_est_bias": round(statistics.mean(prompt_err), 4) if prompt_err else None}  # fmt: skip


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", choices=(*PROFILES, "both"), default="fast",
                    help="Bird 35B Fast (default), Full, or both on the same conversations")
    ap.add_argument("--context", type=int, default=32768)
    ap.add_argument("--tokenizer", default=TOKENIZER)
    ap.add_argument("--every", type=int, default=1, help="replay one turn in N (the last always)")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--arms", default="before,after", help="before, after, after3 (after, 3 characters per token)")
    ap.add_argument("--sets", default="as-is,long", help="as-is, long")
    a = ap.parse_args(argv)
    if a.context < 1024 or a.every < 1:
        ap.error("--context must be at least 1024 and --every must be positive")
    try:
        import tokenizers
    except ImportError:
        print("needs the `tokenizers` package (pip install tokenizers)", file=sys.stderr)
        return 2
    paths = glob.glob(str(Path(a.tokenizer).expanduser()))
    if not paths:
        print(f"tokenizer not found: {a.tokenizer}", file=sys.stderr)
        return 2
    tok = tokenizers.Tokenizer.from_file(sorted(paths)[0])
    profiles = list(PROFILES) if a.profile == "both" else [a.profile]
    out = []
    for extended in [x == "long" for x in a.sets.split(",")]:
        convs = conversations(extended)
        for name in a.arms.split(","):
            for profile in profiles:
                # Do not let a previous profile's refusals or learned context influence the next profile.
                b = backend(None if name == "before" else a.context, profile)
                r = run_arm(name, b, Fake(tok, a.context), convs, tok, a.every, cpt=3 if name == "after3" else None)
                r["profile"] = profile
                r["set"] = "allongées" if extended else "telles quelles"
                r["system_tokens_est"] = getattr(b, "system_tokens", None)
                out.append(r)
                print(json.dumps(r, ensure_ascii=False))
    if a.json:
        a.json.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
