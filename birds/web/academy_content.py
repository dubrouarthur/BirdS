"""Bird Academy content: loading and validation of the course files, the server bank and the catalogue.

docs/ACADEMY.md § 7. Content is data: ``static/academy/courses/<id>.json`` (one file per course, French and English
side by side), ``static/academy/sources.json`` (one table of sources), ``static/academy/plan.json`` (the eight courses
in order, written or not yet) and, never served, ``birds/web/academy_bank/<id>.json`` (the course quiz
questions with their answers). ``validate_course`` / ``validate_bank`` return every problem as a readable line;
``scripts/academy_build.py`` generates the catalogue, practice prompts and localised glossary indexes.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
ACADEMY_DIR = HERE / "static" / "academy"
COURSE_DIR = ACADEMY_DIR / "courses"
BANK_DIR = HERE / "academy_bank"
WIDGET_INDEX = ACADEMY_DIR / "widgets" / "index.js"
IMG_MANIFEST = ACADEMY_DIR / "img" / "manifest.json"

ID = re.compile(r"^[a-z0-9-]{2,24}$")
RESERVED = frozenset({"examen", "exam", "certificat", "certificate", "glossaire", "glossary", "static", "api"})
BLOCKS = frozenset({"p", "list", "figure", "tip", "unesco", "quote", "widget", "art"})
MOODS = frozenset({"neutral", "thinking", "happy", "surprised"})
BRAND = {"fr": "Rapprocher les besoins de l'énergie disponible", "en": "Bringing needs closer to available energy"}
# never in Academy content (CLAUDE.md): Bird's base model or any model family that could be read as it, hardware
# counts or references, where the model runs, the energy of Bird's training
FORBIDDEN = re.compile(
    r"\b(qwen|llama|gemma|deepseek)\b|\b[HAB]100\b|\bH200\b|\bB200\b|\bRTX\b|"
    r"\d+\s*(GPU|cartes? graphiques?|graphics cards?)\b|"
    r"modèle de base de Bird|Bird'?s base model|Bird (est|is) (hébergé|hosted)|Bird tourne (à|en|chez|dans)\b|"
    r"Bird runs (in|at|on servers)|énergie d'entraînement de Bird|energy of training Bird|Bird'?s training energy",
    re.I,
)
HTML = re.compile(r"<\s*/?\s*[a-zA-Z!]")
URL = re.compile(r"https?://|www\.", re.I)
WORDS = re.compile(r"[\wÀ-ÿ’'-]+", re.U)
LIMITS = {"lessons": (5, 8), "sections": (4, 8), "takeaways": (3, 5), "glossary": (4, 8), "check": (3, 5),
          "choices": (2, 5), "words": (700, 1200), "bank": (15, 20), "try": 400}  # fmt: skip
QUIZ_SIZE, QUIZ_PASS = 10, 0.7
# Historical receipts in synchronised progress can still carry the retired standalone exam.
EXAM_SIZE, EXAM_PASS = 30, 0.8


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def is_l(value: object) -> bool:
    return isinstance(value, dict) and set(value) == {"fr", "en"}


def L_ok(value: object) -> bool:
    return is_l(value) and all(isinstance(value[k], str) and value[k].strip() for k in ("fr", "en"))


def strings(value: object):
    """Every string of a JSON value (keys excluded)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def _l_problems(value: object, where: str):
    """Any object with a "fr" or "en" key is a translated text: both, non-empty, nothing else."""
    if isinstance(value, dict):
        if "fr" in value or "en" in value:
            if not L_ok(value):
                yield f"{where}: translated text needs non-empty fr and en, nothing else"
            return
        for k, v in value.items():
            yield from _l_problems(v, f"{where}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _l_problems(v, f"{where}[{i}]")


def widget_keys(path: Path = WIDGET_INDEX) -> frozenset[str]:
    """The keys of the widget registry (``widgets/index.js``: one ``"key": () => import(...)`` per line)."""
    if not path.is_file():
        return frozenset()
    return frozenset(re.findall(r'^\s*"([a-z0-9-]+)":\s*\(\)\s*=>', path.read_text(encoding="utf-8"), re.M))


def art_keys(path: Path = IMG_MANIFEST) -> frozenset[str]:
    """Illustrations a lesson may name: those on disk and those still to generate (shown with their stand-in)."""
    if not path.is_file():
        return frozenset()
    m = read_json(path)
    return frozenset([i["name"] for i in m.get("images", [])] + [p["name"] for p in m.get("pending_generation", [])])


def count_words(text: str) -> int:
    return len(WORDS.findall(text))


def lesson_words(lesson: dict, lang: str) -> int:
    """Words of explanation of a lesson (its sections: paragraphs, lists, figures, tips, UNESCO boxes, quotes)."""
    n = 0
    for sec in lesson.get("sections", []):
        n += count_words(sec.get("title", {}).get(lang, ""))
        for b in sec.get("blocks", []):
            for k in ("text", "caption", "value"):
                if is_l(b.get(k)):
                    n += count_words(b[k][lang])
            for item in b.get("items", []) if b.get("kind") == "list" else []:
                if is_l(item):
                    n += count_words(item[lang])
    return n


def _range(name: str, items: object, where: str):
    lo, hi = LIMITS[name]
    if not isinstance(items, list) or not lo <= len(items) <= hi:
        yield f"{where}: {name} needs {lo} to {hi} entries"


def validate_course(data: dict, *, sources: dict, widgets: frozenset[str], arts: frozenset[str]) -> list[str]:
    """Every problem of one course file (empty: valid). docs/ACADEMY.md § 7."""
    out: list[str] = []
    cid = data.get("id")
    if not isinstance(cid, str) or not ID.match(cid) or cid in RESERVED:
        return [f"course id {cid!r}: lower-case letters, digits and hyphens, 2-24, not a reserved word"]
    w = cid
    out += list(_l_problems(data, w))
    for k in ("title", "lead"):
        if not L_ok(data.get(k)):
            out.append(f"{w}.{k}: translated text required")
    if not isinstance(data.get("order"), int) or not 1 <= data["order"] <= 20:
        out.append(f"{w}.order: an integer 1-20")
    if data.get("level") not in (1, 2, 3):
        out.append(f"{w}.level: 1, 2 or 3")
    if data.get("hero") not in arts:
        out.append(f"{w}.hero: unknown illustration {data.get('hero')!r}")
    lessons = data.get("lessons")
    out += list(_range("lessons", lessons, w))
    seen: set[str] = set()
    for i, les in enumerate(lessons if isinstance(lessons, list) else []):
        lid = les.get("id")
        lw = f"{w}.{lid or i}"
        if not isinstance(lid, str) or not ID.match(lid) or lid in seen:
            out.append(f"{lw}: lesson id missing, malformed or repeated")
        seen.add(str(lid))
        for k in ("title", "goal"):
            if not L_ok(les.get(k)):
                out.append(f"{lw}.{k}: translated text required")
        if not isinstance(les.get("minutes"), int) or not 5 <= les["minutes"] <= 20:
            out.append(f"{lw}.minutes: an integer 5-20")
        if les.get("art") not in arts:
            out.append(f"{lw}.art: unknown illustration {les.get('art')!r}")
        if not (les.get("checked") is None or re.fullmatch(r"20\d\d-\d\d", str(les.get("checked")))):
            out.append(f"{lw}.checked: null or YYYY-MM")
        out += list(_range("sections", les.get("sections"), lw))
        n_widgets = 0
        for j, sec in enumerate(les.get("sections") or []):
            sw = f"{lw}.sections[{j}]"
            if not L_ok(sec.get("title")):
                out.append(f"{sw}.title: translated text required")
            blocks = sec.get("blocks")
            if not isinstance(blocks, list) or not blocks:
                out.append(f"{sw}.blocks: at least one")
                continue
            for b in blocks:
                kind = b.get("kind")
                bw = f"{sw}.{kind}"
                if kind not in BLOCKS:
                    out.append(f"{sw}: unknown block kind {kind!r}")
                elif kind in ("p", "tip", "unesco", "quote") and not L_ok(b.get("text")):
                    out.append(f"{bw}: text required")
                elif kind == "list" and (not isinstance(b.get("items"), list) or not 2 <= len(b["items"]) <= 8
                                         or not all(L_ok(x) for x in b["items"])):  # fmt: skip
                    out.append(f"{bw}: 2-8 translated items")
                elif kind == "figure":
                    if not (L_ok(b.get("value")) and L_ok(b.get("caption"))):
                        out.append(f"{bw}: value and caption required")
                    if b.get("source") not in sources:
                        out.append(f"{bw}: every figure names a source of sources.json ({b.get('source')!r})")
                elif kind == "tip" and b.get("mood", "neutral") not in MOODS:
                    out.append(f"{bw}: mood is one of {sorted(MOODS)}")
                elif kind == "unesco" and not (isinstance(b.get("principle"), int) and 0 <= b["principle"] <= 10):
                    out.append(f"{bw}: principle 0 (values) or 1-10")
                elif kind == "quote" and b.get("source") not in sources:
                    out.append(f"{bw}: a quote names its source")
                elif kind == "widget":
                    n_widgets += 1
                    if b.get("key") not in widgets:
                        out.append(f"{bw}: unknown widget {b.get('key')!r}")
                    if not isinstance(b.get("props", {}), dict):
                        out.append(f"{bw}: props is an object")
                elif kind == "art" and b.get("key") not in arts:
                    out.append(f"{bw}: unknown illustration {b.get('key')!r}")
        if n_widgets < 1:
            out.append(f"{lw}: every lesson has its interactive (a widget block)")
        out += list(_range("takeaways", les.get("takeaways"), lw + ".takeaways"))
        out += [f"{lw}.takeaways: translated" for x in les.get("takeaways") or [] if not L_ok(x)]
        out += list(_range("glossary", les.get("glossary"), lw + ".glossary"))
        out += [f"{lw}.glossary: term and def" for g in les.get("glossary") or []
                if not (L_ok(g.get("term")) and L_ok(g.get("def")))]  # fmt: skip
        out += list(_range("check", les.get("check"), lw + ".check"))
        for k, q in enumerate(les.get("check") or []):
            out += [f"{lw}.check[{k}]: {p}" for p in question_problems(q)]
        tri = les.get("tryIt")
        if not L_ok(tri):
            out.append(f"{lw}.tryIt: translated text required")
        else:
            for lang in ("fr", "en"):
                if len(tri[lang]) > LIMITS["try"] or URL.search(tri[lang]):
                    out.append(f"{lw}.tryIt.{lang}: at most {LIMITS['try']} characters, no address")
        srcs = les.get("sources")
        if not isinstance(srcs, list) or not srcs or any(s not in sources for s in srcs):
            out.append(f"{lw}.sources: at least one, each in sources.json ({srcs!r})")
        fr, en = lesson_words(les, "fr"), lesson_words(les, "en")
        lo, hi = LIMITS["words"]
        if not lo <= fr <= hi:
            out.append(f"{lw}: {fr} words of explanation in French, {lo}-{hi} required")
        if fr and abs(en - fr) / fr > 0.25:
            out.append(f"{lw}: {en} words in English for {fr} in French (more than 25 % apart)")
    for text in strings(data):
        if HTML.search(text):
            out.append(f"{w}: no HTML in texts ({text[:60]!r})")
        if FORBIDDEN.search(text):
            out.append(f"{w}: forbidden wording {FORBIDDEN.search(text).group(0)!r} ({text[:60]!r})")
        if URL.search(text):
            out.append(f"{w}: no web address in texts, cite a source id instead ({text[:60]!r})")
    return out


def question_problems(q: dict) -> list[str]:
    out = []
    if not L_ok(q.get("q")):
        out.append("q: translated text required")
    ch = q.get("choices")
    lo, hi = LIMITS["choices"]
    if not isinstance(ch, list) or not lo <= len(ch) <= hi or not all(L_ok(c) for c in ch):
        out.append(f"choices: {lo}-{hi} translated choices")
    elif not isinstance(q.get("answer"), int) or not 0 <= q["answer"] < len(ch):
        out.append("answer: the index of a choice")
    if not L_ok(q.get("why")):
        out.append("why: every question explains its answer")
    return out


def validate_bank(bank: dict, course: dict) -> list[str]:
    cid = course["id"]
    qs = bank.get("questions")
    out = list(_range("bank", qs, f"bank {cid}"))
    lessons = {les["id"] for les in course.get("lessons", [])}
    ids: set[str] = set()
    for i, q in enumerate(qs or []):
        qid = q.get("id")
        w = f"bank {cid}[{qid or i}]"
        if not isinstance(qid, str) or not re.fullmatch(rf"{re.escape(cid)}-q\d\d", qid) or qid in ids:
            out.append(f"{w}: id « {cid}-qNN », unique")
        ids.add(str(qid))
        out += [f"{w}: {p}" for p in question_problems(q)]
        if q.get("lesson") not in lessons:
            out.append(f"{w}: lesson {q.get('lesson')!r} is not a lesson of the course")
        for text in strings(q):
            if FORBIDDEN.search(text) or HTML.search(text):
                out.append(f"{w}: forbidden wording or HTML")
    for lid in sorted(lessons - {q.get("lesson") for q in qs or []}):
        out.append(f"bank {cid}: no quiz question for lesson {lid}")
    return out


def validate_sources(sources: dict) -> list[str]:
    out = []
    for sid, s in sources.items():
        if not ID.match(sid.replace("_", "-")) and not re.fullmatch(r"[a-z0-9-]{2,32}", sid):
            out.append(f"source {sid}: malformed id")
        if not isinstance(s.get("title"), str) or not s["title"].strip():
            out.append(f"source {sid}: title")
        if not isinstance(s.get("publisher"), str) or not s["publisher"].strip():
            out.append(f"source {sid}: publisher")
        url = s.get("url")
        if not (isinstance(url, str) and (url.startswith("https://") or url.startswith("/"))):
            out.append(f"source {sid}: an https:// address (or a page of Bird)")
        if not L_ok(s.get("licence")):
            out.append(f"source {sid}: licence or reuse terms, in both languages")
        if s.get("status") not in ("verified", "to-check"):
            out.append(f"source {sid}: status verified or to-check")
    return out


# ------------------------------------------------------------------ loading


class Content:
    """The plan, the written courses, their banks and the sources, read once (files are part of the deployment)."""

    def __init__(self, academy_dir: Path = ACADEMY_DIR, bank_dir: Path = BANK_DIR):
        self.dir, self.bank_dir = academy_dir, bank_dir
        self.plan = read_json(academy_dir / "plan.json")
        self.sources = read_json(academy_dir / "sources.json")
        self.courses: dict[str, dict] = {}
        self.banks: dict[str, list[dict]] = {}
        for entry in self.plan["courses"]:
            path = academy_dir / "courses" / f"{entry['id']}.json"
            if path.is_file():
                self.courses[entry["id"]] = read_json(path)
            bank = bank_dir / f"{entry['id']}.json"
            if bank.is_file():
                self.banks[entry["id"]] = read_json(bank)["questions"]

    @property
    def plan_ids(self) -> list[str]:
        return [c["id"] for c in self.plan["courses"]]

    def lesson(self, cid: str, lid: str) -> dict | None:
        return next((x for x in self.courses.get(cid, {}).get("lessons", []) if x["id"] == lid), None)

    def quiz_open(self, cid: str) -> bool:
        return cid in self.courses and len(self.banks.get(cid, [])) >= QUIZ_SIZE

    @property
    def certificate_open(self) -> bool:
        """The full certificate needs a quiz for every planned course."""
        return bool(self.plan_ids) and all(self.quiz_open(c) for c in self.plan_ids)

    def catalog(self) -> dict:
        out = []
        for entry in sorted(self.plan["courses"], key=lambda c: c["order"]):
            c = self.courses.get(entry["id"])
            row = {**entry, "published": c is not None, "quiz": self.quiz_open(entry["id"])}
            if c:
                row["minutes"] = sum(les["minutes"] for les in c["lessons"])
                row["lessons"] = [{"id": les["id"], "title": les["title"], "minutes": les["minutes"],
                                   "art": les["art"]} for les in c["lessons"]]  # fmt: skip
            out.append(row)
        return {"v": 2, "courses": out, "certificate": {"open": self.certificate_open},
                "quiz": {"size": QUIZ_SIZE, "pass": QUIZ_PASS}}  # fmt: skip

    def glossary(self, lang: str) -> dict:
        """Only term/definition pairs. Titles and deep links are already in the public catalogue."""
        return {
            cid: {
                lesson["id"]: [[g["term"][lang], g["def"][lang]] for g in lesson["glossary"]]
                for lesson in self.courses[cid]["lessons"]
            }
            for cid in self.plan_ids if cid in self.courses
        }

    def prompts(self) -> dict:
        return {f"{cid}.{les['id']}": les["tryIt"] for cid, c in self.courses.items() for les in c["lessons"]}

    def problems(self) -> list[str]:
        widgets, arts = widget_keys(), art_keys()
        out = validate_sources(self.sources)
        ids = self.plan_ids
        if len(ids) != len(set(ids)) or any(not ID.match(i) or i in RESERVED for i in ids):
            out.append("plan.json: course ids unique and well formed")
        for entry in self.plan["courses"]:
            if not (L_ok(entry.get("title")) and L_ok(entry.get("lead")) and entry.get("hero") in arts):
                out.append(f"plan.json {entry.get('id')}: title, lead and a known hero")
        for cid, c in self.courses.items():
            if c.get("id") != cid:
                out.append(f"courses/{cid}.json: its id is {c.get('id')!r}")
            out += validate_course(c, sources=self.sources, widgets=widgets, arts=arts)
            entry = next(e for e in self.plan["courses"] if e["id"] == cid)
            if c.get("order") != entry["order"] or c.get("hero") != entry["hero"]:
                out.append(f"courses/{cid}.json: order and hero as in plan.json")
            if cid in self.banks:
                out += validate_bank({"questions": self.banks[cid]}, c)
            else:
                out.append(f"academy_bank/{cid}.json: every written course has its server bank")
        for cid in self.banks:
            if cid not in self.courses:
                out.append(f"academy_bank/{cid}.json: no course file for this bank")
        if "consomme" in self.courses:
            text = " ".join(strings(self.courses["consomme"]))
            if BRAND["fr"] not in text or BRAND["en"] not in text:
                out.append("consomme: the brand line, in French and English")
        return out


@lru_cache(maxsize=1)
def content() -> Content:
    return Content()
