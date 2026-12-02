"""What a Bird AI Studio agent adds to one turn's prompt (docs/STUDIO.md, « Taille du prompt »).

Renders the real prompt (Bird's chat template, the vendored one unless --tokenizer names a real one) of an ordinary
turn, then of the same turn with an agent: instructions, one skill loaded among three, 2 then 8 MCP tools (the fake
« Carnet » server's tools, repeated). Prints characters, and tokens (exact with a real tokenizer, else chars / 3.5).

    .venv/bin/python scripts/studio_prompt_size.py [--tokenizer PATH_OR_ID]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

from fake_mcp import TOOLS  # noqa: E402

from birds.harness.extras import ExtraTool  # noqa: E402
from birds.harness.template import TemplateTokenizer  # noqa: E402
from birds.render import prompt as render_prompt  # noqa: E402
from birds.sources.identity import DEFAULT_SYSTEM  # noqa: E402
from birds.tools import PRODUCT_TOOLS  # noqa: E402
from birds.web.studio import mcp, runner, skills  # noqa: E402

INSTRUCTIONS = (
    "Tu aides l'équipe à préparer ses réunions et à en garder la trace. Réponds en puces courtes, en français, "
    "avec les décisions d'abord. Cite toujours la note du carnet utilisée (titre). Si une information manque, dis-le "
    "et propose la question à poser. Ne promets jamais d'envoyer un mail : prépare un brouillon. Tutoiement interdit."
)
SKILL_BODY = "\n".join(f"{i}. Étape {i} : vérifier les décisions, les responsables, les échéances et les risques." for i in range(1, 40))


def make_skill(name: str, desc: str) -> dict:
    return {"id": f"skill-{name}", **skills.parse(f"---\nname: {name}\ndescription: {desc}\n---\n{SKILL_BODY}")}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tokenizer", default=None)
    args = p.parse_args()
    if args.tokenizer:
        from transformers import AutoTokenizer

        tok = AutoTokenizer.from_pretrained(args.tokenizer)

        def count(text: str) -> int:
            return len(tok(text, add_special_tokens=False)["input_ids"])
    else:
        tok = TemplateTokenizer()

        def count(text: str) -> int:
            return round(len(text) / 3.5)

    user = {"role": "user", "content": "Que dit le carnet sur le budget 2027 ?"}
    base_system = DEFAULT_SYSTEM["fr"]
    trained = [t for t in PRODUCT_TOOLS if t["function"]["name"] in ("web_search", "read_page", "read_file", "make_chart")]
    base = render_prompt(tok, [{"role": "system", "content": base_system}, user], trained, False)
    lib = [make_skill("compte-rendu", "Rédige un compte rendu de réunion structuré : décisions, actions, responsables."),
           make_skill("ordre-du-jour", "Prépare l'ordre du jour d'une réunion à partir des notes."),
           make_skill("relance", "Rédige une relance courtoise pour une action en retard.")]  # fmt: skip
    rows = [("tour ordinaire (4 outils de Bird)", len(base), count(base))]
    for n_tools in (0, 2, 8):
        listed = [mcp.normalize_tool({**t, "name": f"{t['name']}_{i}"}) for i in range(4) for t in TOOLS][:n_tools]
        extras = [ExtraTool(f"carnet_{t['name']}", mcp.model_schema(f"carnet_{t['name']}", t), lambda a: "") for t in listed]
        st = runner.StudioRun(agent={"id": "agent-000001", "name": "Assistant réunions", "instructions": INSTRUCTIONS,
                                     "tools": [], "color": "cobalt"}, skills=lib, extras=extras)  # fmt: skip
        st.chosen = ["compte-rendu"]
        text = render_prompt(tok, [{"role": "system", "content": st.system(base_system, "fr")}, user],
                             trained + [t.schema for t in extras], False)  # fmt: skip
        rows.append((f"agent : consignes + 1 compétence chargée sur 3 + {n_tools} outils MCP", len(text), count(text)))
    st.chosen = [s["name"] for s in lib]  # without progressive disclosure: every body in every turn
    every = render_prompt(tok, [{"role": "system", "content": st.system(base_system, "fr")}, user],
                          trained + [t.schema for t in extras], False)  # fmt: skip
    rows.append(("sans divulgation progressive : les 3 compétences + 8 outils MCP", len(every), count(every)))
    pick = runner.PICK_SYSTEM["fr"] + runner.skill_index(lib)
    rows.append(("appel de choix des compétences (index seul)", len(pick) + len(user["content"]), count(pick + user["content"])))
    kind = "tokens (tokenizer réel)" if args.tokenizer else "tokens (estimés, caractères / 3,5)"
    print(f"{'prompt':62} {'caractères':>10} {kind:>26}")
    for name, chars, toks in rows:
        print(f"{name:62} {chars:>10} {toks:>26}")
    print(json.dumps({"base_tokens": rows[0][2], "agent_tokens": {r[0]: r[2] for r in rows[1:]}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
