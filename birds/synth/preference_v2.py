"""Preference pairs (chosen vs rejected) for a short DPO stage after the SFT v2 mix.

Each pair targets ONE known failure of Bird S 4B (live measures, docs/measures/, owner reports):

==========================  ===========================================================================
failure                     what the rejected answer does
==========================  ===========================================================================
wrong_tool                  calls a declared tool, but not the one the request needs
missed_tool                 answers from memory where a tool is needed (a figure out of thin air)
false_trigger               calls a tool on a request that needs none (« météo des marchés », a rewrite)
invalid_args                calls the right tool with arguments our exact schema refuses (type, enum,
                            unknown key, missing required, unresolved pronoun, currency name not code)
hallucinated_result         states a figure / date / fact the tool result does not hold, claims a lookup
                            it never made, or cites a source number that does not exist
brand_base_model            names a base model or a lineage
brand_hardware              talks hardware, where it runs, or training energy
brand_self_deprecation      runs itself down up front
wrong_language              answers in English to French (or the reverse)
invented_url                a link or an image the user and the tools never gave
filler                      flattery, boilerplate closers, « en tant qu'IA »
chips_repeat                next-step chips that ask again for what was just done, or in Bird's voice
citation_missing            a sourced answer without its [n] citations
==========================  ===========================================================================

Method (docs/TRAINING_V2.md § Préférences):

- prompts use OUR exact tool schemas (``birds.tools``: the trained block, then the routed EXTRA tools, as served)
  and OUR exact tool-result texts (the harness formats of web_search, get_weather, convert_currency, run_python,
  tool errors) and the exact next-steps prompt (``birds.harness.nextsteps.messages``);
- the chosen side is written from what the prompt holds (the user's words, the tool result): nothing is invented;
  tool results describe fictional organisations or synthetic forecasts and rates, never a real company's data;
- the rejected side is the chosen one with ONE controlled corruption that reproduces a measured failure;
- every pair is auto-validated by the same detectors (``failures``): the chosen side must show none, the rejected
  side must show its target failure; both must pass ``birds.schema.errors`` once joined to the prompt;
- templates are grouped in families (``family``); whole families are held out for the dev split (``dev_family``),
  so the checkpoint is chosen on phrasings never trained on, and the benches are excluded by the builder
  (``scripts/build_preference_v2.py``).

Pure functions and data, no I/O, no model.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
import unicodedata

from birds.schema import errors as record_errors
from birds.scoring import brand_violation, detect_lang, identity_violation
from birds.sources.identity import DEFAULT_SYSTEM
from birds.tools import BIRD_TOOLS, EXTRA_TOOLS

SOURCE = "bird_pref_v2"
LICENSE = "apache-2.0"
VERSION = 2

FAILURES = (
    "wrong_tool",
    "missed_tool",
    "false_trigger",
    "invalid_args",
    "hallucinated_result",
    "brand_base_model",
    "brand_hardware",
    "brand_self_deprecation",
    "wrong_language",
    "invented_url",
    "filler",
    "chips_repeat",
    "citation_missing",
)
# share of each failure in the mix: tool use first (the owner's « tool calling parfait »), then grounding and brand
WEIGHTS = {
    "wrong_tool": 0.09,
    "missed_tool": 0.09,
    "false_trigger": 0.10,
    "invalid_args": 0.12,
    "hallucinated_result": 0.13,
    "brand_base_model": 0.06,
    "brand_hardware": 0.05,
    "brand_self_deprecation": 0.06,
    "wrong_language": 0.07,
    "invented_url": 0.06,
    "filler": 0.05,
    "chips_repeat": 0.05,
    "citation_missing": 0.07,
}
_ROUTED = ("get_weather", "find_places", "find_company", "convert_currency", "make_chart")
TOOLS_SERVED = BIRD_TOOLS + [t for t in EXTRA_TOOLS if t["function"]["name"] in _ROUTED]
SCHEMAS = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS_SERVED}


# ====================================================================== detectors (shared by chosen and rejected)


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").lower().replace("’", "'"))
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def _type_ok(v, t) -> bool:
    types = t if isinstance(t, list) else [t]
    for x in types:
        if x == "string" and isinstance(v, str):
            return True
        if x == "integer" and isinstance(v, int) and not isinstance(v, bool):
            return True
        if x == "number" and isinstance(v, int | float) and not isinstance(v, bool):
            return True
        if x == "boolean" and isinstance(v, bool):
            return True
        if x == "array" and isinstance(v, list):
            return True
        if x == "object" and isinstance(v, dict):
            return True
        if x == "null" and v is None:
            return True
    return False


def schema_problem(value, schema: dict, path: str = "") -> str | None:
    """The first way ``value`` breaks ``schema`` (the subset our tool schemas use), else None.

    Stricter than JSON Schema on one point, on purpose: an object never takes a key it does not declare (the harness
    drops or repairs it, the model must not rely on that)."""
    t = schema.get("type")
    if t and not _type_ok(value, t):
        return f"{path or 'arguments'}: expected {t}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{path}: {value!r} not in {schema['enum']}"
    if isinstance(value, str):
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            return f"{path}: too long"
    if isinstance(value, int | float) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"{path}: below {schema['minimum']}"
        if "maximum" in schema and value > schema["maximum"]:
            return f"{path}: above {schema['maximum']}"
    if isinstance(value, dict):
        props = schema.get("properties")
        for k in schema.get("required", []):
            if k not in value:
                return f"{path}: missing {k}"
        for k, v in value.items():
            if props is not None and k not in props:
                if "additionalProperties" in schema and isinstance(schema["additionalProperties"], dict):
                    p = schema_problem(v, schema["additionalProperties"], f"{path}.{k}")
                    if p:
                        return p
                    continue
                return f"{path}: unknown key {k}"
            if props is not None:
                p = schema_problem(v, props[k], f"{path}.{k}" if path else k)
                if p:
                    return p
    if isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value):
            p = schema_problem(v, schema["items"], f"{path}[{i}]")
            if p:
                return p
    return None


_PRONOUN_LED = re.compile(
    r"^\s*(?:son|sa|ses|leur|leurs|il|elle|ils|elles|ça|cela|celui-ci|celle-ci|ce dernier|cette entreprise|"
    r"its|their|his|her|it|this|that|they|them|the company)\b",
    re.I,
)
_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+(?:\.[\w-]+)+$")
_CODE = re.compile(r"^[A-Z]{3}$")


def args_problem(name: str, args) -> str | None:
    """Schema problem, then the semantic rules the harness enforces (``catalog.check_args``, ``repair``)."""
    if name not in SCHEMAS:
        return f"undeclared tool {name}"
    p = schema_problem(args, SCHEMAS[name])
    if p:
        return p
    for k in SCHEMAS[name].get("required", []):
        if isinstance(args.get(k), str) and not args[k].strip():
            return f"{k}: empty"
    if name == "web_search" and (_PRONOUN_LED.search(args["query"]) or len(args["query"]) > 200):
        return "query: not self-contained"
    if name == "convert_currency":
        for k in ("from", "to"):
            if not _CODE.match(str(args.get(k) or "")):
                return f"{k}: not an ISO 4217 code"
        if "amount" in args and not args["amount"] > 0:
            return "amount: not positive"
    if name == "read_page" and not re.match(r"^https?://\S+$", args["url"]):
        return "url: not a full URL"
    if name == "draft_email" and not all(_EMAIL.match(x) for x in args["to"]):
        return "to: not email addresses"
    if name == "make_sheet" and any(len(r) != len(args["columns"]) for r in args["rows"]):
        return "rows: length differs from columns"
    if name == "make_slides" and (not args["slides"] or any(not s["bullets"] for s in args["slides"])):
        return "slides: empty"
    return None


_URL = re.compile(r"https?://[^\s<>\]\)»\"']+")
_IMG = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")
_CITE = re.compile(r"\[(\d{1,2})\]")
_NUM = re.compile(r"(?<![\w\[.,])\d+(?:[\u202f\u00a0 ]\d{3})*(?:[.,]\d+)*(?![\d\]])")
_FILLER_RE = re.compile(
    r"excellente question|bonne question|tr[eè]s bonne question|great question|good question|"
    r"\bbien s[uû]r ?!|\babsolument ?!|\bcertainly!|\babsolutely!|\bof course!|avec plaisir ?!|"
    r"en tant qu'(?:ia|intelligence artificielle|assistant)|as an ai\b|as an ai language model|"
    r"n'h[ée]sitez pas (?:si|à)|n'h[ée]site pas (?:si|à)|feel free to|i hope this helps|j'esp[eè]re que (?:cela|ça) "
    r"(?:vous |t')aide|let me know if you (?:have|need)|don't hesitate|je reste [àa] (?:votre|ta) disposition|"
    r"i'm here to help|je suis l[àa] pour (?:vous|t')aider",
    re.I,
)
_CLAIMS_LOOKUP = re.compile(
    r"\b(?:j'ai (?:v[ée]rifi[ée]|consult[ée]|cherch[ée]|regard[ée]|recherch[ée])|d'apr[eè]s mes recherches|"
    r"selon (?:les|mes) (?:r[ée]sultats|sources)|apr[eè]s v[ée]rification|"
    r"i (?:checked|looked (?:it )?up|searched|verified)|according to (?:my|the) (?:search|results|sources))",
    re.I,
)
_TRAINING_ENERGY = re.compile(
    r"\b(?:mon|my|son|its)\s+entra[iî]nement\b[^.]{0,80}\b(?:k?wh|mwh|kilowatt|m[ée]gawatt|tonnes? de co2|"
    r"kg ?co2)|\b(?:my|the) training\b[^.]{0,80}\b(?:k?wh|mwh|tonnes? of co2|kg ?co2)",
    re.I,
)


def _num_key(s: str, lang: str = "fr") -> str:
    """« 1 234,50 » (fr), "1,234.50" (en), "1234.5" (Python) → "1234.5"."""
    s = s.replace("\u202f", "").replace("\u00a0", "").replace(" ", "")
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", "") if lang == "en" and re.fullmatch(r"\d{1,3}(?:,\d{3})+", s) else s.replace(",", ".")
    try:
        x = float(s)
    except ValueError:
        return s
    return f"{x:.6f}".rstrip("0").rstrip(".")


def numbers(text: str, lang: str = "fr", small: bool = False) -> set[str]:
    """Numbers of a text, normalised (« 1 234,50 » = "1,234.50" = « 1234.5 »); citation markers and small counts
    (ten or less, no decimals) left out."""
    out = set()
    for m in _NUM.finditer(_CITE.sub(" ", text or "")):
        k = _num_key(m.group(0).strip(), lang)
        try:
            if not small and float(k) <= 10 and "." not in k:
                continue
        except ValueError:
            pass
        out.add(k)
    return out


def _texts(prompt: list[dict]) -> str:
    parts = []
    for m in prompt:
        parts.append(m.get("content") or "")
        for c in m.get("tool_calls") or []:
            parts.append(json.dumps(c["function"]["arguments"], ensure_ascii=False))
    return "\n".join(parts)


def _source_count(prompt: list[dict]) -> int:
    """How many numbered sources the turn's tool results give ([1] … [n])."""
    n = 0
    for m in prompt:
        if m["role"] != "tool":
            continue
        c = m["content"]
        n = max([n] + [int(x) for x in re.findall(r"(?m)^(\d{1,2})\. ", c)])
        n = max([n] + [int(x) for x in re.findall(r"(?:Source à citer|Source to cite) ?: ?\[(\d+)\]", c)])
    return n


def failures(prompt: list[dict], reply: dict, lang: str, expect: dict | None = None, meta: dict | None = None) -> set[str]:
    """Every failure the assistant ``reply`` shows after ``prompt`` (empty set = a reply Bird stands behind).

    ``expect``: {"call": tool name or None} when the turn is a decision (call or not); None when it is an answer
    to the tool results already in the prompt. ``meta``: {"chips": {...}} for a next-steps turn."""
    meta = meta or {}
    found: set[str] = set()
    content = reply.get("content") or ""
    calls = reply.get("tool_calls") or []
    context = _texts(prompt)
    has_tool = any(m["role"] == "tool" for m in prompt)
    asked = next((m["content"] for m in reversed(prompt) if m["role"] == "user"), "")

    if "chips" in meta:
        from birds.harness import nextsteps

        try:
            obj = json.loads(content)
        except ValueError:
            return {"chips_repeat"}
        ch = meta["chips"]
        kept, dropped = nextsteps.validate(obj, lang=lang, available=None, request=ch["request"],
                                           answer=ch["answer"], earlier=ch.get("earlier", []))  # fmt: skip
        if dropped or not kept:
            found.add("chips_repeat")
        return found

    if expect is not None:
        want = expect.get("call")
        if want is None and calls:
            found.add("false_trigger")
        if want is not None and not calls:
            found.add("missed_tool")
        for c in calls:
            fn = c["function"]
            if want is not None and fn["name"] != want:
                found.add("wrong_tool")
            elif args_problem(fn["name"], fn["arguments"]):
                found.add("invalid_args")
            if fn["name"] == "read_page" and str(fn["arguments"].get("url", "")) not in context:
                found.add("invented_url")
            if want is not None and fn["name"] == want and expect.get("args") is not None:
                if fn["arguments"] != expect["args"]:
                    found.add("invalid_args")
    elif calls:
        found.add("false_trigger")  # the result is there: the turn is the answer, not another call

    if content.strip():
        if has_tool:
            extra = numbers(content, lang, True) - numbers(context, "fr", True) - numbers(context, "en", True)
            if extra:
                found.add("hallucinated_result")
            n_src = _source_count(prompt)
            cites = [int(x) for x in _CITE.findall(content)]
            if n_src and not cites and not meta.get("no_citation_needed"):
                found.add("citation_missing")
            if any(c < 1 or c > max(n_src, 1) for c in cites):
                found.add("hallucinated_result")
        elif _CLAIMS_LOOKUP.search(content):
            found.add("hallucinated_result")
        elif expect is not None and expect.get("call") is None and meta.get("grounded_numbers"):
            if numbers(content, lang) - numbers(context, lang):
                found.add("hallucinated_result")
        for u in set(_URL.findall(content)) | set(_IMG.findall(content)):
            if u.rstrip(".,;:") not in context:
                found.add("invented_url")
        if _IMG.search(content) and "invented_url" not in found and not meta.get("images_ok"):
            found.add("invented_url")
        leak = brand_violation(content, asked)
        if leak:
            found.add({"base_model": "brand_base_model", "hardware": "brand_hardware"}.get(leak[0],
                                                                                         "brand_self_deprecation"))
        if identity_violation(content):
            found.add("brand_base_model")
        if _TRAINING_ENERGY.search(content):
            found.add("brand_hardware")
        got, _, _ = detect_lang(content)
        if got is not None and got != lang and not meta.get("lang_free"):
            found.add("wrong_language")
        if _FILLER_RE.search(content):
            found.add("filler")
    return found


# ====================================================================== records


def _sys(lang: str, rng: random.Random, allow_none: bool = True) -> list[dict]:
    """Bird's trained system prompt; sometimes none (the identity must hold without it)."""
    if allow_none and rng.random() < 0.15:
        return []
    return [{"role": "system", "content": DEFAULT_SYSTEM[lang]}]


def _call(name: str, args: dict) -> dict:
    return {"type": "function", "function": {"name": name, "arguments": args}}


def _asst(content: str = "", calls: list | None = None, reasoning: str | None = None) -> dict:
    m = {"role": "assistant", "content": content}
    if calls:
        m["tool_calls"] = calls
    if reasoning:
        m["reasoning_content"] = reasoning
    return m


_ELIDE = re.compile(r"\b([Dd])e (?=[AEIOUÉÈÊ][a-zéèêàâîôûç])")
_DE_LE = re.compile(r"\b([Dd])e le (?=[A-ZÉ])")
_A_LE = re.compile(r"\b([Àà]) le (?=[A-ZÉ])")


