"""« Ce qu'il y a dedans » (docs/CANVAS.md § 20): what a code page holds, read from its files by the harness — never
the model's own description. One short line under a new interactive page: its files and their lines, the libraries
Bird serves it (three.js and its addons, lil-gui), the drawing surface (WebGL2, WebGL, canvas 2D, SVG), the animation
loop, the controls it listens to, its settings. Only what the code really contains is said."""

from __future__ import annotations

import re

_ADDON = re.compile(r"""["'](?:three/(?:addons|examples/jsm)/|[^"']*/three(?:@[^/"']*)?/examples/jsm/)[\w/.-]*?(\w+)(?:\.js)?["']""")
_THREE = re.compile(r"""from\s*["'](?:three|[^"']*/three(?:@[^/"']*)?(?:/build/three\.module(?:\.min)?\.js)?)["']|"""
                    r"""\bTHREE\.\w+|(?:/|\bsrc\s*=\s*["']?)three(?:\.min)?\.js\b""")  # fmt: skip
_LIL = re.compile(r"""["'](?:lil-gui|[^"']*lil-gui[^"']*)["']|\bnew\s+(?:lil\.)?GUI\s*\(""")
_SURFACE = (
    ("webgl2", re.compile(r"""getContext\(\s*["']webgl2["']|WebGL2RenderingContext|#version\s+300\s+es""")),
    ("webgl", re.compile(r"""getContext\(\s*["'](?:experimental-)?webgl["']|WebGLRenderer|gl_FragColor|gl_Position""")),
    ("canvas", re.compile(r"""getContext\(\s*["']2d["']""")),
    ("svg", re.compile(r"<svg\b", re.I)),
)
_LOOP = re.compile(r"\brequestAnimationFrame\s*\(|\.setAnimationLoop\s*\(")
_KEYS = re.compile(r"""["']key(?:down|up|press)["']""")
_POINTER = re.compile(r"""["'](?:pointer(?:down|move|up)|mouse(?:down|move|up)|click|wheel)["']|OrbitControls|PointerLockControls""")
_TOUCH = re.compile(r"""["']touch(?:start|move|end)["']|["']pointer(?:down|move|up)["']""")
_RANGE = re.compile(r"""<input\b[^>]*type\s*=\s*["']?range""", re.I)
_GUI_ADD = re.compile(r"\.add(?:Color)?\s*\(")
_SHADER = re.compile(r"\b(?:ShaderMaterial|RawShaderMaterial|createShader)\b|gl_FragColor|out\s+vec4\s+\w+\s*;")

L = {
    "fr": {"head": "Ce qu'il y a dedans", "lines": "{n} lignes", "one": "{n} ligne", "loop": "boucle d'animation",
           "shader": "shaders GLSL", "keys": "clavier", "pointer": "souris", "touch": "tactile",
           "ranges": "{n} curseurs", "range": "1 curseur", "gui": "panneau de réglages",
           "webgl2": "WebGL2", "webgl": "WebGL", "canvas": "canvas 2D", "svg": "SVG", "three": "three.js",
           "served": "servis par Bird, hors ligne"},
    "en": {"head": "What's inside", "lines": "{n} lines", "one": "{n} line", "loop": "animation loop",
           "shader": "GLSL shaders", "keys": "keyboard", "pointer": "mouse", "touch": "touch",
           "ranges": "{n} sliders", "range": "1 slider", "gui": "settings panel",
           "webgl2": "WebGL2", "webgl": "WebGL", "canvas": "2D canvas", "svg": "SVG", "three": "three.js",
           "served": "served by Bird, offline"},
}  # fmt: skip


def facts(files: list[dict]) -> dict:
    """What the page's files hold: {files: [(name, lines)], three, addons, lil, surface, loop, shader, controls,
    ranges}."""
    web = [f for f in files if f.get("lang") in ("html", "js", "css", "svg") and f.get("name") != "kit.css"]
    text = "\n".join(str(f.get("text") or "") for f in web)
    addons = []
    for m in _ADDON.finditer(text):
        if m.group(1) not in addons and m.group(1) not in ("min", "module"):
            addons.append(m.group(1))
    addons = [a for a in addons if not a.startswith("lil")]
    surface = next((k for k, rx in _SURFACE if rx.search(text)), "")
    three = bool(_THREE.search(text)) or bool(addons)
    if three and surface in ("", "canvas", "svg"):
        surface = "webgl"  # three.js draws with WebGL (its WebGLRenderer)
    controls = [k for k, rx in (("keys", _KEYS), ("pointer", _POINTER), ("touch", _TOUCH)) if rx.search(text)]
    return {
        "files": [(f["name"], len(str(f.get("text") or "").splitlines())) for f in web],
        "three": three,
        "addons": addons[:6],
        "lil": bool(_LIL.search(text)),
        "surface": surface,
        "loop": bool(_LOOP.search(text)),
        "shader": bool(_SHADER.search(text)),
        "controls": controls,
        "ranges": len(_RANGE.findall(text)),
    }


def line(files: list[dict], lang: str = "fr") -> str:
    """« Ce qu'il y a dedans : index.html (842 lignes) · three.js + OrbitControls, EffectComposer (servis par Bird,
    hors ligne) · WebGL2 · shaders GLSL · boucle d'animation · clavier, souris, tactile · 4 curseurs », or '' for a
    page with nothing interactive to say (a static page: the chat says enough)."""
    w = L["en" if lang == "en" else "fr"]
    f = facts(files)
    if not (f["three"] or f["surface"] in ("webgl", "webgl2", "canvas") or f["loop"]):
        return ""
    bits = [", ".join(f"{n} ({(w['one'] if k == 1 else w['lines']).format(n=k)})" for n, k in f["files"][:4])]
    libs = []
    if f["three"]:
        libs.append(w["three"] + (" + " + ", ".join(f["addons"]) if f["addons"] else ""))
    if f["lil"]:
        libs.append("lil-gui")
    if libs:
        bits.append(" · ".join(libs) + f" ({w['served']})")
    if f["surface"]:
        bits.append(w[f["surface"]])
    if f["shader"]:
        bits.append(w["shader"])
    if f["loop"]:
        bits.append(w["loop"])
    if f["controls"]:
        bits.append(", ".join(w[c] for c in f["controls"]))
    if f["ranges"]:
        bits.append(w["range"] if f["ranges"] == 1 else w["ranges"].format(n=f["ranges"]))
    elif f["lil"]:
        bits.append(w["gui"])
    sep = " : " if lang != "en" else ": "
    return w["head"] + sep + " · ".join(b for b in bits if b)
