"""Conservative source organisation for model-generated web projects."""
from __future__ import annotations

import pytest

from birds.canvas import code, webfiles

STYLE = "body{color:rgb(8, 77, 51)}"
SCRIPT = "document.querySelector('button').onclick=() => document.querySelector('output').value = 'Ajouté'"
SOURCE = (f'<!doctype html><html lang="fr"><head><style>{STYLE}</style></head>'
          f'<body><button>Ajouter</button><output></output><script>{SCRIPT}</script></body></html>')


def files(src=SOURCE, **others):
    return [{"name": "index.html", "lang": "html", "text": src},
            *({"name": k, "lang": code.name_lang(k), "text": v} for k, v in others.items())]


def contents(result):
    assert code.normalize(code.make_code(result))["files"] == result
    return {f["name"]: f["text"] for f in result}


@pytest.mark.parametrize("words", ["En un seul fichier HTML", "HTML autonome", "Un fichier unique",
                                    "page monofichier", "one HTML file", "single-file website", "self-contained HTML"])
def test_one_file_is_explicit_and_never_split(words):
    src = files(SOURCE.replace("<body>", "<body>" + "<section>Projet</section>" * 80))
    assert webfiles.single_file(words) and not webfiles.separate(words)
    assert webfiles.organize(src, words, force_split=True) == src


@pytest.mark.parametrize("words", ["Sépare les fichiers", "Trois fichiers distincts", "CSS séparé",
                                    "multi-file site", "separate JS and CSS", "split into 3 files"])
def test_explicit_multifile_request_even_for_small_pages(words):
    assert webfiles.separate(words)
    got = contents(webfiles.organize(files(), words))
    assert got["style.css"] == STYLE and got["script.js"] == SCRIPT
    assert '<link rel="stylesheet" href="style.css">' in got["index.html"]
    assert '<script src="script.js"></script>' in got["index.html"]


def test_small_examples_stay_small_bigger_sites_split_automatically_and_only_once():
    assert not webfiles.separate("un site complet")
    assert webfiles.organize(files(), "un exemple") == files()
    long_site = files(SOURCE.replace("<body>", "<body>" + "<section>Projet</section>" * 3))
    out = webfiles.organize(long_site, "un site complet")
    assert set(contents(out)) == {"index.html", "style.css", "script.js"}
    assert webfiles.organize(out, "un site complet") == out
    assert webfiles.organize(long_site, "change un titre", before=files()) == long_site


def test_preserve_opaque_blocks_and_source_order():
    special = ('<!-- <script>comment</script> --><script type="application/json">{"a":1}</script>'
               '<template><style>.box{}</style></template><style media="print">p{}</style>'
               '<script id="app">custom()</script><script type="module">import x from "three";</script>'
               '<script>document.currentScript.remove()</script><textarea><script>x()</script></textarea>')
    html = SOURCE.replace("<body>", "<body>" + special + '<script>window.one=1</script>')
    got = contents(webfiles.organize(files(html), "", force_split=True))
    assert special in got["index.html"]
    assert got["script.js"] == "window.one=1" and got["script-2.js"] == SCRIPT
    assert got["index.html"].index("script.js") < got["index.html"].index("script-2.js")


def test_revision_keeps_sources_and_added_links_preserve_attributes():
    before = files('<head><link href="./style.css?v=2" rel="stylesheet"></head>'
                   '<body><script src="script.js" defer></script></body>', **{"style.css": STYLE, "script.js": SCRIPT})
    new = files("<head></head><body>Texte</body>", **{"style.css": STYLE, "script.js": SCRIPT})
    out = contents(webfiles.organize(new, "Change le titre", before=before))
    assert 'href="./style.css?v=2"' in out["index.html"]
    assert '<script src="script.js" defer>' in out["index.html"]
    assert out["script.js"] == SCRIPT and out["style.css"] == STYLE
    edited = [{**f, "text": "button{}"} if f["name"] == "style.css" else f for f in before]
    assert webfiles.organize(edited, "Change la couleur", before=before) == edited


def test_existing_names_and_unlinked_fences():
    siblings = {"style.css": STYLE, "script.js": SCRIPT}
    html = "<!doctype html><html><head></head><body><button>OK</button></body></html>"
    out = contents(webfiles.organize(files(html, **siblings), ""))
    assert out["index.html"].count("style.css") == out["index.html"].count("script.js") == 1
    repeated = contents(webfiles.organize(files(SOURCE, **siblings), "separate files"))
    assert repeated == {**siblings, "index.html": repeated["index.html"]}
    assert repeated["index.html"].count("script.js") == 1
    other = contents(webfiles.organize(files(SOURCE, **{"style.css": "p{}"}), "separate files"))
    assert other["style.css"] == "p{}" and other["style-2.css"] == STYLE


@pytest.mark.parametrize("src", ['<script>unfinished', '<base href="https://example.test/">' + SOURCE,
                                 '<meta http-equiv="Content-Security-Policy" content="default-src none">' + SOURCE])
def test_ambiguous_html_is_never_rewritten(src):
    assert webfiles.organize(files(src), "sépare les fichiers") == files(src)


def test_capacity_and_pages_are_respected():
    src = files(**{f"note{i}.txt": "hello" for i in range(code.MAX_FILES - 1)})
    assert webfiles.organize(src, "separate files") == src
    assert webfiles.organize(files(**{"about.html": SOURCE}), "separate files") == files(**{"about.html": SOURCE})


def test_nested_git_dependencies_keep_order_while_flat_chat_fences_are_linked_by_their_real_name():
    assets = {"js/app.js": "boot(data)", "js/store.js": "const data = 1", "css/site.css": STYLE}
    html = ('<head><link rel="stylesheet" href="css/site.css"></head><body>'
            '<script defer src="js/store.js"></script><script defer src="js/app.js"></script></body>')
    before = files(html, **assets)
    edited = files("<head></head><body>Texte</body>", **assets)
    result = contents(webfiles.organize(edited, "Corrige le titre", before=before))["index.html"]
    assert "css/site.css" in result and result.index("js/store.js") < result.index("js/app.js")
    flat = files(html, **{k.split("/")[1]: v for k, v in assets.items()})
    result = contents(webfiles.organize(flat, ""))["index.html"]
    assert result == html.replace("css/", "").replace("js/", "")
