"""Creation-only art direction, authored styles and the optional offline starter kit."""

import pytest

from birds.canvas import codekit, turn
from birds.canvas.codekit import directions


@pytest.mark.parametrize(
    ("fr", "en", "selector"),
    [
        ("jeu 3D", "3D game", ".hud"),
        ("jeu d'arcade", "arcade game", ".arena"),
        ("tableau de bord", "dashboard", ".report"),
        ("gestionnaire", "task manager", ".desk"),
        ("simulateur", "calculator", "fieldset"),
        ("concerts", "concerts", ".poster"),
        ("galerie", "gallery", ".folio"),
        ("maroquinerie", "fashion", ".collection"),
        ("pâtisserie", "bakery", ".dish"),
        ("boutique", "shop", ".item"),
        ("voyage", "travel", ".route"),
        ("documentation", "tutorial", ".lesson"),
        ("mairie", "town hall", ".services"),
        ("météo", "weather", ".observatory"),
        ("journal", "magazine", "article h2"),
    ],
)
def test_one_bilingual_local_example_for_the_subject(fr, en, selector):
    for lang, prompt in (("fr", "Site de " + fr), ("en", en + " website")):
        tip = directions.suggest(prompt + " MY_PRIVATE_NAME", lang)
        assert selector in tip and tip.count("```css") == 1
        assert tip == directions.suggest(prompt, lang)
        assert not any(term in tip for term in ("http:", "https:", "@import", "<script", "url("))
        assert "360 px" in tip and "AA" in tip and "focus" in tip


def test_palettes_have_aa_contrast_and_use_system_dark_preference():
    def luminance(rgb):
        channels = [int(rgb[i:i+2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
        return .2126 * r + .7152 * g + .0722 * b

    for item in directions.DIRECTIONS:
        if item.paper:
            assert (luminance(item.paper) + .05) / (luminance(item.ink) + .05) >= 4.5
    assert "prefers-color-scheme:dark" in directions.suggest("Site de pâtisserie", "fr")


def test_no_overrides_of_palette_reference_or_existing_styles():
    custom = directions.suggest("Un mini-site orange sur les produits Hermès", "fr")
    assert ".collection" in custom and "--paper" not in custom
    assert ".collection" not in directions.suggest("Un site en mode sombre", "fr")
    assert not directions.suggest("Python CLI for website analytics", "en")
    kit = {"template": "landing", "open": True, "source": "model", "patterns": ["page-nav"]}
    for prompt in ("Site de voyage selon cette maquette", "Travel website matching this screenshot"):
        assert not directions.project_prompt(kit, prompt, "fr")
        ctx = codekit.context(kit, "fr", words=prompt)
        assert all(term not in ctx for term in ("[Modèle «", 'class="routes"', ".route li"))
        assert "4.5:1" in ctx or "4,5:1" in ctx
    tip = directions.project_prompt(kit, "A music festival website", "en")
    assert "typographic poster" in tip and tip.count("```html") == 1 and "```css" not in tip


def test_creation_only_on_direct_code_turns():
    kit = {"template": "none", "free": True}
    p = turn.Plan(mode="create", kind="code", aid="a", kit=kit)
    prompt = "Crée un site pour ma boulangerie"
    assert ".dish" in turn.turn_message(p, prompt, "fr")
    base = {"kind": "code", "code": {"lang": "html", "text": "<p>initial</p>", "kit": kit}}
    edit = turn.Plan(mode="patch", kind="code", aid="a", base=base, kit=kit)
    text = turn.turn_message(edit, "Sur le site de boulangerie ajoute les horaires", "fr")
    assert ".dish" not in text and "initial" in text


HTML = '<link rel="stylesheet" href="style.css"><main class="hero"><article class="card">A</article></main>'
CSS = """
:root { --accent: #6a231a; }
.hero { display:grid; gap:1rem; color: var(--accent); min-height:80vh; }
@media (min-width:40rem) { .card:hover { border:2px solid currentColor; padding-inline:1.75rem; } }
"""


def _files(css):
    return [{"name": "index.html", "lang": "html", "text": HTML},
            {"name": "style.css", "lang": "css", "text": css}]


def test_generic_class_names_and_authored_custom_properties_do_not_trigger_kit():
    assert codekit.own_design(_files(CSS))
    fallback = CSS.replace("--accent: #6a231a;", "").replace("var(--accent)", "var(--accent, #6a231a)")
    assert codekit.own_design(_files(fallback))
    assert codekit.own_design([{"lang": "html", "text": f"<style>{CSS}</style>{HTML}"}])
    p = turn.Plan(mode="create", kind="code", aid="a", kit={"template": "landing", "open": True})
    doc = turn.compute_for(p, "Un site", "fr")(f"```html index.html\n{HTML}\n```\n```css style.css\n{CSS}\n```")
    assert [f["name"] for f in doc["code"]["files"]] == ["index.html", "style.css"]
    assert "kit.css" not in doc["code"]["files"][0]["text"]


def test_unresolved_kit_dependencies_still_keep_the_kit():
    assert not codekit.own_design(_files(CSS.replace("--accent: #6a231a;", "")))
    assert not codekit.own_design(_files(CSS.replace("#6a231a", "var(--accent)")))
    assert not codekit.own_design(_files(CSS.replace(".hero", ".heroine").replace(".card", ".card-grid")))
    assert not codekit.own_design(_files("/* " + CSS + " */"))
    assert not codekit.own_design(_files('@import "kit.css";' + CSS))