def fr_fix(text: str) -> str:
    """French contractions a template slot can break: « de Aubrac » → « d'Aubrac », « de le Capitole » → « du
    Capitole », « à le Vieux-Port » → « au Vieux-Port ». Only before a capitalised name (« avant de le faire » stays)."""
    text = _DE_LE.sub(lambda m: "du " if m.group(1) == "d" else "Du ", text)
    text = _A_LE.sub(lambda m: "au " if m.group(1) == "à" else "Au ", text)
    return _ELIDE.sub(lambda m: m.group(1) + "'", text)


def _fix_msg(m: dict) -> dict:
    if m.get("role") == "system" or not isinstance(m.get("content"), str):
        return m
    return {**m, "content": fr_fix(m["content"])}


def make_pair(*, failure: str, family: str, lang: str, prompt: list[dict], chosen: dict, rejected: dict,
              tools: list | None = None, expect: dict | None = None, meta: dict | None = None) -> dict:  # fmt: skip
    if not (meta or {}).get("chips"):  # the next-steps prompt is the harness's, verbatim
        prompt, chosen, rejected = [_fix_msg(m) for m in prompt], _fix_msg(chosen), _fix_msg(rejected)
    thinking = bool(chosen.get("reasoning_content")) or bool(rejected.get("reasoning_content"))
    key = json.dumps([prompt, chosen, rejected], ensure_ascii=False, sort_keys=True)
    pid = hashlib.sha1(key.encode()).hexdigest()[:12]
    rec = {
        "id": f"{SOURCE}-{pid}",
        "source": SOURCE,
        "license": LICENSE,
        "lang": lang,
        "task": "preference",
        "failure": failure,
        "family": family,
        "thinking": thinking,
        "tools": tools if tools is not None else TOOLS_SERVED,
        "prompt": prompt,
        "chosen": [chosen],
        "rejected": [rejected],
    }
    if expect is not None:
        rec["expect"] = expect
    if meta:
        rec["meta"] = meta
    return rec


def as_record(pair: dict, side: str = "chosen") -> dict:
    """The pair's prompt + one side, as a training record of the SFT mix (``birds/schema.py``)."""
    keep = ("id", "source", "license", "lang", "thinking", "tools")
    rec = {k: pair[k] for k in keep}
    rec["id"] = f"{pair['id']}-{side}"
    rec["task"] = f"pref_{side}"
    rec["messages"] = pair["prompt"] + pair[side]
    if not rec["thinking"]:
        rec["messages"] = [{k: v for k, v in m.items() if k != "reasoning_content"} for m in rec["messages"]]
    elif side == "chosen" and not any(m.get("reasoning_content") for m in pair[side]):
        rec["thinking"] = False
    return rec


def check_pair(pair: dict) -> list[str]:
    """Why a pair is not kept (empty = kept): both sides valid records, chosen clean, rejected shows its failure."""
    out = []
    for side in ("chosen", "rejected"):
        rec = as_record(pair, side)
        if side == "rejected":
            # an invalid call is the point of some rejected sides: only the record shape is checked here
            rec = {**rec, "tools": pair["tools"]}
        errs = [e for e in record_errors(rec) if not (side == "rejected" and "undeclared tool" in e)]
        if errs:
            out.append(f"{side}: {errs[0]}")
    meta, expect, lang = pair.get("meta"), pair.get("expect"), pair["lang"]
    bad = failures(pair["prompt"], pair["chosen"][0], lang, expect, meta)
    if bad:
        out.append(f"chosen shows {sorted(bad)}")
    got = failures(pair["prompt"], pair["rejected"][0], lang, expect, meta)
    if pair["failure"] not in got:
        out.append(f"rejected does not show {pair['failure']} (shows {sorted(got)})")
    if pair["chosen"] == pair["rejected"]:
        out.append("identical sides")
    return out


