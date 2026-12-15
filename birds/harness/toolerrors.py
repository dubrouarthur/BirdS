"""Calm, coded failures of Bird's data tools: what the person reads, what the model is told, what the card offers.

A provider can time out, refuse (429), break (5xx), move a page (404) or answer garbage. Until now the step showed the
transport's own words (« HTTP 503 », « the service could not be reached (ReadTimeout) », English in a French chat) and
the model read « Error: HTTP 503 » with nothing to stop it from writing a forecast or a price from memory.

``describe(tool, outcome, message, lang)`` turns a failure into:

- ``code``: one of ``CODES`` (``unreachable``, ``timeout``, ``busy``, ``down``, ``not_found``, ``bad_answer``,
  ``empty``, ``limit``); ``""`` when the message is not a provider failure (an argument the tool asks the model to fix,
  « commune is empty: ask the user… »): that message is kept as it is, it is an instruction;
- ``summary``: one calm sentence for people, in their language, naming what is unavailable and what to do;
- ``model``: what the model reads instead of the raw error: say it in one sentence, invent nothing (no figure, no
  forecast, no address), the card offers « Réessayer ».

Pure: no I/O. Used by ``Agent._execute`` (step info and model text), the server's step event and the « unavailable »
card (``birds/web/widgets.py``). Measured by ``scripts/tools_audit.py`` (docs/measures/tools-audit-2026-12-02.md).
"""

from __future__ import annotations

import re

CODES = ("unreachable", "timeout", "busy", "down", "not_found", "refused", "bad_answer", "empty", "limit")
RETRYABLE = {"unreachable", "timeout", "busy", "down", "bad_answer"}

# what is unavailable, per tool (FR, EN): the subject of the sentence
WHAT: dict[str, tuple[str, str]] = {
    "get_weather": ("La météo", "The weather forecast"),
    "find_places": ("La recherche de lieux", "The place search"),
    "find_company": ("L'annuaire des entreprises", "The company register"),
    "convert_currency": ("Le taux de change de la BCE", "The ECB exchange rate"),
    "work_calendar": ("Le calendrier officiel", "The official calendar"),
    "lookup_entity": ("Wikipédia", "Wikipedia"),
    "get_statistics": ("La statistique officielle", "The official statistics"),
    "find_tenders": ("Le BOAMP (appels d'offres)", "The BOAMP (public tenders)"),
    "find_papers": ("La recherche de publications", "The scholarly search"),
    "find_commune": ("La base des communes", "The commune register"),
    "get_quote": ("Le cours demandé", "The requested price"),
    "route_travel": ("Le calcul d'itinéraire", "The route planner"),
    "check_identifier": ("Le registre de vérification", "The verification register"),
    "water_quality": ("Les analyses d'eau (Hub'Eau)", "The water checks (Hub'Eau)"),
    "groundwater_level": ("Le relevé des nappes (Hub’Eau)", "The groundwater report (Hub’Eau)"),
    "station_traffic": ("Le relevé de fréquentation des gares (SNCF)", "The station traffic report (SNCF)"),
    "energy_now": ("Les données éCO2mix de RTE", "RTE's éCO2mix data"),
    "air_quality": ("La qualité de l'air (Open-Meteo)", "The air-quality data (Open-Meteo)"),
    "natural_risks": ("Géorisques", "Géorisques"),
    "energy_label": ("Les données DPE de l'ADEME", "ADEME's DPE data"),
    "find_medicine": ("La base de données publique des médicaments", "The public medicines database"),
    "fuel_prices": ("Les prix des carburants (données ouvertes du gouvernement)", "The fuel price data (French government)"),
    "find_school": ("L'Annuaire de l'éducation", "The French education directory"),
    "read_page": ("La page demandée", "The requested page"),
    "look_at_site": ("Le site demandé", "The requested site"),
    "find_recipe": ("La recherche de recettes", "The recipe search"),
    "generate_image": ("La génération d'image", "Image generation"),  # birds/harness/tools/image.py
    # Bird Runner (birds/harness/runner.py): only its own failures (RUNNER_SAID), never what a program printed
    "run_python": ("L'ordinateur distant de Bird", "Bird's remote computer"),
    "file_job": ("L'ordinateur distant de Bird", "Bird's remote computer"),
}
RUNNER_TOOLS = frozenset({"run_python", "file_job"})
RUNNER_SAID = "the remote computer "  # how every RunnerError starts: unreachable, busy, refused, not isolated, full
# find_demarche is not listed: it reads the local Service-Public index (scripts/demarches_import.py), never the
# network at question time, so no upstream can fail; a missing index is said by the tool itself
NETWORK_TOOLS = frozenset(WHAT)

# The site's own content is unusable, even though its server responded. A different page is needed.
SITE_NO_HTML = "this address is not a web page (no HTML): give the address of a page of the site."
SITE_NO_STYLE = "Bird could not read any design from this page (no style it could see): choose another page of the site."

