"""The fixed sessions of scripts/code_session_eval.py parse, and its offline judges read code as intended."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import code_session_eval as cse  # noqa: E402


def test_the_session_list_parses():
    ids = [s["id"] for s in cse.SESSIONS]
    assert len(ids) >= 8 and len(set(ids)) == len(ids)
    for s in cse.SESSIONS:
        assert 2 <= len(s["turns"]) <= 4, s["id"]
        assert s["turns"][0]["expect"] == "change", s["id"]  # every session starts by making something
        for t in s["turns"]:
            assert t["expect"] in cse.EXPECTS
            assert t["ask"].strip()
            for key in ("has", "lacks", "keep", "says"):
                for rx in t.get(key, []):
                    re.compile(rx)
    asks = " ".join(t["ask"] for s in cse.SESSIONS for t in s["turns"])
    assert "Explique" in asks and "Renomme" in asks and "Python" in asks  # explanation, rename, a script


def test_the_judges_read_code():
    assert cse.diff_size("a\nb", "a\nc") == 2
    assert cse.green_share("body{color:#2e7d32;background:#a5d6a7}") == 1.0
    assert cse.green_share("body{color:#1565c0}") == 0.0
    files = cse.fenced("Voici :\n```js\nlet x = 1;\n```\n")
    assert files[0]["text"] == "let x = 1;\n"
    assert cse.fenced("```html index.html\n<p>a</p>\n```")[0]["name"] == "index.html"
    assert cse.names_cited("La fonction computeTip() calcule") == ["computeTip"]
    turn = {"expect": "change", "has": [r"localStorage"]}
    got = {"answer": "J'ai ajouté la sauvegarde.", "doc": None, "status": 200, "steps": []}
    assert cse.judge(turn, got, "old", "old", [], None) == ["no change but the chat claims one"]
    got["doc"] = {"code": {}}
    assert cse.judge(turn, got, "old", "new localStorage", [], None) == []
    ask = {"expect": "same", "names": True}
    assert cse.judge(ask, {"answer": "ghost() fait tout", "doc": None, "status": 200, "steps": []}, "function f(){}",
                     "function f(){}", [], None) == ["cites functions absent from the code: ['ghost']"]  # fmt: skip
