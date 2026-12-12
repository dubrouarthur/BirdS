"""Bird Academy content (birds/web/academy_content.py, docs/ACADEMY.md § 7): the plan, the sources, every written
course and its server bank pass the validator; the browser files are up to date and carry no answer; the validator
catches what it promises to catch (a broken course is refused, with a readable message)."""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from birds.web import academy
from birds.web.academy_content import (
    ACADEMY_DIR,
    BANK_DIR,
    Content,
    art_keys,
    lesson_words,
    validate_bank,
    validate_course,
    widget_keys,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def c() -> Content:
    return Content()


def test_every_file_is_valid(c):
    assert c.problems() == []
    assert c.courses, "course 1 is written"
    assert set(c.courses) <= set(c.plan_ids) and set(c.banks) == set(c.courses)


def test_catalog_and_prompts_are_up_to_date():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "academy_build.py"), "--check"], capture_output=True,
                       text=True, cwd=ROOT)  # fmt: skip
    assert r.returncode == 0, r.stdout + r.stderr


def test_learning_and_assessment_do_not_require_the_chat_product(c):
    """Keep practice prompts portable and assess skills rather than a provider's features."""
    for entry in c.plan["courses"]:
        course = c.courses[entry["id"]]
        assert entry["lead"] == course["lead"]
        assert entry["title"] == course["title"]
        for lesson in course["lessons"]:
            assert any(c.sources[key]["publisher"] != "Bird" for key in lesson["sources"])
            for content in [lesson["check"], lesson["tryIt"]]:
                assert not re.search(r"\bBird\b", json.dumps(content, ensure_ascii=False)), lesson["id"]
        for question in c.banks[entry["id"]]:
            assert not re.search(r"\bBird\b", json.dumps(question, ensure_ascii=False)), question["id"]


def test_privacy_lesson_asks_where_information_goes(c):
    lesson = c.lesson("usage", "trois-modes")
    activity = next(b for s in lesson["sections"] for b in s["blocks"] if b.get("key") == "mode-picker")
    items = activity["props"]["items"]
    assert {item["answer"] for item in items} == {"online", "local", "secure"}
    for item in items:
        assert all(item["why"][lang].strip() for lang in ("fr", "en"))
    assert {"anssi-2024", "cnil-ia-gen-qr"}.issubset(lesson["sources"])


def test_answers_stay_on_the_server(c):
    """The browser never receives the banks: no bank file under static/, no bank question text in a static file."""
    assert BANK_DIR.parent.name == "web" and ACADEMY_DIR not in BANK_DIR.parents
    static = "".join(p.read_text(encoding="utf-8") for p in ACADEMY_DIR.rglob("*.json") if "img" not in p.parts)
    for qs in c.banks.values():
        for q in qs:
            assert q["q"]["fr"] not in static and q["why"]["fr"] not in static, q["id"]


def test_course_one_is_the_reference(c):
    course = c.courses["decouvrir"]
    assert 5 <= len(course["lessons"]) <= 8
    for les in course["lessons"]:
        fr, en = lesson_words(les, "fr"), lesson_words(les, "en")
        assert 700 <= fr <= 1200 and abs(en - fr) / fr <= 0.25, les["id"]  # English is shorter, never thinner
        kinds = {b["kind"] for s in les["sections"] for b in s["blocks"]}
        assert "widget" in kinds or "art" in kinds, les["id"]
    unesco = [
        les for les in course["lessons"] if any(b["kind"] == "unesco" for s in les["sections"] for b in s["blocks"])
    ]
    assert len(unesco) >= len(course["lessons"]) // 2  # the UNESCO thread runs through the course
    bank = c.banks["decouvrir"]
    assert 15 <= len(bank) <= 20 and {q["lesson"] for q in bank} == {les["id"] for les in course["lessons"]}