# the cause, then what to do (FR, EN)
_CAUSE = {
    "unreachable": (("ne répond pas pour le moment", "réessayez dans un instant"),
                    ("is not answering right now", "try again in a moment")),
    "timeout": (("a mis trop de temps à répondre", "réessayez dans un instant"),
                ("took too long to answer", "try again in a moment")),
    "busy": (("est très sollicité en ce moment", "réessayez dans une minute"),
             ("is very busy right now", "try again in a minute")),
    "down": (("est en panne de son côté", "réessayez un peu plus tard"),
             ("is failing on its side", "try again a little later")),
    "not_found": (("est introuvable à cette adresse", "vérifiez le lien"),
                  ("cannot be found at this address", "check the link")),
    "refused": (("refuse l'accès", "essayez une autre source"),
                ("refuses access", "try another source")),
    "bad_answer": (("a renvoyé une réponse illisible", "réessayez dans un instant"),
                   ("sent back an unreadable answer", "try again in a moment")),
    "empty": (("n'a renvoyé aucune donnée pour cette demande", "essayez une autre période ou un autre nom"),
              ("returned no data for this request", "try another period or name")),
    "limit": (("a atteint la limite de recherches de cette réponse", "posez la suite dans un nouveau message"),
              ("reached the lookup limit of this answer", "ask the rest in a new message")),
}  # fmt: skip

# provider and transport messages (guard.py, opendata/http.py, geo.py, the tools' own « returned no … »)
_RULES: tuple[tuple[str, re.Pattern], ...] = (
    ("limit", re.compile(r"lookup limit", re.I)),
    ("busy", re.compile(r"HTTP 429|\bbusy\b|rate.?limit|too many requests|quota", re.I)),
    ("timeout", re.compile(r"took too long|too slow|timed? ?out|Timeout", re.I)),
    ("not_found", re.compile(r"HTTP 404|HTTP 410", re.I)),
    ("down", re.compile(r"HTTP 5\d\d", re.I)),
    ("refused", re.compile(r"HTTP (?:401|403|451)", re.I)),
    (
        "unreachable",
        re.compile(
            r"could not be reached|cannot resolve|unavailable|unreachable|ConnectError|"
            r"RemoteProtocolError|ReadError|connection",
            re.I,
        ),
    ),  # fmt: skip
    (
        "bad_answer",
        re.compile(
            r"invalid JSON|content type not allowed|damaged|too large|unreadable|HTTP 4\d\d|"
            r"holds no|returned no (?:list|table)",
            re.I,
        ),
    ),  # fmt: skip
    ("empty", re.compile(r"returned no data|returned nothing", re.I)),
)
# a policy refusal is never dressed up as an outage: the egress guard said no
_POLICY = re.compile(r"host (?:denied|not (?:in allowlist|allowed))|address not allowed|scheme not allowed|port not "
                     r"allowed|redirect to another site|with credentials|invalid URL|too many redirects", re.I)  # fmt: skip


def classify(outcome: str, message: str) -> str:
    """The calm code of a failure, or ``""`` (not a provider failure: keep the tool's own words)."""
    msg = str(message or "")
    if outcome == "crash":
        return "unreachable" if re.search(r"Timeout|ConnectError|HTTPError|ReadError", msg) else ""
    if _POLICY.search(msg):
        return ""
    for code, rx in _RULES:
        if rx.search(msg):
            return code
    return ""


def transient(error, info: dict | None = None) -> bool:
    """A failure that the very same call may not meet again: an outage, a timeout, a busy provider, a garbled answer.
    The repeat guard never counts such a call as done (agent.py): the model may run it again. A wrong argument, a
    refusal or a missing page fails the same way twice: that one stays a repeat."""
    if not error:
        return False
    code = str((info or {}).get("code") or "")
    if code.startswith("tool_"):
        return code[len("tool_") :] in RETRYABLE
    if code.startswith("page_"):
        return False
    return classify("error", str(error)) in RETRYABLE


def what(tool: str, lang: str) -> str:
    fr, en = WHAT.get(tool, ("Le service", "The service"))
    return en if lang == "en" else fr


def summary(tool: str, code: str, lang: str) -> str:
    """One calm sentence for people: « La météo ne répond pas pour le moment : réessayez dans un instant. »"""
    (cfr, afr), (cen, aen) = _CAUSE[code]
    subject = what(tool, lang)
    if lang == "en":
        return f"{subject} {cen}: {aen}."
    return f"{subject} {cfr} : {afr}."


