"""Free creation in the code canvas (docs/CANVAS.md § 20): Bird 35B writes its own pages (template « none », no
kit.css), a page with its own design is run as written even when a template was offered, its budgets fit a 600-1200
line page, « Ce qu'il y a dedans » is read from the files, and the preview frame runs Bird's own three.js."""

from __future__ import annotations

from pathlib import Path

from birds.canvas import codeinside, codekit, turn
from birds.harness import models
from birds.harness.config import Config

FIX = Path(__file__).parent / "fixtures" / "creative"

OWN = """<!doctype html><html><head><style>
html, body { margin: 0; height: 100%; background: #000; color: #fff; font: 14px system-ui; }
canvas { display: block; width: 100vw; height: 100vh; } .hud { position: fixed; top: 8px; left: 8px; }
</style></head><body><canvas id="c"></canvas><div class="hud">Score 0</div>
<script>const g = document.getElementById("c").getContext("2d");
function f(){ requestAnimationFrame(f); } addEventListener("keydown", () => {}); f();</script></body></html>"""

KIT_PAGE = """<!doctype html><html><head><link rel="stylesheet" href="style.css"></head><body>
<header class="site-head"><div class="wrap">Bird</div></header><main class="wrap"><section class="hero">
<div class="card">Un</div><a class="btn">Go</a></section></main></body></html>"""


def files(html: str, *more: dict) -> list[dict]:
    return [{"name": "index.html", "lang": "html", "text": html}, *more]


def cfg_of(key: str) -> Config:
    return Config(workspace=Path("."), **models.spec(key).config())


# ---------------------------------------------------------------- the profiles


def test_bird_35b_may_create_freely_with_room_for_a_long_page():
    big = cfg_of("bird-35b")
    small = cfg_of("bird-s-4b")
    assert big.free_code and not small.free_code
    assert big.code_tokens == 16384 and big.code_patch_tokens == 16384
    # the 4B keeps the budgets it was measured with
    assert (small.code_tokens, small.code_patch_tokens) == (3200, 6000)


def test_answer_budget_follows_the_model():
    new_page = turn.Plan(mode="create", kind="code", aid="a")
    assert turn.answer_tokens(new_page, cfg_of("bird-35b")) == 16384
    assert turn.answer_tokens(new_page, cfg_of("bird-s-4b")) == turn.answer_tokens(new_page)
    kit = turn.Plan(mode="create", kind="code", aid="a", kit={"template": "none", "free": True})
    assert turn.answer_tokens(kit, cfg_of("bird-35b")) == 16384
    assert turn.answer_tokens(kit, cfg_of("bird-s-4b")) == turn.CODE_MAX_TOKENS


def test_a_patch_turn_shows_what_the_answer_could_rewrite():
    from birds.canvas import code as codefiles

    assert turn.files_budget_for(cfg_of("bird-s-4b")) == max(codefiles.PROMPT_BUDGET, int(6000 * 3.2))
    assert turn.files_budget_for(cfg_of("bird-35b")) == int(16384 * 3.2)
    assert turn.files_budget_for(None) == codefiles.PROMPT_BUDGET


# ---------------------------------------------------------------- the kit: a help, never a cage


def test_own_design_is_told_from_a_kit_page():
    assert codekit.own_design(files(OWN))
    assert not codekit.own_design(files(KIT_PAGE, {"name": "style.css", "lang": "css", "text": ".x{color:red}"}))
    # the kit's variables or a link to kit.css: the page leans on the kit
    assert not codekit.own_design(files(OWN.replace("#000", "var(--bg)")))
    assert not codekit.own_design(files(OWN.replace("<style>", '<link rel="stylesheet" href="kit.css"><style>')))
    # no styles of its own: the kit dresses it
    assert not codekit.own_design(files("<!doctype html><html><body><h1>Bonjour</h1></body></html>"))
    assert not codekit.own_design([{"name": "main.py", "lang": "python", "text": "print(1)"}])


def _create(kit: dict | None):
    p = turn.Plan(mode="create", kind="code", aid="a", kit=kit)
    return turn.compute_for(p, "un jeu", "fr")


def _answer(html: str) -> str:
    return f"```html index.html\n{html}\n```"


def names(doc: dict) -> list[str]:
    return [f["name"] for f in doc["code"]["files"]]


def test_a_free_page_is_run_as_written():
    doc = _create({"template": "none", "free": True, "open": True})(_answer(OWN))
    assert names(doc) == ["index.html"]
    assert "kit.css" not in doc["code"]["files"][0]["text"]


def test_an_own_design_keeps_no_kit_even_when_a_template_was_offered():
    doc = _create({"template": "landing", "open": True})(_answer(OWN))
    assert names(doc) == ["index.html"]
    assert "kit.css" not in doc["code"]["files"][0]["text"]
    # a page that uses the kit's classes gets it, as before
    doc = _create({"template": "landing", "open": True})(_answer(KIT_PAGE))
    assert "kit.css" in names(doc)


