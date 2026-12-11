"""Documents are code (birds/canvas/officecode.py): the model's script is checked, run on the Bird Runner (started for
real on a local port, as in tests/test_runner.py), its file validated, an error sent back once to be fixed."""

import io
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from birds.canvas import officecode
from birds.harness.config import Config

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token-0123456789abcdefgh"

DOCX_CODE = """```python
import docx
d = docx.Document()
d.add_heading("Rapport", 1)
t = d.add_table(rows=2, cols=2)
t.cell(0, 0).text = "Année"
d.save("out.docx")
```"""

PPTX_CODE = """```python
from pptx import Presentation
from pptx.util import Inches
from pptx.enum.shapes import MSO_SHAPE
prs = Presentation()
s = prs.slides.add_slide(prs.slide_layouts[6])
a = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1), Inches(1), Inches(2), Inches(1))
a.text = "Idée"
s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(3.2), Inches(1.3), Inches(1), Inches(0.4))
prs.save("out.pptx")
```"""

EDIT_CODE = """```python
import docx
d = docx.Document("in.docx")
d.paragraphs[1].runs[0].text = "Le chiffre double."
d.save("out.docx")
```"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def cfg(tmp_path_factory):
    work, port = tmp_path_factory.mktemp("runner-work"), _port()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": TOKEN, "RUNNER_WORK": str(work), "PORT": str(port)}
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        p.kill()
        pytest.skip("the runner did not start here")
    yield Config(workspace=tmp_path_factory.mktemp("ws"), audit_file=None, runner_url=url, runner_token=TOKEN)
    p.kill()


def test_the_code_check_refuses_processes_network_and_paths_outside_the_folder():
    assert officecode.check_code("import docx\nd = docx.Document()\nd.save('out.docx')") == []
    assert "import subprocess is not allowed" in officecode.check_code("import subprocess")
    assert "import urllib.request is not allowed" in officecode.check_code("import urllib.request")
    assert any("system()" in x for x in officecode.check_code("import os\nos.system('ls')"))
    assert any("not allowed" in x for x in officecode.check_code("open('/etc/passwd')"))
    assert any("not allowed" in x for x in officecode.check_code("x = 'https://example.com/a'"))
    assert officecode.check_code("def (")[0].startswith("syntax error")
    # a formula built in pieces, a text with a slash or a tilde: content, not a path (live 35B, budget sheet)
    assert officecode.check_code('r = 10\nf = f"=B4/B{r}"\nt = "/ mois"\nu = "~ 20 %"') == []
    assert any("not allowed" in x for x in officecode.check_code("open('../secret')"))
    assert any("not allowed" in x for x in officecode.check_code("open('~/.ssh/id_rsa')"))


def test_validation_refuses_what_is_not_a_clean_office_file():
    assert officecode.validate(None, "doc") == ["no out.docx was saved"]
    assert officecode.validate(b"plain text", "doc") == ["out.docx is not an Office file"]


def test_a_script_makes_a_docx_and_a_deck_with_shapes(cfg, tmp_path):
    from pptx import Presentation

    made = officecode.make(cfg, lambda s, u: DOCX_CODE, "un rapport", "doc", session="t1")
    assert made.ok and made.attempts == 1 and "[t1.r1] Année | (empty)" in made.outline
    deck = officecode.make(cfg, lambda s, u: PPTX_CODE, "un schéma", "deck", session="t2")
    assert deck.ok
    shapes = Presentation(io.BytesIO(deck.data)).slides[0].shapes
    assert [sh.text_frame.text for sh in shapes if sh.has_text_frame and sh.text_frame.text] == ["Idée"]
    assert len(shapes) == 2  # the box and the arrow: drawn shapes, not a picture


def test_an_error_goes_back_to_the_model_once_and_is_fixed(cfg):
    asked = []

    def model(system, user):
        asked.append(user)
        return "```python\nimport docx\nd = docx.Document()\nd.add_heading('x', 99)\nd.save('out.docx')\n```" \
            if len(asked) == 1 else DOCX_CODE  # fmt: skip

    made = officecode.make(cfg, model, "un rapport", "doc", session="t3")
    assert made.ok and made.attempts == 2 and "error" in made.errors[0]
    assert "Le script a échoué" in asked[1] and "add_heading('x', 99)" in asked[1]


def test_a_refused_script_never_runs_and_the_reason_goes_back(cfg):
    made = officecode.make(cfg, lambda s, u: "```python\nimport socket\n```", "x", "doc", session="t4")
    assert not made.ok and made.attempts == 2 and all("import socket is not allowed" in e for e in made.errors)


def test_an_attached_file_is_opened_by_its_outline_and_keeps_its_styles(cfg):
    from docx import Document
    from docx.shared import Pt

    d = Document()
    d.add_heading("Rapport", 1)
    r = d.add_paragraph().add_run("Le chiffre progresse.")
    r.bold, r.font.size = True, Pt(13)
    buf = io.BytesIO()
    d.save(buf)
    seen = {}

    def model(system, user):
        seen["system"] = system
        return EDIT_CODE

    made = officecode.make(cfg, model, "remplace progresse par double", "doc", attached=buf.getvalue(), session="t5")
    assert made.ok and "[p2] paragraph (Normal, bold): Le chiffre progresse." in seen["system"]  # its look shown
    p = Document(io.BytesIO(made.data)).paragraphs[1]
    assert p.text == "Le chiffre double." and p.runs[0].bold and p.runs[0].font.size.pt == 13