def model_text(tool: str, code: str, lang: str) -> str:
    """What the model reads: the fact, the sentence to write, and that nothing may be made up. A page that failed is
    part of a research, not an outage: the model opens another search result (no « Réessayer » card for it)."""
    subject_fr, subject_en = WHAT.get(tool, ("Le service", "The service"))
    (cfr, afr), (cen, aen) = _CAUSE[code]
    if tool == "read_page":
        if lang == "en":
            return (f"Error ({code}): this page {cen}. Open another result of the search instead; if none is left, "
                    f"answer from the results you have and say this page could not be read. Invent no data it may "
                    f"have held.")  # fmt: skip
        return (f"Erreur ({code}) : cette page {cfr}. Ouvre plutôt un autre résultat de la recherche ; s'il n'y en a "
                f"plus, réponds avec les résultats que tu as et dis que cette page n'a pas pu être lue. N'invente "
                f"aucune donnée qu'elle pourrait contenir.")  # fmt: skip
    retry = code in RETRYABLE
    if lang == "en":
        return (f"Error ({code}): {subject_en} {cen}. Tell the user so in one or two sentences ({aen}"
                f"{'; the card under your answer offers « Try again »' if retry else ''}). Invent no data from memory: "
                f"no figure, forecast, price, address, date or result of {subject_en.lower()}. You may still answer the "
                f"rest of the request.")  # fmt: skip
    return (f"Erreur ({code}) : {subject_fr} {cfr}. Dis-le en une ou deux phrases ({afr}"
            f"{' ; la fiche sous ta réponse propose « Réessayer »' if retry else ''}). N'invente aucune donnée de "
            f"mémoire : ni chiffre, ni prévision, ni prix, ni adresse, ni date, ni résultat à la place de "
            f"{subject_fr[0].lower() + subject_fr[1:]}. Tu peux répondre au reste de la demande.")  # fmt: skip


# read_page's refusals that come from the page itself (birds.harness.tools.web.PageError): a sentence for people,
# never retryable (the same page fails the same way); the model keeps the tool's own « choose another result »
PAGE_CODES: dict[str, tuple[str, str]] = {
    "needs_browser": ("Page illisible sans navigateur (JavaScript ou cookies) : Bird passe à une autre source",
                      "Page unreadable without a browser (JavaScript or cookies): Bird moves to another source"),
    "no_text": ("Page sans texte lisible : Bird passe à une autre source",
                "Page with no readable text: Bird moves to another source"),
    "scanned_pdf": ("PDF scanné, sans texte : Bird passe à une autre source",
                    "Scanned PDF with no text: Bird moves to another source"),
    "pdf_slow": ("PDF trop long à lire : Bird passe à une autre source",
                 "PDF too slow to read: Bird moves to another source"),
    "pdf_broken": ("PDF illisible (chiffré ou abîmé) : Bird passe à une autre source",
                   "Unreadable PDF (encrypted or damaged): Bird moves to another source"),
    "adult": ("Site pour adultes : Bird ne le lit pas", "Adult site: Bird does not read it"),
}  # fmt: skip


def page_failure(code: str, lang: str = "fr") -> dict | None:
    """``{"code", "summary", "retry"}`` for a read_page refusal of the page itself, else None."""
    if code not in PAGE_CODES:
        return None
    fr, en = PAGE_CODES[code]
    return {"code": code, "summary": (en if lang == "en" else fr) + ".", "retry": False}


def describe(tool: str, outcome: str, message: str, lang: str = "fr") -> dict | None:
    """``{"code", "summary", "model"}`` for a provider failure of a networked tool, else None."""
    if tool not in NETWORK_TOOLS:
        return None
    if tool == "look_at_site" and message in (SITE_NO_HTML, SITE_NO_STYLE):
        fr, en = (("Ce lien ne mène pas à une page web.", "This link does not lead to a web page.")
                  if message == SITE_NO_HTML else
                  ("Bird n'a pas pu lire le style de cette page.", "Bird could not read this page's style."))  # fmt: skip
        shown = en + " Try a different page." if lang == "en" else fr + " Essayez une autre page."
        rule = ("Invent no data about the site's design." if lang == "en"
                else "N'invente aucune donnée sur la présentation du site.")
        return {"code": "empty", "summary": shown, "model": f"{shown} {rule}", "retry": False}
    code = classify(outcome, message)
    if tool in RUNNER_TOOLS:
        # the runner did not run the code (unreachable, busy, 503 not isolated, session full): a calm sentence and
        # « Réessayer ». A program's own error or a job's refusal is not an outage: its words stay.
        if not str(message or "").startswith(RUNNER_SAID):
            return None
        code = code if code in ("unreachable", "timeout", "busy") else "down"
    if not code:
        return None
    if code in ("not_found", "refused") and tool not in ("read_page", "look_at_site"):
        code = "down"  # a data API answering 404 moved or broke its endpoint: for the person, an outage
    lg = "en" if lang == "en" else "fr"
    return {"code": code, "summary": summary(tool, code, lg), "model": model_text(tool, code, lg),
            "retry": code in RETRYABLE}  # fmt: skip


def not_an_address(lang: str) -> str:
    """read_page given words that are no web address (no scheme): nothing was read, and nothing was refused — the
    model must not tell the person that a security policy blocked anything."""
    if lang == "en":
        return ("Error: this is not a web address, so nothing was read. Do not mention security or a block; do what "
                "the person asked without this page.")
    return ("Erreur : ce n'est pas une adresse web, rien n'a été lu. Ne parle ni de sécurité ni de blocage ; fais ce "
            "que la personne a demandé sans cette page.")