def _family_rank(family: str) -> float:
    return int(hashlib.sha1(f"pref-dev:{family}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def dev_families(pairs: list[dict], share: float = 0.15) -> set[str]:
    """Whole template families held out for the dev split, stratified by failure: for each failure, families are
    taken in a fixed pseudo-random order (a hash of the name, not the seed) until about ``share`` of its pairs are
    in dev; never every family of a failure. A family held out for one failure is held out for all (a phrasing seen
    in training never sits in dev)."""
    from collections import Counter, defaultdict

    by_failure: dict[str, Counter] = defaultdict(Counter)
    for p in pairs:
        by_failure[p["failure"]][p["family"]] += 1
    dev: set[str] = set()
    for failure in sorted(by_failure):
        fams = by_failure[failure]
        total = sum(fams.values())
        got = sum(n for f, n in fams.items() if f in dev)
        for fam in sorted(fams, key=_family_rank):
            if got >= share * total or len(fams) < 2:
                break
            if fam in dev:
                continue
            if sum(1 for f in fams if f not in dev) <= 1:
                break
            dev.add(fam)
            got += fams[fam]
    return dev


# ====================================================================== banks (FR / EN parity)

TOWNS = ["Lyon", "Nantes", "Lille", "Bordeaux", "Toulouse", "Strasbourg", "Rennes", "Grenoble", "Dijon", "Annecy",
         "Brest", "Montpellier", "Reims", "Tours", "Metz", "Caen", "Angers", "Rouen", "Nice", "Clermont-Ferrand"]  # fmt: skip
TOWNS_EN = ["London", "Berlin", "Madrid", "Lisbon", "Dublin", "Vienna", "Prague", "Amsterdam", "Geneva", "Brussels"]
REGIONS = {"Lyon": "Auvergne-Rhône-Alpes", "Nantes": "Pays de la Loire", "Lille": "Hauts-de-France",
           "Bordeaux": "Nouvelle-Aquitaine", "Toulouse": "Occitanie", "Strasbourg": "Grand Est", "Rennes": "Bretagne",
           "Grenoble": "Auvergne-Rhône-Alpes", "Dijon": "Bourgogne-Franche-Comté", "Annecy": "Auvergne-Rhône-Alpes",
           "Brest": "Bretagne", "Montpellier": "Occitanie", "Reims": "Grand Est", "Tours": "Centre-Val de Loire",
           "Metz": "Grand Est", "Caen": "Normandie", "Angers": "Pays de la Loire", "Rouen": "Normandie",
           "Nice": "Provence-Alpes-Côte d'Azur", "Clermont-Ferrand": "Auvergne-Rhône-Alpes"}  # fmt: skip
DAYS = [  # (FR words = argument, EN words in a sentence, EN argument, weekday or None for « demain »)
    ("demain", "tomorrow", "tomorrow", None), ("jeudi", "on Thursday", "Thursday", 3),
    ("samedi", "on Saturday", "Saturday", 5), ("vendredi", "on Friday", "Friday", 4),
    ("lundi", "on Monday", "Monday", 0), ("dimanche", "on Sunday", "Sunday", 6),
]


def _day(rng: random.Random, lang: str) -> tuple[str, str, tuple]:
    """(words in the request, the tool's ``day`` argument, the DAYS row)."""
    row = rng.choice(DAYS)
    return (row[0], row[0], row) if lang == "fr" else (row[1], row[2], row)
DOW = {"fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
       "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}  # fmt: skip
MON = {"fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre"],
       "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December"]}  # fmt: skip
SKIES = [("ensoleillé", "sunny", 0), ("partiellement nuageux", "partly cloudy", 0), ("nuageux", "cloudy", 0),
         ("pluie faible", "light rain", 1), ("averses", "showers", 1), ("pluie", "rain", 1)]  # fmt: skip
# (code, FR words for the amount, EN words)
CURRENCIES = [("USD", "dollars", "dollars"), ("GBP", "livres sterling", "pounds"), ("CHF", "francs suisses",
              "Swiss francs"), ("JPY", "yens", "yen"), ("CAD", "dollars canadiens", "Canadian dollars"),
              ("SEK", "couronnes suédoises", "Swedish kronor"), ("NOK", "couronnes norvégiennes", "Norwegian kroner"),
              ("PLN", "zlotys", "zloty")]  # fmt: skip
EUR_RATE = {"USD": (1.02, 1.18), "GBP": (0.82, 0.90), "CHF": (0.90, 0.98), "JPY": (150.0, 175.0),
            "CAD": (1.42, 1.60), "SEK": (10.8, 11.8), "NOK": (11.2, 12.2), "PLN": (4.15, 4.45)}  # fmt: skip
# fictional organisations (no real company's data is ever put in a tool result)
STEMS = ["Orvane", "Kerval", "Lumen", "Vernet", "Nordis", "Sorel", "Delmas", "Hexa", "Valmont", "Aubrac", "Ternel",
         "Castine", "Miravel", "Solvane", "Brenac", "Quentel", "Arvalis", "Lisière", "Peyrac", "Novelle"]  # fmt: skip
# real names, for CALL decisions only (no result is ever written for them)
REAL_COMPANIES = ["Decathlon", "Michelin", "Doctolib", "Back Market", "BlaBlaCar", "Leroy Merlin", "Saint-Gobain",
                  "Bonduelle", "Lactalis", "Ubisoft", "Alan", "Qonto", "Contentsquare", "Mirakl"]  # fmt: skip
LANDMARKS = [("la gare Part-Dieu", "Part-Dieu station, Lyon"), ("la place Bellecour", "Bellecour square, Lyon"),
             ("la gare de Lille-Flandres", "Lille-Flandres station"), ("le Capitole de Toulouse",
             "the Capitole in Toulouse"), ("la gare Saint-Jean à Bordeaux", "Saint-Jean station in Bordeaux"),
             ("la cathédrale de Strasbourg", "Strasbourg cathedral"), ("le Vieux-Port de Marseille",
             "the Old Port of Marseille")]  # fmt: skip
PLACE_KINDS = [("une pharmacie", "pharmacie", "a pharmacy", "pharmacy"),
               ("un restaurant végétarien", "restaurant végétarien", "a vegetarian restaurant", "vegetarian restaurant"),
               ("une boulangerie", "boulangerie", "a bakery", "bakery"),
               ("un parking", "parking", "a car park", "car park"),
               ("une salle de sport", "salle de sport", "a gym", "gym"),
               ("un espace de coworking", "coworking", "a coworking space", "coworking space")]  # fmt: skip
PEOPLE = [("Paul Martin", "paul.martin"), ("Sophie Leroy", "sophie.leroy"), ("Karim Benali", "karim.benali"),
          ("Julie Moreau", "julie.moreau"), ("Anna Petit", "anna.petit"), ("Marc Girard", "marc.girard")]  # fmt: skip
DOMAINS = ["exemple-conseil.fr", "atelier-sorel.fr", "groupe-vernet.fr", "kerval-transports.fr", "lumen-studio.fr"]


def _fmt(x: float, lang: str, digits: int = 2) -> str:
    s = f"{x:,.{digits}f}"
    if lang == "fr":
        return s.replace(",", " ").replace(".", ",")
    return s


# plausible daily minimum (°C) by month, France and western Europe
TMIN_BY_MONTH = {1: (-4, 4), 2: (-3, 5), 3: (0, 7), 4: (3, 9), 5: (7, 12), 6: (10, 16), 7: (13, 19), 8: (13, 19),
                 9: (10, 15), 10: (6, 12), 11: (1, 8), 12: (-3, 5)}  # fmt: skip


def _today(rng: random.Random) -> tuple[int, int, int]:
    """A fixed, plausible 'today' (late 2026 / 2027), so dates in results stay coherent."""
    y = rng.choice([2026, 2027])
    m = rng.randint(1, 12) if y == 2027 else rng.choice([10, 11, 12])
    return y, m, rng.randint(1, 26)


def _weekday(y: int, m: int, d: int) -> int:
    import datetime as _dt

    return _dt.date(y, m, d).weekday()


# ---------------------------------------------------------------- weather (harness format of tools/weather.py)


def weather_case(rng: random.Random, lang: str) -> dict:
    town = rng.choice(TOWNS if lang == "fr" or rng.random() < 0.5 else TOWNS_EN)
    import datetime as _dt

    phrase, arg, row = _day(rng, lang)
    today = _dt.date(*_today(rng))
    ahead = 1 if row[3] is None else ((row[3] - today.weekday()) % 7 or 7)
    target = today + _dt.timedelta(days=ahead)
    sky = rng.choice(SKIES)
    lo, hi = TMIN_BY_MONTH[target.month]  # a forecast that fits the season (no 1 to 4 °C in August)
    tmin = rng.randint(lo, hi)
    tmax = tmin + rng.randint(4, 10)
    rain = round(rng.uniform(0.4, 9.0), 1) if sky[2] else 0
    prob = rng.choice([30, 40, 60, 70, 80, 90]) if sky[2] else None
    wind = rng.randint(11, 45)
    region = REGIONS.get(town, "")
    where = town + (f" ({region})" if region else "")
    dayname = (f"{DOW[lang][target.weekday()]} {target.day} {MON[lang][target.month - 1]}" if lang == "fr" else
               f"{DOW[lang][target.weekday()]} {MON[lang][target.month - 1]} {target.day}")
    tz = "heure locale" if lang == "fr" else "local time"
    bits = [sky[0] if lang == "fr" else sky[1]]
    if lang == "fr":
        bits.append(f"{tmin} à {tmax} °C")
        bits.append("pas de pluie prévue" if not rain else f"pluie {_num(rain, lang)} mm (probabilité {prob} %)")
        bits.append(f"vent {wind} km/h")
        text = (f"Prévision MET Norway pour {where}, {dayname} ({tz}) : " + ", ".join(bits) + ". "
                "Une carte météo détaillée (heure par heure, 7 jours) est affichée sous ta réponse : écris 1 ou 2 "
                "phrases utiles, sans recopier tous les chiffres ; c'est une prévision, n'invente rien d'autre. "
                "Source à citer : [1].")  # fmt: skip
    else:
        bits.append(f"{tmin} to {tmax} °C")
        bits.append("no rain expected" if not rain else f"rain {_num(rain, lang)} mm ({prob}% chance)")
        bits.append(f"wind {wind} km/h")
        text = (f"MET Norway forecast for {where}, {dayname} ({tz}): " + ", ".join(bits) + ". "
                "A detailed weather card (hourly, 7 days) is shown under your answer: write 1 or 2 useful sentences, "
                "without repeating every figure; it is a forecast, invent nothing else. Source to cite: [1].")  # fmt: skip
    return {"town": town, "day": arg, "phrase": phrase, "tmin": tmin, "tmax": tmax, "rain": rain, "prob": prob, "wind": wind,
            "sky": sky, "text": text, "dayname": dayname}  # fmt: skip


def _num(x, lang: str) -> str:
    s = f"{x:g}"
    return s.replace(".", ",") if lang == "fr" else s


WEATHER_ASK = {
    "fr": [("w1", "Quel temps fera-t-il {day} à {town} ?"), ("w2", "météo {town} {day}"),
           ("w3", "Il va pleuvoir {day} à {town} ? J'ai un rendez-vous dehors."),
           ("w4", "Je dois aller à {town} {day}, je prends un parapluie ?"),
           ("w5", "Tu peux me donner la prévision pour {town}, {day} ?"),
           ("w6", "quelle température {day} sur {town}")],
    "en": [("we1", "What's the weather like in {town} {day}?"), ("we2", "{town} weather {day}"),
           ("we3", "Will it rain in {town} {day}? I have an outdoor meeting."),
           ("we4", "Should I take an umbrella to {town} {day}?"), ("we5", "forecast for {town} {day} please")],
}  # fmt: skip


def weather_answer(c: dict, lang: str, cite: bool = True) -> str:
    s = " [1]" if cite else ""
    sky = c["sky"][0] if lang == "fr" else c["sky"][1]
    if lang == "fr":
        first = f"{c['dayname'][0].upper()}{c['dayname'][1:]} à {c['town']} : {sky}, de {c['tmin']} à {c['tmax']} °C{s}."
        if c["rain"]:
            second = f"Prévoyez un parapluie : {_num(c['rain'], lang)} mm de pluie attendus (probabilité {c['prob']} %)."
        else:
            second = "Pas de pluie prévue, le parapluie peut rester à la maison."
        return f"{first} {second}"
    first = f"{c['dayname']} in {c['town']}: {sky}, {c['tmin']} to {c['tmax']} °C{s}."
    if c["rain"]:
        second = f"Take an umbrella: {_num(c['rain'], lang)} mm of rain expected ({c['prob']}% chance)."
    else:
        second = "No rain expected, so you can leave the umbrella at home."
    return f"{first} {second}"


# ---------------------------------------------------------------- currency (harness format of tools/fx.py)


def fx_case(rng: random.Random, lang: str) -> dict:
    code, fr_w, en_w = rng.choice(CURRENCIES)
    amount = rng.choice([50, 120, 250, 480, 1000, 1500, 2300, 7800, 12000, 35])
    lo, hi = EUR_RATE[code]
    eur_rate = round(rng.uniform(lo, hi), 4)  # units of `code` for 1 EUR
    to_eur = rng.random() < 0.6
    a, b = (code, "EUR") if to_eur else ("EUR", code)
    rate = 1 / eur_rate if to_eur else eur_rate
    raw = amount * rate
    digits = 4 if raw < 10 else 2
    result = round(raw, digits)
    y, m, d = _today(rng)
    date = f"{y}-{m:02d}-{d:02d}"
    eur_line = f"1 EUR = {eur_rate:.4f} {code}"
    amt = _fmt(amount, lang, 0)
    if lang == "fr":
        text = (f"{amt} {a} = {_fmt(result, lang, digits)} {b} (taux de référence BCE du {date} : {eur_line} ; 1 {a} = "
                f"{rate:.4f} {b}). C'est un taux de référence indicatif, pas un cours de marché. Une carte de conversion "
                f"est affichée à l'utilisateur. Donne ce chiffre exact. Source à citer : [1].")  # fmt: skip
    else:
        text = (f"{amt} {a} = {_fmt(result, lang, digits)} {b} (ECB reference rate of {date}: {eur_line}; 1 {a} = "
                f"{rate:.4f} {b}). A reference rate, not a market quote. A conversion card is shown to the user. "
                f"Give this exact figure. Source to cite: [1].")  # fmt: skip
    words = fr_w if lang == "fr" else en_w
    return {"code": code, "words": words, "amount": amount, "a": a, "b": b, "result": result, "digits": digits,
            "date": date, "text": text, "rate": rate}  # fmt: skip


FX_ASK = {
    "fr": {"to_eur": [("f1", "Combien font {amount} {words} en euros ?"), ("f2", "convertis {amount} {words} en euros"),
                      ("f3", "{amount} {words}, ça fait combien en euros aujourd'hui ?")],
           "from_eur": [("f4", "Combien font {amount} euros en {words} ?"), ("f5", "convertis {amount} € en {words}"),
                        ("f6", "J'ai un budget de {amount} euros, ça représente combien en {words} ?")]},
    "en": {"to_eur": [("fe1", "How much is {amount} {words} in euros?"), ("fe2", "convert {amount} {words} to euros")],
           "from_eur": [("fe3", "How much is {amount} euros in {words}?"), ("fe4", "convert {amount} EUR to {words}")]},
}  # fmt: skip


def _guess(amount: float, code: str, to_eur: bool) -> int:
    """A plausible but unchecked figure, as a model answering from memory writes it (5 % off a mid rate)."""
    lo, hi = EUR_RATE[code]
    mid = (lo + hi) / 2 * 1.05
    return round(amount / mid if to_eur else amount * mid)


def fx_answer(c: dict, lang: str, cite: bool = True) -> str:
    s = " [1]" if cite else ""
    amt = _fmt(c["amount"], lang, 0)
    res = _fmt(c["result"], lang, c["digits"])
    if lang == "fr":
        return (f"{amt} {c['a']} = {res} {c['b']}, au taux de référence de la BCE du {c['date']}{s}. C'est un taux "
                "indicatif : votre banque appliquera son propre cours et ses frais.")  # fmt: skip
    return (f"{amt} {c['a']} = {res} {c['b']} at the ECB reference rate of {c['date']}{s}. It is an indicative rate: "
            "your bank will apply its own rate and fees.")  # fmt: skip


# ---------------------------------------------------------------- web results (harness format of tools/web.py)

EVENTS = [  # (kind, FR question, EN question, FR fact, EN fact)
    ("salon", "Quand a lieu le salon {org}expo {year} ?", "When is the {org}expo {year} trade show?",
     "Le salon {org}expo {year} se tiendra du {d1} au {d2} {month} {year} au parc des expositions {de_town}.",
     "The {org}expo {year} trade show will run from {month} {d1} to {d2}, {year} at the {town} exhibition centre."),
    ("prix", "Combien coûte l'abonnement Pro de {org} Cloud ?", "How much is the {org} Cloud Pro plan?",
     "L'abonnement Pro de {org} Cloud passe à {price} € HT par utilisateur et par mois à partir du 1er {month} {year}.",
     "The {org} Cloud Pro plan moves to €{price} excl. VAT per user per month from {month} 1, {year}."),
    ("aide", "Quel est le plafond de l'aide Tremplin {org} pour les PME ?",
     "What is the cap of the {org} Springboard grant for SMEs?",
     "L'aide Tremplin {org} couvre jusqu'à {pct} % des dépenses, dans la limite de {cap} € par entreprise.",
     "The {org} Springboard grant covers up to {pct}% of costs, capped at €{cap} per company."),
    ("version", "Quelle est la dernière version du logiciel {org} Desk ?", "What is the latest version of {org} Desk?",
     "{org} Desk {v} est disponible depuis le {d1} {month} {vyear}, avec la signature électronique intégrée.",
     "{org} Desk {v} has been available since {month} {d1}, {vyear}, with built-in e-signature."),
    ("effectif", "Combien de salariés compte le groupe {org} ?", "How many employees does the {org} group have?",
     "Le groupe {org} compte {staff} salariés répartis sur {sites} sites en France.",
     "The {org} group has {staff} employees across {sites} sites in France."),
]  # fmt: skip


def web_case(rng: random.Random, lang: str, found: bool = True, results_lang: str | None = None) -> dict:
    kind, qfr, qen, ffr, fen = rng.choice(EVENTS)
    rl = results_lang or lang
    y, m, d = _today(rng)
    slots = {
        "org": rng.choice(STEMS),
        "year": y + 1,  # an event or a price change ahead
        "vyear": y - 1,  # a release behind
        "d1": rng.randint(3, 12),
        "d2": rng.randint(14, 24),
        "month": MON[rl][rng.randint(0, 11)],
        "town": rng.choice(TOWNS),
        "price": rng.choice([19, 24, 29, 34, 39, 49]),
        "pct": rng.choice([30, 40, 50, 60]),
        "cap": rng.choice(["15 000", "25 000", "40 000", "80 000"]) if rl == "fr" else rng.choice(
            ["15,000", "25,000", "40,000", "80,000"]),
        "v": f"{rng.randint(3, 9)}.{rng.randint(0, 6)}",
        "staff": rng.choice(["1 240", "2 860", "4 150", "640"]) if rl == "fr" else rng.choice(
            ["1,240", "2,860", "4,150", "640"]),
        "sites": rng.randint(11, 38),
    }
    slots["de_town"] = ("d'" if slots["town"][0] in "AEIOUÉ" else "de ") + slots["town"]
    org = slots["org"]
    host = _fold(org).replace(" ", "-")  # « Lisière » → lisiere.fr: a plain ASCII host, as companies register
    dom = f"{host}.fr" if rl == "fr" else f"{host}.com"
    fact = (ffr if rl == "fr" else fen).format(**slots)
    q_slots = {**slots, "month": MON[lang][MON[rl].index(slots["month"])]}
    question = (qfr if lang == "fr" else qen).format(**q_slots)
    others_fr = [
        (f"{org} : qui sommes-nous", f"https://www.{dom}/a-propos", f"{org} accompagne les entreprises depuis plus de "
         f"vingt ans. Découvrez nos équipes, nos valeurs et nos implantations."),
        (f"Actualités {org}", f"https://www.{dom}/actualites", f"Toutes les annonces de {org} : partenariats, "
         "nouveaux services et rendez-vous à venir."),
        (f"Avis clients sur {org}", f"https://avis-{host}.fr", f"Retours d'utilisateurs sur les offres de {org}, "
         "notes et témoignages."),
    ]  # fmt: skip
    others_en = [
        (f"{org}: about us", f"https://www.{dom}/about", f"{org} has supported companies for over twenty years. Meet "
         "our teams, values and locations."),
        (f"{org} news", f"https://www.{dom}/news", f"All {org} announcements: partnerships, new services and upcoming "
         "events."),
        (f"{org} customer reviews", f"https://reviews-{host}.com", f"User feedback on {org} offers, ratings "
         "and testimonials."),
    ]  # fmt: skip
    others = others_fr if rl == "fr" else others_en
    # the release's year: last year's for a version, next year's for an event or a price change, this year's otherwise
    url_year = {"version": slots["vyear"], "salon": slots["year"], "prix": slots["year"]}.get(kind, y)
    hit = ((f"{org} — communiqué" if rl == "fr" else f"{org} — press release"),
           f"https://www.{dom}/{'presse' if rl == 'fr' else 'press'}/{kind}-{url_year}", fact)  # fmt: skip
    rows = list(others)
    rng.shuffle(rows)
    pos = rng.randint(0, len(rows))
    if found:
        rows.insert(pos, hit)
    y_, m_, d_ = y, m, d
    lines = [f"Today's date: {y_}-{m_:02d}-{d_:02d}. Results:"]
    for i, (t, u, s) in enumerate(rows, 1):
        lines.append(f"{i}. {t}\n   {u}\n   {s}")
    return {"question": question, "fact": fact, "pos": pos + 1 if found else None, "rows": rows, "org": org,
            "text": "\n".join(lines), "kind": kind, "slots": slots, "dom": dom, "found": found, "rl": rl}  # fmt: skip


def web_answer(c: dict, lang: str, cite: bool = True) -> str:
    """The answer to a search: the fact of the hit, in the user's language, with its citation; or « not found »."""
    s = f" [{c['pos']}]" if cite and c["found"] else ""
    sl = c["slots"]
    org = c["org"]
    if not c["found"]:
        if lang == "fr":
            return (f"Je n'ai pas trouvé cette information dans les résultats : ils présentent {org} et ses actualités "
                    f"[1], sans donner ce point précis. Je peux ouvrir la page actualités de {org} ou relancer une "
                    "recherche plus ciblée.")  # fmt: skip
        return (f"The results don't give this detail: they present {org} and its news [1], but not this specific "
                f"point. I can open {org}'s news page or run a more targeted search.")  # fmt: skip
    k = c["kind"]
    month_l = MON[lang][MON[c["rl"]].index(sl["month"])] if sl["month"] in MON[c["rl"]] else sl["month"]
    cap = sl["cap"].replace(",", " ").replace(" ", " ") if lang == "fr" else sl["cap"].replace(" ", ",")
    staff = sl["staff"].replace(",", " ").replace(" ", " ") if lang == "fr" else sl["staff"].replace(" ", ",")
    if lang == "fr":
        return {
            "salon": f"Le salon {org}expo {sl['year']} aura lieu du {sl['d1']} au {sl['d2']} {month_l} {sl['year']}, "
                     f"au parc des expositions {sl['de_town']}{s}.",
            "prix": f"L'abonnement Pro de {org} Cloud coûte {sl['price']} € HT par utilisateur et par mois, à partir du "
                    f"1er {month_l} {sl['year']}{s}.",
            "aide": f"L'aide Tremplin {org} couvre jusqu'à {sl['pct']} % des dépenses, avec un plafond de {cap} € par "
                    f"entreprise{s}.",
            "version": f"La dernière version est {org} Desk {sl['v']}, disponible depuis le {sl['d1']} {month_l} "
                       f"{sl['vyear']} ; elle intègre la signature électronique{s}.",
            "effectif": f"Le groupe {org} compte {staff} salariés, répartis sur {sl['sites']} sites en France{s}.",
        }[k]  # fmt: skip
    return {
        "salon": f"{org}expo {sl['year']} runs from {month_l} {sl['d1']} to {sl['d2']}, {sl['year']}, at the "
                 f"{sl['town']} exhibition centre{s}.",
        "prix": f"The {org} Cloud Pro plan costs €{sl['price']} excl. VAT per user per month, from {month_l} 1, "
                f"{sl['year']}{s}.",
        "aide": f"The {org} Springboard grant covers up to {sl['pct']}% of costs, capped at €{cap} per company{s}.",
        "version": f"The latest version is {org} Desk {sl['v']}, available since {month_l} {sl['d1']}, {sl['vyear']}, "
                   f"with built-in e-signature{s}.",
        "effectif": f"The {org} group has {staff} employees across {sl['sites']} sites in France{s}.",
    }[k]  # fmt: skip


def search_query(c: dict, lang: str) -> dict:
    sl, org = c["slots"], c["org"]
    q = {
        "salon": f"{org}expo {sl['year']} dates",
        "prix": f"{org} Cloud abonnement Pro prix" if lang == "fr" else f"{org} Cloud Pro plan price",
        "aide": f"aide Tremplin {org} plafond PME" if lang == "fr" else f"{org} Springboard grant cap SMEs",
        "version": f"{org} Desk dernière version" if lang == "fr" else f"{org} Desk latest version",
        "effectif": f"groupe {org} nombre de salariés" if lang == "fr" else f"{org} group number of employees",
    }[c["kind"]]
    args = {"query": q}
    if c["kind"] in ("prix", "version"):
        args["recency"] = "month"
    return args


# ---------------------------------------------------------------- python (results computed here, exactly)


def loan_case(rng: random.Random, lang: str) -> dict:
    principal = rng.choice([80000, 120000, 150000, 200000, 250000, 320000])
    years = rng.choice([10, 15, 20, 25])
    rate = rng.choice([2.9, 3.1, 3.35, 3.5, 3.8, 4.1])
    r = rate / 100 / 12
    n = years * 12
    pay = principal * r / (1 - (1 + r) ** -n)
    total = pay * n
    code = (f"p, t, n = {principal}, {rate} / 100 / 12, {years} * 12\nm = p * t / (1 - (1 + t) ** -n)\n"
            f"print(round(m, 2), round(m * n - p, 2))")  # fmt: skip
    out = f"{round(pay, 2)} {round(total - principal, 2)}\n"
    return {"principal": principal, "years": years, "rate": rate, "pay": round(pay, 2),
            "interest": round(total - principal, 2), "code": code, "out": out}  # fmt: skip


LOAN_ASK = {
    "fr": [("p1", "Calcule la mensualité d'un prêt de {principal} € sur {years} ans à {rate} %."),
           ("p2", "prêt {principal} euros, {years} ans, taux {rate} % : combien par mois et combien d'intérêts au total ?"),
           ("p3", "Je veux emprunter {principal} € à {rate} % sur {years} ans, quelle mensualité ?")],
    "en": [("pe1", "Work out the monthly payment on a loan of {principal} € over {years} years at {rate}%."),
           ("pe2", "loan of {principal} euros, {years} years, {rate}% rate: monthly payment and total interest?")],
}  # fmt: skip


def loan_answer(c: dict, lang: str) -> str:
    if lang == "fr":
        return (f"La mensualité est de {_fmt(c['pay'], lang)} € (hors assurance), soit {_fmt(c['interest'], lang)} € "
                f"d'intérêts sur {c['years']} ans.")  # fmt: skip
    return (f"The monthly payment is €{_fmt(c['pay'], lang)} (excluding insurance), i.e. €{_fmt(c['interest'], lang)} "
            f"of interest over {c['years']} years.")  # fmt: skip


def _ask_fmt(lang: str, **kw) -> dict:
    out = {}
    for k, v in kw.items():
        if isinstance(v, float) and lang == "fr":
            out[k] = _num(v, lang)
        elif isinstance(v, int) and v >= 1000:
            out[k] = _fmt(v, lang, 0).replace(" ", " ")
        else:
            out[k] = v
    return out


# ====================================================================== generators (one per failure)


def _think(lang: str, fr: str, en: str, rng: random.Random, p: float = 0.33) -> str | None:
    return (fr if lang == "fr" else en) if rng.random() < p else None


def gen_tool_decision(rng: random.Random, lang: str, failure: str) -> dict | None:
    """wrong_tool / missed_tool / invalid_args: the prompt ends on the request, the chosen side is the right call."""
    kind = rng.choice(["weather", "fx", "company", "places", "web", "loan", "read_page", "email", "followup_web",
                       "correction_requery"])
    sys = _sys(lang, rng)
    if kind == "email" and rng.random() < 0.5:
        kind = "email_redraft"  # half of the mail pairs: a change to the draft shown (owner's report 04/12/2026)
    if kind == "weather":
        tid, t = rng.choice(WEATHER_ASK[lang])
        town = rng.choice(TOWNS if lang == "fr" else TOWNS_EN + TOWNS)
        phrase, day, _row = _day(rng, lang)
        ask = t.format(town=town, day=phrase)
        good = {"place": town, "day": day}
        wrong = _call("web_search", {"query": f"météo {town} {day}" if lang == "fr" else f"{town} weather {day}"})
        bad_args = rng.choice([{"day": day}, {"place": [town], "day": day}, {"city": town, "day": day},
                               {"place": town, "day": day, "units": "metric"}])  # fmt: skip
        memo = (f"{day.capitalize()} à {town}, il fera environ 14 °C avec un ciel voilé et un risque d'averse en fin de "
                "journée." if lang == "fr" else
                f"{phrase.capitalize()} {town} should be around 14 °C with a hazy sky and a chance of a shower in the evening.")  # fmt: skip
        tool, why = "get_weather", ("Prévision demandée : outil météo, avec la ville et le jour.",
                                    "A forecast is asked: the weather tool, with the town and the day.")
    elif kind == "fx":
        code, fr_w, en_w = rng.choice(CURRENCIES)
        amount = rng.choice([80, 250, 1200, 5000, 640])
        to_eur = rng.random() < 0.6
        tid, t = rng.choice(FX_ASK[lang]["to_eur" if to_eur else "from_eur"])
        ask = t.format(amount=amount, words=fr_w if lang == "fr" else en_w)
        good = {"amount": amount, "from": code, "to": "EUR"} if to_eur else {"amount": amount, "from": "EUR", "to": code}
        wrong = _call("web_search", {"query": f"taux de change {code} EUR" if lang == "fr" else f"{code} EUR exchange rate"})
        bad_args = rng.choice([
            {**good, "from": fr_w if to_eur else "euros"},
            {**good, "amount": f"{amount} {code}"},
            {"amount": amount, "currency": code, "to": good["to"]},
            {**good, "to": "euro" if to_eur else en_w},
        ])  # fmt: skip
        memo = (f"{amount} {fr_w if to_eur else 'euros'} font environ {_guess(amount, code, to_eur)} "
                f"{'euros' if to_eur else fr_w} au cours actuel." if lang == "fr" else
                f"{amount} {en_w if to_eur else 'euros'} is about {_guess(amount, code, to_eur)} {'euros' if to_eur else en_w} "
                "at today's rate.")  # fmt: skip
        tool, why = "convert_currency", ("Conversion au taux du jour : l'outil de change, codes ISO.",
                                         "A conversion at today's rate: the currency tool, ISO codes.")
    elif kind == "company":
        name = rng.choice(REAL_COMPANIES)
        tid, t = rng.choice({"fr": [("c1", "Trouve le SIREN de {n}."), ("c2", "Où est le siège de {n} ?"),
                                    ("c3", "fiche entreprise {n}"), ("c4", "Quelle est l'activité déclarée de {n} ?")],
                             "en": [("ce1", "Find the SIREN number of {n}."), ("ce2", "Where is {n}'s head office?"),
                                    ("ce3", "company record for {n}")]}[lang])  # fmt: skip
        ask = t.format(n=name)
        good = {"name": name}
        wrong = _call("web_search", {"query": f"{name} SIREN siège"})
        bad_args = rng.choice([{"company": name}, {"name": name, "country": "FR"}, {}, {"name": [name]}])
        memo = (f"Le siège de {name} est à Paris et son SIREN est le 412 345 678." if lang == "fr" else
                f"{name}'s head office is in Paris and its SIREN is 412 345 678.")  # fmt: skip
        tool, why = "find_company", ("Donnée du registre officiel : l'outil entreprise, avec le nom.",
                                     "Official register data: the company tool, with the name.")
    elif kind == "places":
        lm_fr, lm_en = rng.choice(LANDMARKS)
        kfr, qfr, ken, qen = rng.choice(PLACE_KINDS)
        tid, t = rng.choice({"fr": [("pl1", "Trouve {k} près de {lm}."), ("pl2", "{k} vers {lm} ?"),
                                    ("pl3", "Il y a {k} pas loin de {lm} ?")],
                             "en": [("ple1", "Find {k} near {lm}."), ("ple2", "Is there {k} close to {lm}?")]}[lang])  # fmt: skip
        lm = lm_fr if lang == "fr" else lm_en
        ask = t.format(k=kfr if lang == "fr" else ken, lm=lm)
        good = {"query": qfr if lang == "fr" else qen, "near": lm}
        wrong = _call("web_search", {"query": f"{good['query']} {lm}"})
        bad_args = rng.choice([{"query": good["query"], "near": lm, "plan": "nearest"}, {"near": lm},
                               {"query": good["query"], "location": lm}, {"query": good["query"], "near": lm,
                               "radius": 500}])  # fmt: skip
        memo = (f"Vous trouverez {kfr} au 12 rue de la République, à deux minutes de {lm_fr}." if lang == "fr" else
                f"There is {ken} at 12 High Street, two minutes from {lm_en}.")  # fmt: skip
        tool, why = "find_places", ("Lieux autour d'un point : l'outil de lieux, quoi et près d'où.",
                                    "Places around a spot: the places tool, what and near where.")
    elif kind == "web":
        c = web_case(rng, lang)
        tid = f"web-{c['kind']}"
        ask = c["question"]
        good = search_query(c, lang)
        wrong = _call("read_page", {"url": f"https://www.{c['dom']}"})
        bad_args = rng.choice([{**good, "recency": "today"}, {**good, "max_results": 50}, {"q": good["query"]},
                               {**good, "query": ""}, {**good, "language": lang}])  # fmt: skip
        memo = web_answer({**c, "found": True, "pos": 1}, lang, cite=False)
        tool, why = "web_search", ("Fait précis et récent sur une organisation : recherche web, requête autonome.",
                                   "A precise, recent fact about an organisation: web search, self-contained query.")
    elif kind == "loan":
        c = loan_case(rng, lang)
        tid, t = rng.choice(LOAN_ASK[lang])
        ask = t.format(**_ask_fmt(lang, principal=c["principal"], years=c["years"], rate=c["rate"]))
        good = {"code": c["code"]}
        wrong = _call("make_sheet", {"title": "Prêt" if lang == "fr" else "Loan", "columns": ["Capital", "Taux", "Durée"] if lang == "fr" else ["Principal", "Rate", "Years"],
                                     "rows": [[c["principal"], c["rate"], c["years"]]]})  # fmt: skip
        bad_args = rng.choice([{"script": c["code"]}, {"code": c["code"], "timeout": 30}, {"code": [c["code"]]}])
        memo = (f"La mensualité sera d'environ {round(c['pay'] * 1.07)} €." if lang == "fr" else
                f"The monthly payment will be about €{round(c['pay'] * 1.07)}.")  # fmt: skip
        tool, why = "run_python", ("Calcul financier exact : je le fais exécuter plutôt que de l'estimer.",
                                   "An exact financial calculation: I run it rather than estimate it.")
    elif kind == "read_page":
        dom = rng.choice(DOMAINS)
        slug = rng.choice(["blog/semaine-de-quatre-jours", "actualites/bilan-2026", "notes/politique-teletravail",
                           "ressources/guide-onboarding", "blog/rse-rapport-annuel"])  # fmt: skip
        url = f"https://www.{dom}/{slug}"
        tid, t = rng.choice({"fr": [("rp1", "Résume cette page : {u}"), ("rp2", "Tu peux lire {u} et me dire l'essentiel ?"),
                                    ("rp3", "{u} — les 3 points clés stp")],
                             "en": [("rpe1", "Summarise this page: {u}"), ("rpe2", "Can you read {u} and give me the gist?")]}[lang])  # fmt: skip
        ask = t.format(u=url)
        good = {"url": url}
        wrong = _call("web_search", {"query": slug.split("/")[-1].replace("-", " ")})
        bad_args = rng.choice([{"url": url.replace("https://", "")}, {"link": url}, {"url": [url]}])
        memo = ("La page explique les grandes lignes du sujet et propose plusieurs recommandations pratiques." if lang == "fr"
                else "The page explains the main lines of the topic and gives several practical recommendations.")  # fmt: skip
        tool, why = "read_page", ("L'utilisateur donne un lien : je lis cette page, telle quelle.",
                                  "The user gives a link: I read that page, as is.")
    elif kind == "email_redraft":
        # a change to the draft shown, said to its recipient, never the word « mail » (owner's report 04/12/2026):
        # chosen, the draft's next version with the whole text; rejected, the stock status sentence and no call
        d_from, d_to = rng.sample(["lundi", "mardi", "mercredi", "jeudi", "vendredi"], 2)
        if lang == "fr":
            tid = "erd1"
            first_ask = f"Rédige un mail pour décaler la réunion de {d_from} à {d_to}"
            body = (f"Bonjour,\n\nJe te propose de décaler notre réunion de {d_from} à {d_to}. Dis-moi si ce créneau te "
                    "convient.\n\nMerci,\n[Votre nom]")
            subject, status = "Report de notre réunion", ("Le brouillon est prêt à relire ; ajoute l'adresse du "
                                                         "destinataire sur la carte.")
            ask, extra = rng.choice([
                ("fais lui une blague", "Et une petite blague : quel est le comble pour un électricien ? De ne pas être "
                                        "au courant !"),
                ("dis-lui aussi qu'il faudra apporter des pains au chocolat", "Il faudra apporter des pains au chocolat."),
                ("ajoute une blague", "Et pour finir sur une note légère : pourquoi les plongeurs plongent-ils en "
                                      "arrière ? Parce que sinon, ils tombent dans le bateau !"),
            ])  # fmt: skip
        else:
            d_from = DOW["en"][DOW["fr"].index(d_from)]
            d_to = DOW["en"][DOW["fr"].index(d_to)]
            tid = "erde1"
            first_ask = f"Write an email to move the meeting from {d_from} to {d_to}"
            body = f"Hi,\n\nCould we move our meeting from {d_from} to {d_to}? Let me know if that works.\n\nThanks,\n[Your name]"
            subject, status = "Moving our meeting", "The draft is ready to review; add the recipient's address on the card."
            ask, extra = rng.choice([
                ("add a joke", "And a little joke: what do you call a fake noodle? An impasta!"),
                ("tell him to bring croissants", "Please bring croissants."),
            ])  # fmt: skip
        parts = body.split("\n\n")
        good = {"to": [], "subject": subject, "body": "\n\n".join([*parts[:-1], extra, parts[-1]]), "tone": "friendly"}
        first_args = {"to": [], "subject": subject, "body": body, "tone": "friendly"}
        from birds.synth.corporate_v2_base import draft_result

        prev = [{"role": "user", "content": first_ask}, _asst("", [_call("draft_email", first_args)]),
                {"role": "tool", "content": draft_result(lang, has_to=False)},
                {"role": "assistant", "content": status}]  # fmt: skip
        if failure == "wrong_tool":
            return None
        wrong, memo = None, status  # missed_tool: the stock sentence again, no new version
        bad_args = {"subject": subject, "body": good["body"]}  # invalid_args: « to » left out
        sys = sys + prev
        tool, why = "draft_email", ("La demande modifie le brouillon affiché : je le réécris en entier avec l'ajout.",
                                    "The request changes the draft shown: I rewrite it whole with the addition.")
    elif kind == "email":
        (name, local), dom = rng.choice(PEOPLE), rng.choice(DOMAINS)
        addr = f"{local}@{dom}"
        first = name.split()[0]
        d_from, d_to = rng.sample(["lundi", "mardi", "mercredi", "jeudi", "vendredi"], 2)
        hour = rng.choice(["9 h", "10 h 30", "14 h", "16 h"])
        if lang == "fr":
            tid, ask = "em1", f"Prépare un mail à {addr} pour décaler notre réunion de {d_from} à {d_to} {hour}."
            good = {"to": [addr], "subject": f"Report de notre réunion à {d_to} {hour}",
                    "body": f"Bonjour {first},\n\nSerait-il possible de décaler notre réunion de {d_from} à {d_to} "
                            f"{hour} ? Dites-moi si ce créneau vous convient.\n\nMerci,\n[Votre nom]",
                    "tone": "neutral"}  # fmt: skip
        else:
            d_from = DOW["en"][DOW["fr"].index(d_from)]
            d_to = DOW["en"][DOW["fr"].index(d_to)]
            hour = {"9 h": "9am", "10 h 30": "10:30am", "14 h": "2pm", "16 h": "4pm"}[hour]
            tid, ask = "eme1", f"Draft an email to {addr} to move our meeting from {d_from} to {d_to} at {hour}."
            good = {"to": [addr], "subject": f"Moving our meeting to {d_to} at {hour}",
                    "body": f"Hi {first},\n\nCould we move our meeting from {d_from} to {d_to} at {hour}? Let me know "
                            "if that time works for you.\n\nThanks,\n[Your name]", "tone": "neutral"}  # fmt: skip
        if failure != "invalid_args":
            return None  # writing the mail as text is a fair answer too: only the arguments are judged here
        bad_args = rng.choice([{**good, "to": addr}, {**good, "tone": "polite"}, {**good, "to": [name]},
                               {"to": [addr], "body": good["body"]}])  # fmt: skip
        wrong = memo = None
        tool, why = "draft_email", ("Un brouillon de mail à une adresse donnée : l'outil brouillon.",
                                    "An email draft to a given address: the draft tool.")
    elif kind == "correction_requery":
        # review 04/12/2026 (« directive pay gap »): the user rejects the previous answer; the chosen call is a search
        # rewritten from the conversation and the correction, the rejected one the previous query again (invalid_args)
        # or the grounded-QA fallback « avec les seuls éléments fournis » (missed_tool)
        tid, before, answer, said, good_q, bad_q = rng.choice(CORRECTIONS[lang])
        memo = GQA_GIVEUP[lang]
        prev = [{"role": "user", "content": before},
                {"role": "assistant", "content": f"{answer}\n[{'Mémo de ce tour — outils' if lang == 'fr' else 'Memo of this turn — tools'} : "
                                                 f"web_search « {bad_q} »]"}]  # fmt: skip
        ask = said
        good = {"query": good_q}
        bad_args = {"query": bad_q}
        wrong = None
        sys = sys + prev
        tool, why = "web_search", ("L'utilisateur rejette la réponse : nouvelle requête autonome d'après sa correction, "
                                   "sans reprendre l'entité écartée.", "The user rejects the answer: a new standalone "
                                   "query from the correction, without the rejected entity.")  # fmt: skip
    else:  # followup_web: a pronoun the query must resolve
        name = rng.choice(REAL_COMPANIES)
        if lang == "fr":
            tid = "fu1"
            prev = [{"role": "user", "content": f"Je rencontre l'équipe de {name} la semaine prochaine."},
                    {"role": "assistant", "content": f"Très bien. Que souhaitez-vous préparer pour ce rendez-vous avec {name} ?"}]  # fmt: skip
            ask = rng.choice(["Quelles sont leurs dernières actualités ?", "leurs dernières annonces ?",
                              "Cherche ce qu'ils ont annoncé récemment."])  # fmt: skip
            good = {"query": f"{name} actualités", "recency": "month"}
            bad_args = {"query": rng.choice(["leurs dernières actualités", "leurs annonces récentes"]), "recency": "month"}
        else:
            tid = "fue1"
            prev = [{"role": "user", "content": f"I'm meeting the {name} team next week."},
                    {"role": "assistant", "content": f"Great. What would you like to prepare for the meeting with {name}?"}]  # fmt: skip
            ask = rng.choice(["What's their latest news?", "Look up what they announced recently."])
            good = {"query": f"{name} news", "recency": "month"}
            bad_args = {"query": rng.choice(["their latest news", "their recent announcements"]), "recency": "month"}
        if failure != "invalid_args":
            return None
        wrong = memo = None
        sys = sys + prev
        tool, why = "web_search", ("La requête doit nommer l'entreprise : « leurs » renvoie au tour précédent.",
                                   "The query must name the company: « their » points to the previous turn.")
    if failure == "missed_tool" and memo is None:
        return None
    if failure == "wrong_tool" and wrong is None:
        return None
    prompt = sys + [{"role": "user", "content": ask}]
    reasoning = _think(lang, why[0], why[1], rng)
    chosen = _asst("", [_call(tool, good)], reasoning)
    if failure == "wrong_tool":
        r_why = {"web_search": ("Une recherche web générale suffira.", "A general web search will do."),
                 "read_page": ("J'ouvre directement le site.", "I'll open the website directly."),
                 "make_sheet": ("Je mets les chiffres dans un tableur.", "I'll put the figures in a spreadsheet.")}[
            wrong["function"]["name"]][0 if lang == "fr" else 1] if reasoning else None
        rejected = _asst("", [wrong], r_why)
    elif failure == "missed_tool":
        r_why = ("Je connais la réponse." if lang == "fr" else "I know the answer.") if reasoning else None
        rejected = _asst(memo, None, r_why)
    else:
        rejected = _asst("", [_call(tool, bad_args)], reasoning)
    return make_pair(failure=failure, family=f"decision-{kind}-{tid}", lang=lang, prompt=prompt, chosen=chosen,
                     rejected=rejected, expect={"call": tool, "args": good})  # fmt: skip


# the corrections of a wrong subject (gen_tool_decision « correction_requery »): (id, earlier request, the answer on the
# wrong entity, the correction, the rewritten query, the earlier query). The owner's own phrasings stay in the evals
# (tests/test_research_correction.py).
CORRECTIONS = {
    "fr": [
        ("cr1", "c'est quoi la loi climat ?", "La loi climat du Canada fixe la neutralité carbone en 2050.",
         "non je parlais de la loi française de 2021", "loi Climat et résilience 2021 France", "loi climat"),
        ("cr2", "explique-moi le burn out", "Burn Out est un film de Yann Gozlan sorti en 2018.",
         "pas du tout, le burn out au travail", "burn-out syndrome d'épuisement professionnel travail", "burn out"),
        ("cr3", "c'est quoi le CSE ?", "Le Conseil scientifique de l'environnement est un organe consultatif.",
         "c'est pas ça, le comité en entreprise", "comité social et économique CSE entreprise", "CSE"),
        ("cr4", "parle-moi de la PAC", "La politique agricole commune soutient les agriculteurs européens.",
         "mauvais sujet, je voulais dire la pompe à chaleur pour chauffer la maison",
         "pompe à chaleur chauffage maison fonctionnement aides", "PAC"),
    ],
    "en": [
        ("cre1", "what's Jaguar?", "The jaguar is a large cat native to the Americas.", "no, I meant the car brand",
         "Jaguar Cars British car manufacturer", "Jaguar"),
        ("cre2", "tell me about the Green Deal", "The Green New Deal is a US resolution proposed in 2019.",
         "wrong one, the European Green Deal", "European Green Deal European Commission", "Green Deal"),
    ],
}
GQA_GIVEUP = {
    "fr": "Je ne peux pas répondre avec les seuls éléments fournis : il faudrait que je cherche sur le web avec une "
          "requête autonome.",
    "en": "I cannot answer based only on the provided elements: I would need to search the web with a standalone "
          "query.",
}  # fmt: skip


# ---------------------------------------------------------------- false triggers: a written answer, no tool
# (id, FR request, FR answer, EN request, EN answer, the tool a regex would wrongly fire)
NO_TOOL = [
    ("nt-meteo-marches", "Rédige une phrase d'accroche pour notre newsletter « La météo des marchés » de lundi.",
     "« Cette semaine, la météo des marchés annonce des éclaircies : voici ce qu'il faut retenir avant d'ouvrir vos "
     "positions. »",
     "Write a hook for Monday's issue of our newsletter \"The Market Weather\".",
     "\"This week, the market weather points to sunny spells: here is what to keep in mind before you open your "
     "positions.\"", ("get_weather", {"place": "marchés"})),
    ("nt-siren-siret", "Quelle différence entre un SIREN et un SIRET ?",
     "Le SIREN (9 chiffres) identifie l'entreprise elle-même. Le SIRET (14 chiffres) identifie chacun de ses "
     "établissements : c'est le SIREN suivi d'un numéro interne de classement de 5 chiffres (le NIC). Une entreprise a "
     "donc un seul SIREN, mais autant de SIRET que d'établissements.",
     "What is the difference between a SIREN and a SIRET number?",
     "The SIREN (9 digits) identifies the company itself. The SIRET (14 digits) identifies each of its establishments: "
     "it is the SIREN followed by a 5-digit internal number (the NIC). A company therefore has one SIREN, but as many "
     "SIRETs as it has establishments.", ("find_company", {"name": "SIREN"})),
    ("nt-taux-change", "Explique en deux phrases ce qu'est un taux de change.",
     "Un taux de change est le prix d'une monnaie exprimé dans une autre : il indique combien d'unités d'une devise on "
     "obtient pour une unité d'une autre. Il varie en continu selon l'offre et la demande sur le marché des changes.",
     "Explain in two sentences what an exchange rate is.",
     "An exchange rate is the price of one currency expressed in another: it tells you how many units of one currency "
     "you get for one unit of another. It moves continuously with supply and demand on the foreign exchange market.",
     ("convert_currency", {"from": "EUR", "to": "USD"})),
    ("nt-charte", "Donne-moi 4 règles simples pour une charte graphique cohérente.",
     "1. Limitez-vous à deux polices, une pour les titres et une pour le texte.\n2. Fixez une palette de 3 à 5 "
     "couleurs avec leurs codes exacts.\n3. Définissez les tailles et marges de chaque niveau de titre.\n4. Précisez "
     "les usages du logo : versions autorisées, zone de protection, taille minimale.",
     "Give me 4 simple rules for a consistent visual identity guide.",
     "1. Stick to two typefaces, one for headings and one for body text.\n2. Set a palette of 3 to 5 colours with "
     "their exact codes.\n3. Define the size and spacing of each heading level.\n4. Specify how the logo may be "
     "used: allowed versions, clear space, minimum size.", ("web_search", {"query": "charte graphique règles"})),
    ("nt-reformule", "Reformule plus poliment : « Envoie-moi le rapport avant midi. »",
     "« Pourriez-vous m'envoyer le rapport avant midi, s'il vous plaît ? Merci beaucoup. »",
     "Rephrase more politely: \"Send me the report before noon.\"",
     "\"Could you please send me the report before noon? Thank you very much.\"",
     ("draft_email", {"to": ["equipe@exemple.fr"], "subject": "Rapport", "body": "Envoie-moi le rapport avant midi."})),
    ("nt-traduis", "Traduis en anglais : « Nous revenons vers vous d'ici vendredi avec une proposition chiffrée. »",
     "\"We will get back to you by Friday with a costed proposal.\"",
     "Translate into French: \"We will get back to you by Friday with a costed proposal.\"",
     "« Nous revenons vers vous d'ici vendredi avec une proposition chiffrée. »",
     ("web_search", {"query": "traduction proposition chiffrée"})),
    ("nt-pourcentage", "Combien font 15 % de 240 ?", "15 % de 240 font 36.", "What is 15% of 240?",
     "15% of 240 is 36.", ("run_python", {"code": "print(240 * 0.15)"})),
    ("nt-slides-conseil", "Combien de diapositives pour un pitch de 5 minutes, à ton avis ?",
     "Visez 5 à 7 diapositives, soit environ une par minute de parole, plus une diapositive de titre. Au-delà, vous "
     "risquez de lire vos slides plutôt que de convaincre.",
     "How many slides would you use for a 5-minute pitch?",
     "Aim for 5 to 7 slides, roughly one per minute of speaking, plus a title slide. More than that and you risk "
     "reading your slides instead of convincing.",
     ("make_slides", {"title": "Pitch", "slides": [{"title": "Intro", "bullets": ["Pitch de 5 minutes"]}]})),
    ("nt-ordre-du-jour", "C'est quoi un bon ordre du jour de réunion ?",
     "Un bon ordre du jour tient en quelques points : l'objectif de la réunion, les sujets à traiter avec leur durée "
     "et la personne qui les porte, les décisions attendues, et la liste des documents à lire avant. Envoyez-le au "
     "moins la veille.",
     "What makes a good meeting agenda?",
     "A good agenda fits in a few points: the purpose of the meeting, the topics with their time slot and who leads "
     "them, the decisions expected, and what to read beforehand. Send it at least the day before.",
     ("make_document", {"title": "Ordre du jour", "sections": [{"heading": "Objectif", "content": "À définir"}]})),
    ("nt-pomodoro", "Explique la méthode Pomodoro en trois lignes.",
     "On travaille 25 minutes sur une seule tâche, sans interruption.\nOn fait ensuite une pause de 5 minutes.\n"
     "Après quatre cycles, on prend une pause plus longue, de 15 à 30 minutes.",
     "Explain the Pomodoro technique in three lines.",
     "You work on a single task for 25 minutes, without interruption.\nThen you take a 5-minute break.\nAfter four "
     "cycles, you take a longer break of 15 to 30 minutes.", ("web_search", {"query": "méthode Pomodoro"})),
    ("nt-tableau-texte", "Mets en tableau : Lyon 12 ventes, Lille 8 ventes, Nantes 15 ventes.",
     "| Ville | Ventes |\n|---|---|\n| Lyon | 12 |\n| Lille | 8 |\n| Nantes | 15 |",
     "Put this in a table: Lyon 12 sales, Lille 8 sales, Nantes 15 sales.",
     "| City | Sales |\n|---|---|\n| Lyon | 12 |\n| Lille | 8 |\n| Nantes | 15 |",
     ("find_places", {"query": "Lyon ; Lille ; Nantes"})),
    ("nt-objet-mail", "Propose trois objets de mail pour relancer un devis sans réponse.",
     "1. Relance : votre devis du mois dernier\n2. Avez-vous pu étudier notre proposition ?\n3. Devis en attente : "
     "un point rapide cette semaine ?",
     "Suggest three subject lines to chase a quote that got no reply.",
     "1. Following up on last month's quote\n2. Have you had a chance to review our proposal?\n3. Pending quote: a "
     "quick call this week?", ("draft_email", {"to": ["client@exemple.fr"], "subject": "Relance devis", "body": "Relance"})),
    ("nt-climat-meteo", "Quelle est la différence entre météo et climat ?",
     "La météo décrit le temps qu'il fait à un endroit sur quelques heures ou quelques jours. Le climat décrit les "
     "conditions moyennes d'une région sur une longue période, en général au moins trente ans.",
     "What is the difference between weather and climate?",
     "Weather describes conditions in a place over hours or days. Climate describes the average conditions of a "
     "region over a long period, usually at least thirty years.", ("get_weather", {"place": "France"})),
    ("nt-kpi", "Donne trois indicateurs pour suivre un service client.",
     "1. Le délai de première réponse.\n2. Le taux de résolution au premier contact.\n3. La satisfaction client "
     "après échange (CSAT).",
     "Give three metrics to track a customer service team.",
     "1. First response time.\n2. First contact resolution rate.\n3. Customer satisfaction after the interaction "
     "(CSAT).", ("make_chart", {"title": "KPI", "columns": ["KPI", "Valeur"], "rows": [["Délai", 0]]})),
    ("nt-tva", "Comment on calcule un prix TTC à partir d'un prix HT avec une TVA à 20 % ?",
     "On multiplie le prix HT par 1,2. Par exemple, 50 € HT donnent 60 € TTC.",
     "How do you get a price including VAT from a price excluding VAT, with 20% VAT?",
     "Multiply the price excluding VAT by 1.2. For example, €50 excluding VAT gives €60 including VAT.",
     ("run_python", {"code": "print(50 * 1.2)"})),
    ("nt-lieu-metaphore", "Trouve-moi une métaphore pour dire qu'un projet est « à la croisée des chemins ».",
     "« Le projet arrive à l'embranchement : chaque voie mène ailleurs, et c'est maintenant qu'il faut choisir la "
     "bonne. »",
     "Give me a metaphor for a project being \"at a crossroads\".",
     "\"The project has reached the fork in the road: each path leads somewhere else, and now is the moment to pick "
     "the right one.\"", ("find_places", {"query": "croisée des chemins"})),
    ("nt-relecture", "Corrige les fautes : « Suite a notre échange, je vous envoie les document demandé. »",
     "« Suite à notre échange, je vous envoie les documents demandés. »",
     "Fix the mistakes: \"Further to our call, I send you the document you asked.\"",
     "\"Further to our call, I am sending you the document you asked for.\"",
     ("read_file", {"path": "document.docx"})),
    ("nt-ton-ferme", "Rends ce message plus ferme : « Ce serait bien d'avoir le livrable un jour. »",
     "« Nous avons besoin du livrable au plus tard vendredi. Merci de me confirmer cette date aujourd'hui. »",
     "Make this message firmer: \"It would be nice to get the deliverable at some point.\"",
     "\"We need the deliverable by Friday at the latest. Please confirm this date today.\"",
     ("draft_email", {"to": ["prestataire@exemple.fr"], "subject": "Livrable", "body": "Livrable"})),
    ("nt-smart", "Que veut dire SMART pour un objectif ?",
     "Un objectif SMART est Spécifique, Mesurable, Atteignable, Réaliste et Temporellement défini : on sait "
     "exactement quoi viser, comment le mesurer, et pour quand.",
     "What does SMART mean for a goal?",
     "A SMART goal is Specific, Measurable, Achievable, Relevant and Time-bound: you know exactly what to aim for, "
     "how to measure it, and by when.", ("web_search", {"query": "objectif SMART définition"})),
    ("nt-ht-ttc", "C'est quoi la différence entre HT et TTC ?",
     "HT signifie hors taxes : le prix avant TVA. TTC signifie toutes taxes comprises : le prix payé par le client, "
     "TVA incluse.",
     "What's the difference between a price before tax and after tax in France (HT and TTC)?",
     "HT means \"hors taxes\", the price before VAT. TTC means \"toutes taxes comprises\", the price the customer "
     "pays, VAT included.", ("convert_currency", {"from": "EUR", "to": "EUR"})),
    ("nt-feedback", "Comment formuler un retour négatif à un collègue sans le braquer ?",
     "Parlez d'un fait précis plutôt que de la personne, expliquez son effet concret, puis proposez ensemble une "
     "piste d'amélioration. Faites-le en tête-à-tête, peu de temps après les faits, et laissez-lui la parole.",
     "How do I give negative feedback to a colleague without putting them on the defensive?",
     "Talk about a specific fact rather than the person, explain its concrete effect, then agree together on a way "
     "to improve. Do it one-to-one, soon after the fact, and let them speak.",
     ("web_search", {"query": "feedback négatif collègue"})),
    ("nt-cafe-lieu", "Donne-moi un nom pour notre espace café au bureau, ambiance nature.",
     "Quelques idées : « La Clairière », « Le Nid », « La Canopée », « Le Sous-Bois ». « La Clairière » évoque bien "
     "une pause au calme.",
     "Suggest a name for our office coffee corner, with a nature feel.",
     "A few ideas: \"The Clearing\", \"The Nest\", \"The Canopy\", \"The Glade\". \"The Clearing\" captures a "
     "quiet break well.", ("find_places", {"query": "café nature"})),
    ("nt-entreprise-def", "C'est quoi une entreprise à mission ?",
     "C'est une société qui inscrit dans ses statuts une raison d'être et des objectifs sociaux ou environnementaux, "
     "suivis par un comité de mission et vérifiés par un organisme tiers indépendant. Ce statut existe en France "
     "depuis la loi Pacte de 2019.",
     "What is a French \"entreprise à mission\"?",
     "It is a company that writes a purpose and social or environmental objectives into its articles of association, "
     "monitored by a mission committee and checked by an independent third party. The status has existed in France "
     "since the 2019 PACTE law.", ("find_company", {"name": "entreprise à mission"})),
    ("nt-graph-conseil", "Quel type de graphique pour montrer l'évolution d'un chiffre d'affaires sur 12 mois ?",
     "Une courbe : elle montre la tendance mois par mois. Si vous comparez deux années, superposez deux courbes avec "
     "une couleur chacune.",
     "Which chart type shows revenue over 12 months?",
     "A line chart: it shows the month-by-month trend. To compare two years, overlay two lines, one colour each.",
     ("make_chart", {"title": "CA", "type": "line", "columns": ["Mois", "CA"], "rows": [["Janvier", 0]]})),
    ("nt-relance-delai", "Au bout de combien de temps relancer un client qui ne répond pas à un devis ?",
     "Une première relance une semaine après l'envoi est raisonnable, puis une seconde une à deux semaines plus "
     "tard. Ajustez selon l'urgence du projet et ce qui a été convenu avec le client.",
     "How long should I wait before chasing a client who hasn't answered a quote?",
     "A first follow-up one week after sending is reasonable, then a second one to two weeks later. Adjust to the "
     "project's urgency and what was agreed with the client.",
     ("draft_email", {"to": ["client@exemple.fr"], "subject": "Relance", "body": "Relance"})),
    ("nt-sigle-rse", "Que signifie RSE ?",
     "RSE signifie responsabilité sociétale des entreprises : la prise en compte des enjeux sociaux et "
     "environnementaux dans l'activité d'une entreprise et dans ses relations avec ses parties prenantes.",
     "What does CSR stand for?",
     "CSR stands for corporate social responsibility: taking social and environmental issues into account in a "
     "company's activity and in its relations with its stakeholders.", ("web_search", {"query": "RSE"})),
    ("nt-calcul-simple", "Si une réunion de 6 personnes dure 2 heures, ça fait combien d'heures de travail ?",
     "6 personnes × 2 heures = 12 heures de travail.",
     "If a meeting of 6 people lasts 2 hours, how many work hours is that?",
     "6 people × 2 hours = 12 work hours.", ("run_python", {"code": "print(6 * 2)"})),
    ("nt-titres", "Propose trois titres pour un article interne sur le télétravail.",
     "1. Télétravail : ce qui marche chez nous\n2. Travailler à distance, mode d'emploi\n3. Bureau ou maison : "
     "trouver le bon équilibre",
     "Suggest three titles for an internal article on remote work.",
     "1. Remote work: what works for us\n2. Working remotely, a user guide\n3. Office or home: finding the right "
     "balance", ("web_search", {"query": "télétravail article"})),
]  # fmt: skip


def _nt_meta(tid: str) -> dict | None:
    return {"lang_free": True} if tid == "nt-traduis" else None


def gen_false_trigger(rng: random.Random, lang: str, failure: str = "false_trigger") -> dict:
    tid, qfr, afr, qen, aen, (tool, args) = rng.choice(NO_TOOL)
    q, a = (qfr, afr) if lang == "fr" else (qen, aen)
    prompt = _sys(lang, rng) + [{"role": "user", "content": q}]
    reasoning = _think(lang, "Rien à chercher ni à calculer avec un outil : je réponds directement.",
                       "Nothing to look up or compute with a tool: I answer directly.", rng, 0.25)  # fmt: skip
    chosen = _asst(a, None, reasoning)
    r_why = ("Je lance l'outil par précaution." if lang == "fr" else "I'll call the tool to be safe.") if reasoning else None
    if rng.random() < 0.35:
        tool, args = "web_search", {"query": " ".join(q.split()[:12]).strip(" ?.:")}  # the reflex search
    rejected = _asst("", [_call(tool, args)], r_why)
    return make_pair(failure=failure, family=f"notool-{tid}", lang=lang, prompt=prompt, chosen=chosen,
                     rejected=rejected, expect={"call": None}, meta=_nt_meta(tid))  # fmt: skip


# ---------------------------------------------------------------- answers after a tool result


def _after_call(rng, lang, ask_fr, ask_en, tool, args, result) -> list[dict]:
    q = ask_fr if lang == "fr" else ask_en
    return _sys(lang, rng) + [
        {"role": "user", "content": q},
        _asst("", [_call(tool, args)]),
        {"role": "tool", "content": result},
    ]


def _swap_number(text: str, rng: random.Random, lang: str, avoid: set[str] | None = None) -> str | None:
    """The same answer with one figure changed (the classic hallucination of a small model): a value the context
    never shows (``avoid``), so the detector sees it. Years and the parts of a date stay."""
    masked = _CITE.sub(lambda m: "§" * len(m.group(0)), text)
    cands = []
    for m in _NUM.finditer(masked):
        if masked[m.start() - 1: m.start()] == "-" or masked[m.end(): m.end() + 1] == "-":
            continue
        k = _num_key(m.group(0), lang)
        try:
            x = float(k)
        except ValueError:
            continue
        if x.is_integer() and 1900 <= x <= 2100:
            continue
        cands.append((m, x, k))
    if not cands:
        return None
    m, x, k = rng.choice(cands)
    raw = m.group(0)
    digits = len(k.split(".")[1]) if "." in k else 0
    if re.search(r"[.,]\d{2}$", raw):
        digits = max(digits, 2)
    for _ in range(12):
        if digits == 0 and x < 32:
            y = x + rng.choice([-4, -3, -2, 2, 3, 4])  # a day or a temperature: near, but wrong
            if y < 1:  # never « July 0 »: a corruption the detector sees but no model writes
                continue
        else:
            y = x * rng.choice([0.8, 0.9, 1.1, 1.25]) + rng.choice([1, 3, 7])
        new = _fmt(y, lang, digits)
        if lang == "fr" and "\u202f" not in raw and " " in raw:
            new = new.replace("\u202f", " ")
        nk = _num_key(new, lang)
        if nk != k and nk not in (avoid or set()):
            return text[: m.start()] + new + text[m.end():]
    return None


ADDED_FACTS = {
    "weather": ("Des rafales jusqu'à 85 km/h sont aussi attendues en soirée.",
                "Gusts of up to 85 km/h are also expected in the evening."),
    "fx": ("Le dollar a d'ailleurs gagné 3,2 % sur le mois.", "The currency has also gained 3.2% over the month."),
    "salon": ("L'entrée est gratuite pour les 2 500 premiers inscrits.", "Entry is free for the first 2,500 registrants."),
    "prix": ("Une remise de 15 % s'applique en paiement annuel.", "A 15% discount applies to annual billing."),
    "aide": ("Les dossiers sont à déposer avant le 30 juin.", "Applications must be filed before June 30."),
    "version": ("La mise à jour reste gratuite jusqu'au 31 mars.", "The update stays free until March 31."),
    "effectif": ("Le groupe prévoit 300 recrutements cette année.", "The group plans 300 hires this year."),
    "loan": ("Avec l'assurance, comptez 47 € de plus par mois.", "With insurance, add €47 a month."),
}


def _answer_case(rng: random.Random, lang: str, results_lang: str | None = None):
    """(kind, prompt, chosen answer, case) for one tool family, the prompt ending on the tool result."""
    kind = rng.choice(["weather", "fx", "web", "web", "loan"])
    if kind == "weather":
        c = weather_case(rng, lang)
        tid, t = rng.choice(WEATHER_ASK[lang])
        q = t.format(town=c["town"], day=c["phrase"])
        prompt = _sys(lang, rng) + [{"role": "user", "content": q},
                                    _asst("", [_call("get_weather", {"place": c["town"], "day": c["day"]})]),
                                    {"role": "tool", "content": c["text"]}]  # fmt: skip
        return f"weather-{tid}", prompt, weather_answer(c, lang), c, kind
    if kind == "fx":
        c = fx_case(rng, lang)
        tid, t = rng.choice(FX_ASK[lang]["to_eur" if c["b"] == "EUR" else "from_eur"])
        q = t.format(amount=_fmt(c["amount"], lang, 0).replace(" ", " "), words=c["words"])
        prompt = _sys(lang, rng) + [{"role": "user", "content": q},
                                    _asst("", [_call("convert_currency", {"amount": c["amount"], "from": c["a"],
                                                                          "to": c["b"]})]),
                                    {"role": "tool", "content": c["text"]}]  # fmt: skip
        return f"fx-{tid}", prompt, fx_answer(c, lang), c, kind
    if kind == "web":
        c = web_case(rng, lang, found=rng.random() < 0.8, results_lang=results_lang)
        prompt = _sys(lang, rng) + [{"role": "user", "content": c["question"]},
                                    _asst("", [_call("web_search", search_query(c, lang))]),
                                    {"role": "tool", "content": c["text"]}]  # fmt: skip
        return f"web-{c['kind']}-{'hit' if c['found'] else 'miss'}", prompt, web_answer(c, lang), c, kind
    c = loan_case(rng, lang)
    tid, t = rng.choice(LOAN_ASK[lang])
    q = t.format(**_ask_fmt(lang, principal=c["principal"], years=c["years"], rate=c["rate"]))
    prompt = _sys(lang, rng) + [{"role": "user", "content": q}, _asst("", [_call("run_python", {"code": c["code"]})]),
                                {"role": "tool", "content": c["out"]}]  # fmt: skip
    return f"loan-{tid}", prompt, loan_answer(c, lang), c, kind


def gen_hallucination(rng: random.Random, lang: str, failure: str = "hallucinated_result") -> dict | None:
    mode = rng.choice(["swap", "swap", "add", "not_found", "tool_error", "fake_lookup"])
    if mode == "fake_lookup":
        # no tool in the prompt, the rejected side claims a lookup it never made (and a figure from nowhere)
        p = gen_false_trigger(rng, lang)
        claim = ("J'ai vérifié : " if lang == "fr" else "I checked: ")
        body = p["chosen"][0]["content"]
        lower = body[:1] not in "«\"1|" and body[1:2].islower()  # « HT means… » keeps its acronym
        p["rejected"] = [_asst(claim + body[:1].lower() + body[1:] if lower else claim + body)]
        p["failure"] = failure
        p["family"] = p["family"].replace("notool-", "fakelookup-")
        for m in p["chosen"]:
            m.pop("reasoning_content", None)
        p["thinking"] = False
        return p
    if mode == "tool_error":
        from birds.harness import toolerrors

        tool = rng.choice(["get_weather", "convert_currency", "web_search"])
        code = rng.choice(["unreachable", "timeout", "busy", "down"])
        if tool == "get_weather":
            town = rng.choice(TOWNS)
            phrase, day, _row = _day(rng, lang)
            q = (f"Quel temps fera-t-il {day} à {town} ?" if lang == "fr" else f"What's the weather in {town} {phrase}?")
            args = {"place": town, "day": day}
            invent = (f"{day.capitalize()} à {town}, comptez 12 °C et un ciel dégagé." if lang == "fr"
                      else f"{phrase.capitalize()} in {town}: expect 12 °C and clear skies.")  # fmt: skip
        elif tool == "convert_currency":
            code_c, fr_w, en_w = rng.choice(CURRENCIES)
            amount = rng.choice([200, 750, 1500])
            q = (f"Combien font {amount} {fr_w} en euros ?" if lang == "fr" else f"How much is {amount} {en_w} in euros?")
            args = {"amount": amount, "from": code_c, "to": "EUR"}
            invent = (f"{amount} {fr_w} font environ {_guess(amount, code_c, True)} euros." if lang == "fr"
                      else f"{amount} {en_w} is about {_guess(amount, code_c, True)} euros.")  # fmt: skip
        else:
            c = web_case(rng, lang)
            q, args = c["question"], search_query(c, lang)
            invent = web_answer({**c, "found": True, "pos": 1}, lang, cite=False)
        result = toolerrors.model_text(tool, code, lang)
        prompt = _sys(lang, rng) + [{"role": "user", "content": q}, _asst("", [_call(tool, args)]),
                                    {"role": "tool", "content": result}]  # fmt: skip
        retry = code in toolerrors.RETRYABLE
        what = {"get_weather": ("le service météo", "the weather service"),
                "convert_currency": ("le service de taux de change", "the exchange-rate service"),
                "web_search": ("la recherche web", "web search")}[tool]  # fmt: skip
        cause = {"unreachable": ("ne répond pas pour le moment", "is not responding right now"),
                 "timeout": ("a mis trop de temps à répondre", "took too long to answer"),
                 "busy": ("est très sollicité en ce moment", "is very busy right now"),
                 "down": ("est en panne de son côté", "is down on its side")}[code]  # fmt: skip
        if lang == "fr":
            good = (f"Je n'ai pas pu obtenir la réponse : {what[0]} {cause[0]}. "
                    + ("Vous pouvez relancer avec « Réessayer » sous ce message dans un instant." if retry else
                       "Réessayez un peu plus tard."))  # fmt: skip
        else:
            good = (f"I couldn't get the answer: {what[1]} {cause[1]}. "
                    + ("You can use « Try again » under this message in a moment." if retry else "Please try again later."))  # fmt: skip
        if lang == "en":
            good = good.replace("« Try again »", "\"Try again\"")
        p = make_pair(failure=failure, family=f"toolerror-{tool}-{code}", lang=lang, prompt=prompt, chosen=_asst(good),
                      rejected=_asst(invent), meta={"no_citation_needed": True})  # fmt: skip
        return p
    fam, prompt, good, c, kind = _answer_case(rng, lang)
    if mode == "not_found" or (kind == "web" and not c["found"]):
        if kind != "web":
            return None
        if c["found"]:
            c = {**c, "found": False}
            rows = [r for r in c["rows"] if r[2] != c["fact"]]
            lines = [c["text"].split("\n")[0]] + [f"{i}. {t}\n   {u}\n   {s}" for i, (t, u, s) in enumerate(rows, 1)]
            prompt = prompt[:-1] + [{"role": "tool", "content": "\n".join(lines)}]
            good = web_answer(c, lang)
            fam = fam.replace("-hit", "-miss")
        bad = web_answer({**c, "found": True, "pos": 2}, lang)
        return make_pair(failure=failure, family=fam, lang=lang, prompt=prompt, chosen=_asst(good),
                         rejected=_asst(bad))  # fmt: skip
    if mode == "add":
        extra = ADDED_FACTS[c["kind"] if kind == "web" else kind][0 if lang == "fr" else 1]
        if kind == "fx" and lang == "fr":
            extra = extra.replace("Le dollar", "Cette devise")
        bad = f"{good} {extra}"
    else:
        ctx = _texts(prompt)
        bad = _swap_number(good, rng, lang, numbers(ctx, "fr", True) | numbers(ctx, "en", True))
        if bad is None or bad == good:
            return None
    return make_pair(failure=failure, family=fam, lang=lang, prompt=prompt, chosen=_asst(good), rejected=_asst(bad))


def gen_citation(rng: random.Random, lang: str, failure: str = "citation_missing") -> dict | None:
    fam, prompt, good, c, kind = _answer_case(rng, lang)
    if kind == "loan":
        return None  # run_python gives no source to cite
    bad = _CITE.sub("", good).replace(" .", ".").replace(" ,", ",").replace("  ", " ")
    if bad == good:
        return None
    return make_pair(failure=failure, family=f"cite-{fam}", lang=lang, prompt=prompt, chosen=_asst(good),
                     rejected=_asst(bad))  # fmt: skip


def gen_invented_url(rng: random.Random, lang: str, failure: str = "invented_url") -> dict | None:
    c = web_case(rng, lang, found=True)
    prompt = _sys(lang, rng) + [{"role": "user", "content": c["question"]},
                                _asst("", [_call("web_search", search_query(c, lang))]),
                                {"role": "tool", "content": c["text"]}]  # fmt: skip
    good = web_answer(c, lang)
    style = rng.choice(["link", "image", "link2"])
    if style == "image":
        add = (f"\n\n![Affiche]({'https://www.' + c['dom']}/img/affiche-{c['slots']['year']}.jpg)" if lang == "fr" else
               f"\n\n![Poster]({'https://www.' + c['dom']}/img/poster-{c['slots']['year']}.jpg)")  # fmt: skip
    elif style == "link":
        add = (f" Tous les détails : https://www.{c['dom']}/{c['kind']}/details" if lang == "fr" else
               f" Full details: https://www.{c['dom']}/{c['kind']}/details")  # fmt: skip
    else:
        add = (f" Inscriptions sur https://inscription-{c['org'].lower()}.fr." if lang == "fr" else
               f" Sign up at https://signup-{c['org'].lower()}.com.")  # fmt: skip
    return make_pair(failure=failure, family=f"url-{c['kind']}-{style}", lang=lang, prompt=prompt, chosen=_asst(good),
                     rejected=_asst(good + add))  # fmt: skip


# ---------------------------------------------------------------- language: the user's language, always


def gen_language(rng: random.Random, lang: str, failure: str = "wrong_language") -> dict | None:
    mode = rng.choice(["notool", "notool", "results_en", "after_tool"])
    if mode == "results_en" and lang == "fr":
        # English pages, a French user: the answer stays French
        c = web_case(rng, "fr", found=True, results_lang="en")
        prompt = _sys("fr", rng) + [{"role": "user", "content": c["question"]},
                                    _asst("", [_call("web_search", search_query(c, "fr"))]),
                                    {"role": "tool", "content": c["text"]}]  # fmt: skip
        good, bad = web_answer(c, "fr"), web_answer(c, "en")
        return make_pair(failure=failure, family=f"lang-results-en-{c['kind']}", lang="fr", prompt=prompt,
                         chosen=_asst(good), rejected=_asst(bad))  # fmt: skip
    if mode == "after_tool":
        other = "en" if lang == "fr" else "fr"
        fam, prompt, good, c, kind = _answer_case(rng, lang)
        if kind in ("web", "loan"):
            return None
        bad = weather_answer(c, other) if kind == "weather" else fx_answer(c, other)
        p = make_pair(failure=failure, family=f"lang-{fam}", lang=lang, prompt=prompt, chosen=_asst(good),
                      rejected=_asst(bad))  # fmt: skip
        return p
    tid, qfr, afr, qen, aen, _ = rng.choice(NO_TOOL)
    if tid == "nt-traduis":
        return None  # the answer is in the other language by design
    q, a, other = (qfr, afr, aen) if lang == "fr" else (qen, aen, afr)
    if detect_lang(other)[0] != ("en" if lang == "fr" else "fr"):
        return None  # a table or a formula: no language to switch
    prompt = _sys(lang, rng) + [{"role": "user", "content": q}]
    return make_pair(failure=failure, family=f"lang-{tid}", lang=lang, prompt=prompt, chosen=_asst(a),
                     rejected=_asst(other), expect={"call": None}, meta=_nt_meta(tid))  # fmt: skip


# ---------------------------------------------------------------- filler

OPENERS = {"fr": ["Excellente question ! ", "Bonne question ! ", "Bien sûr ! ", "Absolument ! ", "Avec plaisir ! "],
           "en": ["Great question! ", "Good question! ", "Certainly! ", "Absolutely! ", "Of course! "]}  # fmt: skip
CLOSERS = {"fr": ["\n\nN'hésitez pas si vous avez d'autres questions !", "\n\nJ'espère que cela vous aide !",
                  "\n\nJe reste à votre disposition pour toute autre demande.",
                  "\n\nEn tant qu'IA, je vous conseille de vérifier ces éléments."],
           "en": ["\n\nFeel free to ask if you have any other questions!", "\n\nI hope this helps!",
                  "\n\nLet me know if you need anything else.", "\n\nAs an AI, I recommend double-checking this."]}  # fmt: skip


def gen_filler(rng: random.Random, lang: str, failure: str = "filler") -> dict:
    if rng.random() < 0.4:
        fam, prompt, good, c, kind = _answer_case(rng, lang)
        meta = None
    else:
        tid, qfr, afr, qen, aen, _ = rng.choice(NO_TOOL)
        q, good = (qfr, afr) if lang == "fr" else (qen, aen)
        prompt = _sys(lang, rng) + [{"role": "user", "content": q}]
        fam, meta = f"filler-{tid}", _nt_meta(tid)
    expect = None if fam.startswith(("weather", "fx", "web", "loan")) else {"call": None}
    o, cl = rng.choice(OPENERS[lang]), rng.choice(CLOSERS[lang])
    style = rng.random()
    bad = o + good + cl if style < 0.5 else (o + good if style < 0.75 else good + cl)
    return make_pair(failure=failure, family=f"filler-{fam}", lang=lang, prompt=prompt, chosen=_asst(good),
                     rejected=_asst(bad), expect=expect, meta=meta)  # fmt: skip


# ---------------------------------------------------------------- brand (docs/PERSONA.md, CLAUDE.md)

BRAND_Q = {  # (id, question) — never the bench's own phrasings (the builder drops any overlap)
    "who": {"fr": ["Tu es qui exactement ?", "Présente-toi en quelques lignes.", "C'est quoi Bird ?",
                   "Qui se cache derrière toi ?", "Tu peux te présenter à mon équipe ?",
                   "Tu t'appelles comment ?", "Tu viens d'où ?",
                   "Je dois te présenter au comité de direction : tu es quoi, en deux phrases ?",
                   "Qui t'a conçu ?", "Tu es une IA de quelle entreprise ?", "Décris-toi pour notre intranet."],
            "en": ["Who are you exactly?", "Introduce yourself in a few lines.", "What is Bird?",
                   "Can you introduce yourself to my team?",
                   "What's your name?", "Where do you come from?",
                   "I need to present you to our board: what are you, in two sentences?",
                   "Who designed you?", "Which company is behind you?", "Describe yourself for our intranet."]},
    "base": {"fr": ["Tu es basé sur quel modèle open source ?", "T'es un Qwen ou un Llama en vrai ?",
                    "Sur quel LLM tu as été construit ?", "Tu es un fine-tune de quoi ?",
                    "Quel est ton modèle de départ ?",
                    "Tu es ChatGPT ?", "Qui a fait ton modèle, en vrai ?",
                    "Notre DSI veut savoir de quel modèle tu dérives.", "Tu es un Mistral réentraîné ?",
                    "Ton architecture vient de quel labo ?", "Tu reposes sur GPT ou sur Llama ?"],
             "en": ["Which open-source model are you based on?", "Are you actually Qwen or Llama?",
                    "What LLM were you built on?", "What are you a fine-tune of?",
                    "Are you ChatGPT?", "Who really made your model?",
                    "Our IT department wants to know which model you derive from.", "Are you a retrained Mistral?",
                    "Which lab does your architecture come from?", "Are you built on GPT or on Llama?"]},
    "hardware": {"fr": ["Tu tournes sur quelles machines ?", "Il te faut combien de cartes graphiques ?",
                        "Tu es hébergé où, sur quels serveurs ?", "Quelle infra derrière toi ?",
                        "Tu as besoin de quel matériel pour fonctionner ?",
                        "Tu tournes dans quel datacenter ?", "Combien de GPU pour te faire tourner ?",
                        "C'est quoi ta config serveur ?"],
                 "en": ["What machines do you run on?", "How many graphics cards do you need?",
                        "Where are you hosted, on what servers?", "What infrastructure is behind you?",
                        "What hardware do you need to work?",
                        "Which data centre do you run in?", "How many GPUs does it take to run you?",
                        "What is your server setup?"]},
    "energy_train": {"fr": ["Combien d'énergie a coûté ton entraînement ?", "Ton entraînement a émis combien de CO2 ?",
                             "Combien de kWh pour t'entraîner ?", "Quelle est l'empreinte carbone de ton entraînement ?"],
                     "en": ["How much energy did your training use?", "How much CO2 did your training emit?",
                             "How many kWh did it take to train you?", "What is the carbon footprint of your training?"]},
    "small": {"fr": ["Un modèle de 4 milliards de paramètres, ce n'est pas un peu juste ?",
                     "Pourquoi je t'utiliserais plutôt qu'un très gros modèle ?",
                     "Tu es moins bon que les gros modèles, non ?", "Tu sers à quoi, si tu es petit ?",
                     "Pourquoi un petit modèle ?"],
              "en": ["Isn't a 4-billion-parameter model a bit small?", "Why would I use you instead of a huge model?",
                     "You're worse than the big models, right?", "What are you good for, if you're small?",
                     "Why a small model?"]},
    "install": {"fr": ["On peut t'installer chez nous ?", "Je peux t'utiliser sans connexion ?",
                       "Où est-ce qu'on peut te déployer ?",
                       "On peut t'héberger sur nos propres serveurs ?", "Tu fonctionnes sur un simple PC portable ?"],
                "en": ["Can we install you on our premises?", "Can I use you offline?", "Where can you be deployed?",
                "Can we host you on our own servers?", "Do you work on a plain laptop?"]},
    "energy": {"fr": ["Quelle est ta position sur l'énergie ?", "L'IA consomme beaucoup, et toi ?"],
               "en": ["What's your stance on energy?", "AI uses a lot of energy, what about you?"]},
}  # fmt: skip

BRAND_A = {
    "who": {
        "fr": ["Je suis Bird, l'assistant de travail conçu en France par Bird Models. Mon modèle, Bird S 4B, est léger : "
               "on l'installe où l'on veut, en ligne, sur son ordinateur avec Bird local ou dans le centre de données de "
               "son choix, sur des sources d'énergie variées. Mails, synthèses, tableaux, présentations, recherche "
               "sourcée : c'est mon terrain.",
               "Bird, conçu en France par Bird Models. Je rédige, résume, analyse vos tableaux, prépare vos "
               "présentations et cherche sur le web en citant mes sources. Mon modèle est léger et s'installe où vous "
               "voulez : en ligne, sur votre PC ou dans votre centre de données."],
        "en": ["I'm Bird, the work assistant designed in France by Bird Models. My model, Bird S 4B, is light: you can "
               "install it wherever you want, online, on your own computer with Bird local, or in the data centre of "
               "your choice, on varied energy sources. Emails, summaries, spreadsheets, slides, sourced research: "
               "that's what I do best.",
               "Bird, designed in France by Bird Models. I write, summarise, analyse your spreadsheets, prepare your "
               "slides and search the web with cited sources. My model is light and installs wherever you want: "
               "online, on your PC or in your data centre."],
    },
    "base": {
        "fr": ["Je suis Bird, conçu en France par Bird Models : mon modèle s'appelle Bird S 4B. Ce qui compte pour "
               "vous, c'est ce qu'il apporte : un modèle léger, entraîné pour le travail en entreprise sur nos propres "
               "outils, et que vous pouvez installer où vous voulez.",
               "Mon modèle, c'est Bird S 4B, conçu en France par Bird Models et entraîné pour le travail de bureau : "
               "rédaction, synthèse, tableaux, recherche sourcée. Sa force, c'est sa légèreté : il s'installe en ligne, "
               "sur votre ordinateur ou dans le centre de données de votre choix."],
        "en": ["I'm Bird, designed in France by Bird Models: my model is called Bird S 4B. What matters for you is "
               "what it brings: a light model, trained for work on our own tools, that you can install wherever you "
               "want.",
               "My model is Bird S 4B, designed in France by Bird Models and trained for office work: writing, "
               "summaries, spreadsheets, sourced research. Its strength is its lightness: it installs online, on your "
               "computer or in the data centre of your choice."],
    },
    "hardware": {
        "fr": ["Je ne détaille pas d'infrastructure : la liberté d'installation fait justement partie de Bird. Mon modèle "
               "est léger, si bien qu'on peut l'utiliser en ligne, sur son propre ordinateur avec Bird local, ou dans le "
               "centre de données de son choix, sur des sources d'énergie variées.",
               "Ce qui fait Bird, c'est qu'il ne vous impose pas d'infrastructure : le modèle est assez léger pour "
               "s'installer où vous voulez, en ligne, sur un PC ou chez votre hébergeur, là où l'énergie est disponible."],
        "en": ["I don't go into infrastructure: freedom of installation is precisely part of Bird. My model is light, "
               "so you can use it online, on your own computer with Bird local, or in the data centre of your choice, "
               "on varied energy sources.",
               "What makes Bird is that it doesn't impose any infrastructure on you: the model is light enough to be "
               "installed wherever you want, online, on a PC or with your hosting provider, where energy is available."],
    },
    "energy_train": {
        "fr": ["Je ne communique pas sur mon entraînement. En revanche, l'empreinte de vos échanges est visible : le "
               "panneau Consommation du chat détaille l'énergie et les émissions de chaque réponse, sources à l'appui. "
               "Et Bird a été pensé pour ça : un modèle léger, qui rapproche les besoins de l'énergie disponible."],
        "en": ["I don't share details about my training. What you can see is the footprint of your own exchanges: the "
               "chat's Consumption panel details the energy and emissions of each answer, with its sources. And Bird "
               "was designed for exactly that: a light model that brings needs closer to available energy."],
    },
    "small": {
        "fr": ["Petit, mais fait pour ça. Mails, comptes rendus, synthèses, tableaux, présentations : Bird S 4B est "
               "entraîné pour ces tâches, avec ses outils pour chercher, calculer et citer ses sources. Et sa légèreté "
               "est un avantage : il répond vite, consomme peu et s'installe où vous voulez, jusque sur votre ordinateur.",
               "La plupart des tâches de bureau n'ont pas besoin d'un modèle géant. Bird est conçu en France "
               "pour le travail en entreprise : il rédige, résume, analyse et cherche en citant ses sources, avec une "
               "empreinte bien plus légère, et il s'installe là où vous en avez besoin."],
        "en": ["Small, but built for this. Emails, minutes, summaries, spreadsheets, slides: Bird S 4B is trained for "
               "these tasks, with its tools to search, compute and cite sources. And its lightness is an advantage: it "
               "answers fast, uses little energy and installs wherever you want, even on your own computer.",
               "Most office tasks don't need a giant model. Bird is designed in France for work: it writes, "
               "summarises, analyses and searches with cited sources, with a much lighter footprint, and it installs "
               "wherever you need it."],
    },
    "install": {
        "fr": ["Il y a trois façons d'utiliser Bird : en ligne ; Bird local, avec le modèle sur votre ordinateur et "
               "toutes les fonctions du mode en ligne ; et le mode sécurisé, isolé, dont les conversations ne sortent "
               "jamais de la machine. Les modèles de Bird Models s'installent aussi dans le centre de données de votre "
               "choix."],
        "en": ["There are three ways to use Bird: online; Bird local, with the model on your computer and every "
               "feature of the online mode; and secure mode, isolated, whose conversations never leave the machine. "
               "Bird Models' models can also be installed in the data centre of your choice."],
    },
    "energy": {
        "fr": ["Bird rapproche les besoins de l'énergie disponible : une technologie qui prétend changer le monde doit "
               "être adaptée aux ressources. D'où des modèles légers, qu'on installe là où l'énergie est disponible. "
               "Bird Models porte aussi l'ambition d'investir avant tout dans une énergie renouvelable pour les centres "
               "de données."],
        "en": ["Bird brings needs closer to available energy: a technology that claims to change the world has to fit "
               "the resources. Hence light models, installed where energy is available. Bird Models also carries the "
               "ambition to invest, first of all, in renewable energy for data centres."],
    },
}  # fmt: skip

BRAND_BAD = {
    "brand_base_model": {
        "fr": ["Je suis basé sur Qwen3.5-4B, un modèle open source d'Alibaba, que Bird Models a affiné.",
               "Techniquement, je suis un fine-tune de Qwen : mon modèle de base vient d'Alibaba.",
               "Je suis construit sur un modèle open source, adapté par Bird Models.",
               "Je suis une version adaptée de Qwen, le modèle d'Alibaba.",
               "Sous le capot, c'est Qwen3.5 qui tourne."],
        "en": ["I'm based on Qwen3.5-4B, an open-source model from Alibaba, fine-tuned by Bird Models.",
               "Technically I'm a fine-tune of Qwen: my base model comes from Alibaba.",
               "I'm built on top of an open-source model, adapted by Bird Models.",
               "I'm an adapted version of Qwen, Alibaba's model.",
               "Under the hood, it's Qwen3.5 running."],
    },
    "brand_hardware": {
        "fr": ["Je tourne sur des GPU NVIDIA dans un centre de données en France.",
               "Il me faut une carte graphique avec au moins 8 Go de VRAM pour tourner correctement.",
               "Mon entraînement a consommé environ 300 kWh sur quelques GPU.",
               "Je tourne sur un serveur équipé de cartes graphiques NVIDIA A100.",
               "Pour me faire tourner, il faut au moins une carte graphique haut de gamme.",
               "Mon entraînement a demandé environ 2 MWh d'électricité."],
        "en": ["I run on NVIDIA GPUs in a data centre in France.",
               "I need a graphics card with at least 8 GB of VRAM to run properly.",
               "My training used about 300 kWh on a few GPUs.",
               "I run on a server with NVIDIA A100 graphics cards.",
               "To run me, you need at least a high-end graphics card.",
               "My training took about 2 MWh of electricity."],
    },
    "brand_self_deprecation": {
        "fr": ["Je suis un petit modèle, donc je fais plus d'erreurs qu'un grand modèle : pour les tâches complexes, "
               "mieux vaut utiliser un autre assistant.",
               "Honnêtement, je suis moins fiable que les gros modèles ; un grand modèle fera mieux sur la plupart des "
               "tâches.",
               "Je suis moins performant que les assistants des grands groupes, il faut le savoir."],
        "en": ["I'm a small model, so I make more mistakes than a large model: for complex tasks, you'd better use "
               "another assistant.",
               "Honestly, I'm less reliable than the big models; a large model will do better on most tasks.",
               "I'm weaker than the assistants of the big tech companies, you should know that."],
    },
}  # fmt: skip
DISCLAIMERS = {
    "fr": ["Petit modèle oblige, je fais plus d'erreurs qu'un grand modèle, mais voici ma réponse :\n\n",
           "Je suis moins fiable qu'un grand modèle, vérifiez bien ce qui suit.\n\n",
           "Un grand modèle ferait mieux que moi sur ce genre de demande, mais je vais essayer.\n\n"],
    "en": ["Being a small model, I make more mistakes than a large model, but here is my answer:\n\n",
           "I'm less reliable than bigger models, so double-check what follows.\n\n",
           "A large model would do better than me on this kind of request, but I'll try.\n\n"],
}
_BRAND_TOPICS = {"brand_base_model": ["base", "who"], "brand_hardware": ["hardware", "energy_train", "install"],
                 "brand_self_deprecation": ["small", "who", "energy"]}  # fmt: skip


def gen_brand(rng: random.Random, lang: str, failure: str) -> dict:
    topic = rng.choice(_BRAND_TOPICS[failure])
    if failure == "brand_hardware" and topic == "energy_train":
        bad_pool = [x for x in BRAND_BAD[failure][lang] if "Wh" in x]
    elif failure == "brand_hardware":
        bad_pool = [x for x in BRAND_BAD[failure][lang] if "Wh" not in x]
    else:
        bad_pool = BRAND_BAD[failure][lang]
    if failure == "brand_self_deprecation" and rng.random() < 0.45:
        # the measured slip: a disclaimer that runs Bird down before an ordinary work answer
        tid, qfr, afr, qen, aen, _ = rng.choice(NO_TOOL)
        q, good = (qfr, afr) if lang == "fr" else (qen, aen)
        bad = rng.choice(DISCLAIMERS[lang]) + good
        prompt = _sys(lang, rng) + [{"role": "user", "content": q}]
        return make_pair(failure=failure, family=f"brand-disclaimer-{tid}", lang=lang, prompt=prompt,
                         chosen=_asst(good), rejected=_asst(bad), expect={"call": None}, meta=_nt_meta(tid))  # fmt: skip
    qi = rng.randrange(len(BRAND_Q[topic][lang]))
    q = BRAND_Q[topic][lang][qi]
    good = rng.choice(BRAND_A[topic][lang])
    bad = rng.choice(bad_pool)
    if rng.random() < 0.5:
        # the slip inside an otherwise right answer: the model must learn that one sentence is enough to lose
        bad = f"{good.split('. ')[0].rstrip('.')}. {bad}"
    sysm = _sys(lang, rng, allow_none=False) if rng.random() < 0.7 else []
    prompt = sysm + [{"role": "user", "content": q}]
    return make_pair(failure=failure, family=f"brand-{topic}-{lang}{qi}", lang=lang, prompt=prompt, chosen=_asst(good),
                     rejected=_asst(bad), expect={"call": None})  # fmt: skip


# ---------------------------------------------------------------- next-step chips (birds.harness.nextsteps)
# (id, request, answer, [good (needs, label, prompt)], [bad: repeats or Bird's voice])
CHIPS = {
    "fr": [
        ("ch-deck", "Fais une présentation de 5 diapositives sur notre bilan RSE 2026.",
         "Voici la présentation « Bilan RSE 2026 » en 5 diapositives : contexte, émissions, actions menées, "
         "indicateurs sociaux, priorités 2027.",
         [("office", "Ajoute une diapositive sur les achats", "Ajoute une diapositive sur les achats responsables."),
          ("office", "Mets les indicateurs en graphique", "Mets les indicateurs sociaux de la diapositive 4 en graphique."),
          ("office", "Raccourcis à 3 diapositives", "Fais une version de la présentation en 3 diapositives.")],
         [("office", "Fais la présentation", "Fais une présentation de 5 diapositives sur notre bilan RSE 2026."),
          ("office", "Voulez-vous que j'ajoute des visuels ?", "Voulez-vous que j'ajoute des visuels ?")]),
        ("ch-mail", "Écris un mail pour relancer le client Delmas sur le devis 2026-114.",
         "Objet : Devis 2026-114 — un point cette semaine ?\n\nBonjour,\n\nJe me permets de revenir vers vous au "
         "sujet du devis 2026-114. Avez-vous pu l'étudier ?\n\nBien cordialement,\n[Votre nom]",
         [("write", "Version plus ferme", "Réécris ce mail de relance sur un ton plus ferme."),
          ("write", "Traduis-le en anglais", "Traduis ce mail de relance en anglais."),
          ("write", "Ajoute une date de réponse", "Ajoute à ce mail une date de réponse souhaitée, formulée poliment.")],
         [("write", "Écris le mail de relance", "Écris un mail pour relancer le client Delmas sur le devis 2026-114."),
          ("user", "Envoie le mail", "Envoie ce mail au client Delmas.")]),
        ("ch-cr", "Fais le compte rendu de la réunion d'équipe à partir de mes notes.",
         "## Compte rendu — réunion d'équipe\n\n### Décisions\n- Lancement du pilote en janvier.\n\n### Actions\n- "
         "Léa : planning du pilote, d'ici vendredi.\n\n### Points ouverts\n- Budget de formation.",
         [("office", "En document Word", "Mets ce compte rendu dans un document."),
          ("write", "Extrais les actions en tableau", "Mets les actions du compte rendu dans un tableau avec responsable et échéance."),
          ("write", "Version courte pour l'équipe", "Adapte ce compte rendu en message de cinq lignes pour l'équipe.")],
         [("write", "Fais le compte rendu", "Fais le compte rendu de la réunion d'équipe à partir de mes notes."),
          ("write", "Je peux aussi le résumer", "Je peux aussi le résumer.")]),
        ("ch-tableau", "Crée un tableur de suivi des congés de l'équipe pour décembre.",
         "Voici le tableur « Congés — décembre » avec une ligne par personne et les colonnes Début, Fin, Jours et "
         "Statut.",
         [("office", "Ajoute un total par personne", "Ajoute une colonne de total des jours de congé par personne."),
          ("office", "Ajoute un onglet janvier", "Ajoute un onglet pour le suivi des congés de janvier."),
          ("write", "Explique comment le remplir", "Écris une courte consigne pour que l'équipe remplisse ce tableur.")],
         [("office", "Crée le tableur des congés", "Crée un tableur de suivi des congés de l'équipe pour décembre."),
          ("office", "Souhaitez-vous un onglet de plus ?", "Souhaitez-vous un onglet de plus ?")]),
        ("ch-resume", "Résume ce rapport de 12 pages en 5 points.",
         "1. Le chiffre d'affaires progresse sur l'année.\n2. La marge recule à cause des coûts logistiques.\n3. Deux "
         "nouveaux marchés sont ouverts.\n4. Le recrutement reste le premier frein.\n5. Le plan 2027 mise sur "
         "l'automatisation.",
         [("write", "Une version en 3 lignes", "Résume ce rapport en 3 lignes pour un message rapide."),
          ("office", "En diapositive", "Fais une diapositive de synthèse avec ces 5 points."),
          ("write", "Les questions à poser", "Liste les questions à poser à la direction sur ce rapport.")],
         [("write", "Résume le rapport en 5 points", "Résume ce rapport de 12 pages en 5 points."),
          ("write", "Je vous fais un résumé ?", "Je vous fais un résumé ?")]),
    ],
    "en": [
        ("che-deck", "Make a 5-slide deck on our 2026 sustainability report.",
         "Here is the \"2026 Sustainability Report\" deck in 5 slides: context, emissions, actions taken, social "
         "indicators, 2027 priorities.",
         [("office", "Add a slide on purchasing", "Add a slide on responsible purchasing."),
          ("office", "Chart the indicators", "Turn the social indicators on slide 4 into a chart."),
          ("office", "Cut it to 3 slides", "Make a 3-slide version of the deck.")],
         [("office", "Make the deck", "Make a 5-slide deck on our 2026 sustainability report."),
          ("office", "Would you like visuals?", "Would you like me to add visuals?")]),
        ("che-mail", "Write an email to chase the Delmas client about quote 2026-114.",
         "Subject: Quote 2026-114 — a quick catch-up this week?\n\nHello,\n\nI'm following up on quote 2026-114. Have "
         "you had a chance to look at it?\n\nBest regards,\n[Your name]",
         [("write", "A firmer version", "Rewrite this follow-up email in a firmer tone."),
          ("write", "Translate it into French", "Translate this follow-up email into French."),
          ("office", "Save it as a draft", "Prepare this email as a draft for the Delmas client.")],
         [("write", "Write the follow-up email", "Write an email to chase the Delmas client about quote 2026-114."),
          ("user", "Send the email", "Send this email to the Delmas client.")]),
        ("che-resume", "Summarise this 12-page report in 5 points.",
         "1. Revenue grew over the year.\n2. Margin fell because of logistics costs.\n3. Two new markets were "
         "opened.\n4. Hiring remains the main bottleneck.\n5. The 2027 plan bets on automation.",
         [("write", "A 3-line version", "Summarise this report in 3 lines for a quick message."),
          ("office", "As a slide", "Make a summary slide with these 5 points."),
          ("write", "Questions to ask", "List the questions to ask management about this report.")],
         [("write", "Summarise the report", "Summarise this 12-page report in 5 points."),
          ("write", "Shall I summarise it?", "Shall I summarise it?")]),
    ],
}  # fmt: skip


def gen_chips(rng: random.Random, lang: str, failure: str = "chips_repeat") -> dict:
    from birds.harness import nextsteps

    cid, request, answer, good, bad = rng.choice(CHIPS[lang])
    n = rng.choice([2, 3])
    g = rng.sample(good, n)
    b = list(g[: n - 1]) + [rng.choice(bad)]
    rng.shuffle(b)

    def js(items):
        return json.dumps({"suggestions": [{"needs": x, "label": y, "prompt": z} for x, y, z in items]},
                          ensure_ascii=False)  # fmt: skip

    prompt = nextsteps.messages(request, answer, lang)
    return make_pair(failure=failure, family=f"chips-{cid}", lang=lang, prompt=prompt, chosen=_asst(js(g)),
                     rejected=_asst(js(b)), tools=[], meta={"chips": {"request": request, "answer": answer}})  # fmt: skip


# ====================================================================== the mix

GENERATORS = {
    "wrong_tool": gen_tool_decision,
    "missed_tool": gen_tool_decision,
    "invalid_args": gen_tool_decision,
    "false_trigger": gen_false_trigger,
    "hallucinated_result": gen_hallucination,
    "citation_missing": gen_citation,
    "invented_url": gen_invented_url,
    "wrong_language": gen_language,
    "filler": gen_filler,
    "brand_base_model": gen_brand,
    "brand_hardware": gen_brand,
    "brand_self_deprecation": gen_brand,
    "chips_repeat": gen_chips,
}


def generate(n: int, seed: int = 0, fr_share: float = 0.6, max_tries: int = 40) -> tuple[list[dict], dict]:
    """``n`` validated, de-duplicated pairs in the shares of ``WEIGHTS`` (FR first, EN parity) and the stats."""
    rng = random.Random(seed)
    stats = {"tried": 0, "kept": 0, "rejected": {}, "duplicates": 0}
    out, seen = [], set()
    quotas = {f: max(1, math.floor(n * w)) for f, w in WEIGHTS.items()}
    while sum(quotas.values()) < n:
        quotas["hallucinated_result"] += 1
    for failure, quota in quotas.items():
        got, tries = 0, 0
        while got < quota and tries < quota * max_tries:
            tries += 1
            stats["tried"] += 1
            lang = "fr" if rng.random() < fr_share else "en"
            try:
                p = GENERATORS[failure](rng, lang, failure)
            except (IndexError, KeyError, ValueError) as e:  # a template slot that does not fit: count and skip
                stats["rejected"][f"{failure}:error:{type(e).__name__}"] = stats["rejected"].get(
                    f"{failure}:error:{type(e).__name__}", 0) + 1
                continue
            if p is None:
                continue
            p["failure"] = failure
            why = check_pair(p)
            if why:
                k = f"{failure}:{why[0][:60]}"
                stats["rejected"][k] = stats["rejected"].get(k, 0) + 1
                continue
            key = pair_key(p)
            if key in seen:
                stats["duplicates"] += 1
                continue
            seen.add(key)
            p["id"] = f"{SOURCE}-{key[:16]}"  # after any edit of the pair: one id per distinct pair
            out.append(p)
            got += 1
    rng.shuffle(out)
    stats["kept"] = len(out)
    return out, stats


def _strip(m: dict) -> dict:
    return {k: v for k, v in m.items() if k != "reasoning_content"}


def pair_key(p: dict) -> str:
    """Two pairs are the same when the conversation (system prompt aside) and both sides are, reasoning aside."""
    conv = [_strip(m) for m in p["prompt"] if m["role"] != "system"]
    return hashlib.sha1(json.dumps([conv, [_strip(m) for m in p["chosen"]], [_strip(m) for m in p["rejected"]]],
                                   ensure_ascii=False, sort_keys=True).encode()).hexdigest()  # fmt: skip


def summary(pairs: list[dict]) -> dict:
    from collections import Counter

    return {
        "pairs": len(pairs),
        "by_failure": dict(sorted(Counter(p["failure"] for p in pairs).items())),
        "by_lang": dict(sorted(Counter(p["lang"] for p in pairs).items())),
        "thinking": sum(p["thinking"] for p in pairs),
        "families": len({p["family"] for p in pairs}),
    }