def test_the_small_models_template_path_is_unchanged():
    # no « open » (Bird S 4B): the kit is linked whatever the page brings, exactly as measured
    doc = _create({"template": "landing"})(_answer(OWN))
    assert "kit.css" in names(doc)
    assert 'href="kit.css"' in doc["code"]["files"][0]["text"]


def test_free_context_names_the_offline_libraries_and_no_kit():
    text = codekit.context({"template": "none", "free": True}, "fr")
    assert "Création libre" in text and "three.js" in text and "aucune feuille de style imposée" in text and "kit.css" not in text
    assert "[Kit de Bird]" not in text
    en = codekit.context({"template": "none", "free": True}, "en")
    assert "Free creation" in en and "three.js" in en
    assert codekit.is_free({"template": "none", "free": True})
    assert not codekit.is_free({"template": "none"})
    assert not codekit.is_free({"template": "landing", "free": True})


# ---------------------------------------------------------------- « Ce qu'il y a dedans »


def test_inside_line_reads_the_files():
    html = (FIX / "snow-game.html").read_text(encoding="utf-8")
    f = codeinside.facts(files(html))
    assert f["three"] and "OrbitControls" in f["addons"] and f["loop"]
    assert "keys" in f["controls"]
    line = codeinside.line(files(html), "fr")
    assert line.startswith("Ce qu'il y a dedans : index.html (")
    assert "three.js + OrbitControls (servis par Bird, hors ligne)" in line
    assert "boucle d'animation" in line
    assert codeinside.line(files(html), "en").startswith("What's inside: index.html (")


def test_inside_line_says_webgl2_shaders_and_sliders():
    html = (FIX / "fluid.html").read_text(encoding="utf-8")
    line = codeinside.line(files(html), "fr")
    assert "WebGL2" in line and "shaders GLSL" in line and "2 curseurs" in line


def test_a_static_page_gets_no_inside_line():
    assert codeinside.line(files("<!doctype html><html><body><p>Bonjour</p></body></html>"), "fr") == ""


# ---------------------------------------------------------------- the preview frame


def test_the_frame_runs_birds_own_libraries_and_nothing_online():
    from birds.web import canvas_web

    csp = canvas_web.FRAME_CSP
    script = next(d for d in csp.split(";") if d.strip().startswith("script-src"))
    assert "blob:" in script and "http" not in script
    assert "connect-src 'none'" in csp
    assert "bird-vendor:" in canvas_web.FRAME_HTML and "createObjectURL" in canvas_web.FRAME_HTML


def test_the_reference_pages_are_all_there():
    import sys

    sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
    import creative_eval

    ids = [c["id"] for c in creative_eval.CASES]
    assert len(ids) == 10
    assert all((FIX / f"{i}.html").exists() for i in ids)


# ---------------------------------------------------------------- the code environment in Bird 35B's main answers


def test_the_code_environment_is_said_in_the_main_answer_only():
    from birds.sources.identity import DEFAULT_SYSTEM

    big = models.spec("bird-35b")
    for lang in ("fr", "en"):
        out = models.with_identity([{"role": "system", "content": DEFAULT_SYSTEM[lang]},
                                    {"role": "user", "content": "x"}], big)  # fmt: skip
        text = out[0]["content"]
        assert big.identity[lang] in text and big.code_env[lang] in text
        assert "three.js" in text and "360 px" in text
        # once, whatever the number of generations of the turn
        again = models.with_identity(out, big)
        assert again[0]["content"].count(big.code_env[lang]) == 1
    # a router or structured call (its own system message) gets the identity alone
    routed = models.with_identity([{"role": "system", "content": "Choisis les modules."}], big)[0]["content"]
    assert big.identity["fr"] in routed and big.code_env["fr"] not in routed
    # Bird S 4B: no line of its own, prompts byte for byte as trained
    assert models.spec("bird-s-4b").code_env is None


def test_the_secret_guard_leaves_a_pages_code_whole():
    from birds.harness import guard

    # live 10/12/2026: `{passive:false}` read as a password and redacted, the page's script broken
    for code in ('canvas.addEventListener("wheel", f, {passive:false});', "{ passive: false }",
                 "addEventListener('touchmove', f, { passive: false, capture: true })"):  # fmt: skip
        assert guard.redact(code) == code
    # real credentials are still masked
    for text in ("password: hunter2x", "passwordHash: abcdef1", "PASSWORD=abcdefg", "pass: monmotdepasse",
                 "api_key=abcdef123"):  # fmt: skip
        assert "[REDACTED]" in guard.redact(text), text


def test_the_code_environment_never_names_the_machine_or_the_maker():
    for text in models.CODE_ENV.values():
        assert not any(w in text for w in ("GPU", "carte graphique", "Qwen", "Hugging", "OVH", "graphics card"))