def test_each_lesson_is_assessed(c):
    course = c.courses["decouvrir"]
    bank = copy.deepcopy(c.banks["decouvrir"])
    removed = course["lessons"][0]["id"]
    for q in bank:
        if q["lesson"] == removed:
            q["lesson"] = course["lessons"][1]["id"]
    assert any("no quiz question for lesson " + removed in issue
               for issue in validate_bank({"questions": bank}, course))


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_compact_glossary_matches_the_public_lessons(c, lang):
    index = json.loads((ACADEMY_DIR / f"glossary-{lang}.json").read_text())
    assert set(index) == set(c.courses)
    for cid, course in c.courses.items():
        for lesson in course["lessons"]:
            assert index[cid][lesson["id"]] == [
                [g["term"][lang], g["def"][lang]] for g in lesson["glossary"]
            ]


def test_known_widgets_and_illustrations():
    keys = widget_keys()
    assert len(keys) >= 40 and {"sort-cards", "timeline", "classifier", "neural-toy", "energy-calc"} <= keys
    arts = art_keys()
    assert {"oiseau-academie", "oiseau-pensif", "oiseau-content", "oiseau-surpris", "chemin-drapeaux"} <= arts


def test_pledges_match_between_server_and_widget():
    js = (ACADEMY_DIR / "widgets" / "dilemma.js").read_text(encoding="utf-8")
    listed = json.loads(re.search(r"export const PLEDGES = (\[[^\]]*\]);", js).group(1))
    assert tuple(listed) == academy.PLEDGES


def test_no_forbidden_mention_in_the_static_academy():
    """Never the base model, a number of cards or where the model runs (CLAUDE.md), in any Academy file."""
    from birds.web.academy_content import FORBIDDEN

    for p in ACADEMY_DIR.rglob("*"):
        if p.suffix in (".js", ".json", ".html", ".css") and "img" not in p.parts:
            m = FORBIDDEN.search(p.read_text(encoding="utf-8"))
            assert m is None, f"{p.relative_to(ACADEMY_DIR)}: {m and m.group(0)}"


# ------------------------------------------------------------------ the validator catches mistakes


def broken(c: Content, mutate) -> list[str]:
    course = copy.deepcopy(c.courses["decouvrir"])
    mutate(course)
    return validate_course(course, sources=c.sources, widgets=widget_keys(), arts=art_keys())


@pytest.mark.parametrize(
    ("mutate", "expect"),
    [
        (lambda d: d["lessons"][0]["title"].pop("en"), "en"),
        (lambda d: d["lessons"][0]["sections"][0]["blocks"].append({"kind": "widget", "key": "nope", "props": {}}), "nope"),
        (lambda d: d["lessons"][0]["sections"][0]["blocks"].append({"kind": "video", "text": {"fr": "a", "en": "b"}}), "video"),
        (lambda d: d["lessons"][0].update(art="inconnue"), "inconnue"),
        (lambda d: d["lessons"][0]["sources"].append("pas-une-source"), "pas-une-source"),
        (lambda d: d["lessons"][0]["check"][0].update(answer=9), "answer"),
        (lambda d: d["lessons"][0]["sections"][0]["blocks"].insert(0, {"kind": "p", "text": {"fr": "<b>gras</b>", "en": "x"}}), "html"),
        (lambda d: d["lessons"][0]["sections"][0]["blocks"].insert(0, {"kind": "p", "text": {"fr": "Bird tourne sur 8 GPU.", "en": "x"}}), "forbidden"),
        (lambda d: d["lessons"][0]["sections"][0]["blocks"].insert(0, {"kind": "p", "text": {"fr": "Voir https://exemple.fr", "en": "x"}}), "address"),
        (lambda d: d["lessons"].append(copy.deepcopy(d["lessons"][0])), "repeated"),
    ],
)  # fmt: skip
def test_validator_refuses_broken_courses(c, mutate, expect):
    problems = broken(c, mutate)
    assert problems, expect
    assert any(expect.lower() in p.lower() for p in problems), problems


def test_validator_refuses_a_broken_bank(c):
    bank = {"questions": copy.deepcopy(c.banks["decouvrir"])}
    bank["questions"][0]["lesson"] = "inexistante"
    bank["questions"][1]["id"] = "autre-q01"
    bank["questions"][2]["answer"] = 7
    problems = validate_bank(bank, c.courses["decouvrir"])
    assert len(problems) >= 3, problems
