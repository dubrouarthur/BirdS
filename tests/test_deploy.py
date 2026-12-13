"""Deployment contract (Vercel): entrypoint, light dependencies, no heavy import, bundle hygiene.

``BIRD_TEST_CLEAN_VENV=1`` additionally builds a fresh virtual environment with uv, installs requirements.txt
only, and runs the same smoke test there (needs network access to the package index; about a minute).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HEAVY = {"transformers", "torch", "datasets", "tokenizers", "huggingface_hub", "huggingface-hub", "peft", "accelerate"}


def names(requirements: list[str]) -> set[str]:
    return {
        re.split(r"[<>=!~ \[;]", r.strip(), maxsplit=1)[0].lower().replace("_", "-") for r in requirements if r.strip()
    }


def pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_core_dependencies_are_light_and_mirrored_in_requirements_txt():
    project = pyproject()["project"]
    core = names(project["dependencies"])
    lines = [ln for ln in (ROOT / "requirements.txt").read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    assert core == names(lines), "requirements.txt must mirror [project].dependencies (Vercel installs the latter)"
    assert not core & HEAVY, core & HEAVY
    assert {"fastapi", "httpx", "jinja2", "jsonschema"} <= core
    extras = project["optional-dependencies"]
    assert {"transformers", "datasets"} <= names(extras["data"]) and "torch" in names(extras["train"])


def test_every_core_dependency_is_really_imported_by_the_app():
    """No dead weight in the function: each core package is imported somewhere under birds/ (lazily or not)."""
    module_of = {"python-pptx": "pptx", "python-docx": "docx", "jinja2": "jinja2", "pypdf": "pypdf", "pillow": "PIL"}
    source = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "birds").rglob("*.py"))
    for package in names(pyproject()["project"]["dependencies"]):
        module = module_of.get(package, package.replace("-", "_"))
        assert re.search(rf"^\s*(?:import|from) {module}\b|_need\(\"{module}\"", source, re.M), package


def test_vercel_entrypoint_and_config():
    cfg = pyproject()["tool"]["vercel"]
    assert cfg["entrypoint"] == "app:app" and (ROOT / "app.py").is_file()
    vercel = json.loads((ROOT / "vercel.json").read_text())
    fn = vercel["functions"]["app.py"]
    from birds.web.settings import Settings

    assert 60 <= fn["maxDuration"] <= 300  # 300 s is the Hobby maximum with Fluid compute
    assert vercel.get("fluid") is True  # without Fluid compute, the plan caps maxDuration at 60 s (deploy refused)
    s = Settings()
    assert s.max_seconds + s.chat_overrun_seconds < fn["maxDuration"]  # the stream ends before the function is killed
    for folder in ("tests", "docs", "scripts", "jobs", "out"):
        assert f"{folder}/**" in fn["excludeFiles"]
    ignore = (ROOT / ".vercelignore").read_text().splitlines()
    assert ignore[[i for i, ln in enumerate(ignore) if ln and not ln.startswith("#")][0]] == "/*"  # allowlist form
    assert {"!app.py", "!birds", "!pyproject.toml", "!vercel.json"} <= set(ignore)
    assert not any(
        ln.startswith("!") and ln[1:].split("/")[0] in ("tests", "out", "docs", "scripts", "jobs") for ln in ignore
    )


def test_film_is_served_outside_the_function_and_can_seek():
    from fastapi.testclient import TestClient

    from birds.web.server import FILM_URL, create_app

    cfg = json.loads((ROOT / "vercel.json").read_text())
    assert "public/**" in cfg["functions"]["app.py"]["excludeFiles"]
    assert "!public" + FILM_URL in (ROOT / ".vercelignore").read_text().splitlines()
    rule = next(h for h in cfg["headers"] if h["source"] == FILM_URL)
    assert any(h["key"].lower() == "cache-control" and "immutable" in h["value"] for h in rule["headers"])
    film = ROOT / "public" / FILM_URL.lstrip("/")
    size = film.stat().st_size
    with film.open("rb") as f:
        start = f.read(128_000)
        assert b"ftyp" in start[:32] and b"moov" in start and b"mdat" not in start.split(b"moov")[0]
        f.seek(-64, 2)
        end = f.read()
    with TestClient(create_app()) as client:
        for path in (
            "/films/petits-robots-hd-v1.mp4",
            "/static/media/petits-robots.mp4",
            "/static/v/previous/media/petits-robots.mp4",
        ):
            assert client.head(path, follow_redirects=False).headers["location"] == FILM_URL
        # A tab opened before the change may request its poster long after it fetched the page.
        poster_url = "/static/media/une-journee-avec-bird.jpg"
        poster = client.get(poster_url)
        assert poster.status_code == 200 and poster.headers["content-type"] == "image/jpeg"
        for path in ("/static/media/petits-robots.jpg", "/static/v/previous/media/petits-robots.jpg"):
            assert client.head(path, follow_redirects=False).headers["location"] == poster_url
            assert client.get(path).content == poster.content
        for first, data in ((0, start[:64]), (size - 64, end)):
            r = client.get(FILM_URL, headers={"Range": f"bytes={first}-{first + 63}"})
            assert r.status_code == 206 and r.content == data
            assert r.headers["content-type"] == "video/mp4"
            assert r.headers["content-range"] == f"bytes {first}-{first + 63}/{size}"


def test_only_one_fastapi_entrypoint_candidate_is_uploaded():
    """Vercel scans for `app = FastAPI(...)`; with the allowlist, tests/ is never uploaded, so only app.py matches."""
    assert re.search(r"^app = ", (ROOT / "app.py").read_text(), re.M)
    assert not (ROOT / "main.py").exists() and not (ROOT / "index.py").exists() and not (ROOT / "server.py").exists()
    assert not (ROOT / "api").exists(), "an api/ folder would create separate file-based functions"


def run_smoke(python: str, env: dict | None = None) -> dict:
    result = subprocess.run(
        [python, str(ROOT / "scripts" / "deploy_smoke.py")],
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
        cwd=ROOT,
    )
    assert result.returncode == 0, (result.stdout[-800:], result.stderr[-1500:])
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_entrypoint_works_with_heavy_packages_blocked():
    report = run_smoke(sys.executable)
    assert report["ok"] and report["heavy_loaded"] == [] and all(report["checks"].values()), report
    assert report["import_seconds"] < 10


@pytest.mark.skipif(
    os.environ.get("BIRD_TEST_CLEAN_VENV") != "1", reason="set BIRD_TEST_CLEAN_VENV=1 (needs uv and the package index)"
)
def test_entrypoint_in_a_fresh_venv_with_only_requirements_txt(tmp_path):
    uv = shutil.which("uv")
    assert uv, "uv is required for this test"
    venv = tmp_path / "venv"
    subprocess.run(
        [uv, "venv", "--python", f"{sys.version_info.major}.{sys.version_info.minor}", str(venv)],
        check=True,
        capture_output=True,
    )
    python = str(venv / "bin" / "python")
    subprocess.run(
        [uv, "pip", "install", "--python", python, "-r", str(ROOT / "requirements.txt")],
        check=True,
        capture_output=True,
        timeout=600,
    )
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "PYTHONDONTWRITEBYTECODE": "1"}
    report = run_smoke(python, env)
    site = next((venv / "lib").glob("python*/site-packages"))
    size = sum(p.stat().st_size for p in site.rglob("*") if p.is_file())
    installed = {p.name.split("-")[0].lower().replace("_", "-") for p in site.glob("*.dist-info")}
    print(json.dumps({"site_packages_mb": round(size / 1e6, 1), "packages": len(installed), **report}))
    assert report["ok"] and not installed & HEAVY and size < 250_000_000  # Vercel's Python limit is 500 MB
def _excluded(pattern: str):
    """The paths of the repository matched by a Vercel excludeFiles glob ('{a/**,b/**,**/*.png}')."""
    body = pattern.strip()
    globs = body[1:-1].split(",") if body.startswith("{") else [body]
    out = set()
    for g in globs:
        out |= {p.relative_to(ROOT).as_posix() for p in ROOT.glob(g) if p.is_file()}
    return out


def test_vercel_bundle_keeps_referenced_assets():
    fn = json.loads((ROOT / "vercel.json").read_text())["functions"]["app.py"]
    excluded = _excluded(fn["excludeFiles"])
    static = ROOT / "birds" / "web" / "static"
    refs = set()
    for page in [static / "index.html", static / "manifest.webmanifest"]:
        for path in re.findall(r'["(](/static/[^"\')?#]+)', page.read_text(encoding="utf-8")):
            refs.add("birds/web" + path)
    for page in (ROOT / "site").rglob("*.html"):
        for path in re.findall(r'(?:href|src|srcset|poster)="(/assets/[^"?#]+)"', page.read_text(encoding="utf-8")):
            refs.add("site" + path)
    assert refs and any(r.endswith(".png") for r in refs)
    missing = sorted(r for r in refs if not (ROOT / r).is_file())
    assert not missing, missing
    assert not refs & excluded, sorted(refs & excluded)


def test_internal_site_files_are_not_served():
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app())
    for path in ("README.md", "COPY.md", "vercel.json", ".vercelignore"):
        assert c.get(f"/a-propos/{path}").status_code == 404, path
    assert c.get("/a-propos/assets/apple-touch-icon.png").status_code == 200
    assert c.get("/a-propos/assets/site.css").status_code == 200
    assert c.get("/a-propos/demarche").status_code == 200
    home = c.get("/a-propos/").text
    # root-relative links (the brief loop's video and poster included) point inside /a-propos/
    assert 'src="/a-propos/assets/' in home and 'src="/assets/' not in home and 'srcset="/assets/' not in home


def test_every_press_kit_download_is_served_with_its_type():
    """Every PDF and ZIP the press page links to downloads (404 before 02/12/2026: .pdf and .zip were not served)."""
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app())
    for page in ("presse", "en/press"):
        html = c.get(f"/a-propos/{page}").text
        links = set(re.findall(r'href="(/a-propos/assets/presse/[^"]+\.(?:pdf|zip))"', html))
        assert len(links) >= 7, (page, links)
        for link in links:
            r = c.get(link)
            assert r.status_code == 200, link
            assert r.headers["content-type"] == ("application/zip" if link.endswith(".zip") else "application/pdf")
            assert r.content[:4] in (b"%PDF", b"PK\x03\x04"), link


# ---------------------------------------------------------------- SearXNG and its gate (deploy/searxng*, docs/SEARCH.md)


def _engines_block(text: str) -> dict[str, str]:
    """name → its YAML block, in the ``engines:`` list of deploy/searxng/settings.yml (no YAML dependency)."""
    body = text.split("\nengines:\n", 1)[1]
    out = {}
    for block in re.split(r"\n  - name: ", "\n" + body)[1:]:
        name, _, rest = block.partition("\n")
        out[name.strip()] = rest
    return out


def test_searxng_settings_json_only_contact_and_measured_engines():
    text = (ROOT / "deploy/searxng/settings.yml").read_text(encoding="utf-8")
    formats = re.search(r"\n  formats:\n((?:    - .*\n)+)", text).group(1)
    assert [x.split("#")[0].strip("- ") for x in formats.splitlines()] == ["json"]
    assert re.search(r"\n  contact_url: \"https://", text), "Wikipedia and Wikidata do not load without it"
    assert re.search(r"\n  autocomplete: \"\"", text) and "image_proxy: false" in text
    keep = re.search(r"keep_only:\n((?:      - .*\n)+)", text).group(1)
    kept = {x.strip("- \n") for x in keep.splitlines()}
    # scraping forbidden by their terms (Startpage, Qwant) or proof-of-work CAPTCHA (Mojeek, Startpage), Google by
    # decision (docs/measures/searxng-evolve-2026-12-02.md)
    for gone in ("mojeek", "mojeek news", "duckduckgo", "qwant", "qwant news", "startpage", "startpage news",
                 "google", "google cse", "google news", "seznam"):  # fmt: skip
        assert gone not in kept, gone
    engines = _engines_block(text)
    assert "brave" not in engines and "brave" not in kept  # the scraper: 429 from Railway, never named again
    assert "yahoo news" in kept and "disabled: false" in engines["yahoo news"]
    assert "inactive: false" in engines["yahoo news"]  # inactive upstream (2026.11.26): not loaded without it
    assert "inactive: true" in engines["braveapi"] and "__BRAVE_API_KEY__" in engines["braveapi"]
    # Mwmbl: open, non-profit index with a public API (no scraping), measured 28/40 answers alone; below Bing and
    # Yahoo so its mostly English index never leads. Bing News answers again since image 2026.12.1 (15/15 vs 7/15)
    assert "mwmbl" in kept and "disabled: false" in engines["mwmbl"]
    weight = lambda name: float(re.search(r"weight: ([\d.]+)", engines[name]).group(1))  # noqa: E731
    assert weight("mwmbl") < min(weight("bing"), weight("yahoo"))
    assert "bing news" in kept and "disabled: false" in engines["bing news"]
    assert "pool_maxsize" not in text and re.search(r"\n  retries: 0", text)
    assert re.search(r"\n  request_timeout: 2\.5", text)


def test_bird_fallback_engines_are_all_enabled_on_the_instance():
    """Bird asks these by name when the default engines answer nothing: an engine the instance has off or removed
    (the Brave scraper, 429 from Railway) would only get suspended again."""
    from birds.harness.tools.search import FALLBACK_ENGINES

    text = (ROOT / "deploy/searxng/settings.yml").read_text(encoding="utf-8")
    kept = {x.strip("- \n") for x in re.search(r"keep_only:\n((?:      - .*\n)+)", text).group(1).splitlines()}
    engines = _engines_block(text)
    for name in FALLBACK_ENGINES:
        assert name in kept and name in engines and "disabled: false" in engines[name], name


def test_searxng_start_refuses_the_placeholder_secret(tmp_path):
    if not shutil.which("sh"):
        pytest.skip("no POSIX shell")
    script = (ROOT / "deploy/searxng/start.sh").read_text(encoding="utf-8")
    script = script.replace("exec /usr/local/searxng/entrypoint.sh", "echo started")
    (tmp_path / "start.sh").write_text(script, encoding="utf-8")
    for secret, ok in ((None, False), ("", False), ("set-SEARXNG_SECRET", False), ("ultrasecretkey", False),
                       ("0123456789abcdef0123456789abcdef", True)):  # fmt: skip
        env = {"PATH": "/usr/bin:/bin", **({"SEARXNG_SECRET": secret} if secret is not None else {})}
        r = subprocess.run(["sh", str(tmp_path / "start.sh")], env=env, capture_output=True, text=True, timeout=10)
        assert (r.returncode == 0 and "started" in r.stdout) is ok, (secret, r.stderr)


def test_searxng_and_gate_files_hold_no_secret():
    for f in ("deploy/searxng/settings.yml", "deploy/searxng/start.sh", "deploy/searxng-gate/Caddyfile",
              "deploy/searxng-gate/start.sh"):  # fmt: skip
        text = (ROOT / f).read_text(encoding="utf-8")
        assert not re.search(r"(?i)key\"?\s*[:=]\s*\"?[A-Za-z0-9_-]{24,}", text), f
        assert not re.search(r"BSA[A-Za-z0-9_-]{20,}", text), f  # a Brave key's shape


def test_gate_needs_the_key_and_passes_three_routes_only():
    caddy = (ROOT / "deploy/searxng-gate/Caddyfile").read_text(encoding="utf-8")
    assert "header X-Bird-Search-Key {$BIRD_SEARCH_KEY}" in caddy
    assert re.findall(r"\n\s+path (\S+)", caddy) == ["/healthz", "/search", "/stats/errors"]
    assert "query format=json" in caddy and 'respond "Forbidden" 403' in caddy
    assert "header_up -X-Bird-Search-Key" in caddy
    assert not re.search(r"^\s*log\s*\{", caddy, re.M), "no access log: queries never reach a log"
    start = (ROOT / "deploy/searxng-gate/start.sh").read_text(encoding="utf-8")
    assert "-lt 24" in start and "exit 1" in start
    rj = json.loads((ROOT / "deploy/searxng-gate/railway.json").read_text())
    assert rj["build"]["builder"] == "DOCKERFILE" and rj["deploy"]["healthcheckPath"] == "/healthz"

def test_the_brief_section_is_a_drawn_card_not_a_video():
    """Owner decision, 2 December 2026: no capture of the app on the site, the brief is shown by a small drawn card."""
    for page in (ROOT / "site" / "index.html", ROOT / "site" / "en" / "index.html"):
        html = page.read_text(encoding="utf-8")
        section = html[html.index('id="brief"') : html.index("</section>", html.index('id="brief"'))]
        assert "<video" not in section and "<img" not in section and 'class="bf-card"' in section
        assert 'role="img"' in section and 'data-try-qa="brief"' in section
    assert not (ROOT / "site" / "assets" / "video").exists()


def test_the_vercel_app_alias_redirects_to_askbird_keeping_path_and_query():
    """Someone on bird-s.vercel.app by mistake lands on www.askbird.io (308, same path and query); deployment URLs
    (previews, a build being checked) and the real domain are served as they are."""
    from fastapi.testclient import TestClient

    from birds.web.server import create_app

    c = TestClient(create_app(), follow_redirects=False)
    for host in ("bird-s.vercel.app", "bird-s-dubrou.vercel.app", "BIRD-S.vercel.app"):
        r = c.get("/a-propos/presse?x=1", headers={"host": host})
        assert r.status_code == 308 and r.headers["location"] == "https://www.askbird.io/a-propos/presse?x=1", host
    assert c.post("/api/chat", headers={"host": "bird-s.vercel.app"}, json={}).status_code == 308
    for host in ("www.askbird.io", "bird-1fwitsvbe-dubrou.vercel.app", "testserver"):
        assert c.get("/a-propos/presse", headers={"host": host}).status_code == 200, host
