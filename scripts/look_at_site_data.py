"""Training examples and router cases of the catalogue module « look_at_site » (birds/harness/tools/site.py,
docs/LOOK_AT_SITE.md): « inspire-toi de ce site ».

``records`` builds, for scripts/build_tools_mix.py:
- task « router »: the decision with the catalogue of the model that codes freely (default modules + look_at_site):
  the site's address copied from the words, and ``what`` when the person names what to take (colours, header…);
  and the opposite decision (no look) when a site is named for its CONTENT (« résume stripe.com », « quel est le prix
  de Notion »), when no site is named (« fais un site pour ma boulangerie »), or for a how-to;
- task « tool_call_extra »: the main model's own call in the code canvas, ``look_at_site`` with the address.
Every label is checked by the harness before it is taught: catalog.check_args and the router's grounding (the site
must be in the person's words). The model decides; no rule routes these words. The templates are worded apart from
the evaluation cases (``router_items``), whose phrases never reach train; held-out templates go to eval.

``router_items`` are the router's evaluation cases (scripts/router_eval.py --look-at-site)."""

from __future__ import annotations

import hashlib
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import catalog  # noqa: E402
from birds.harness import router as R  # noqa: E402

SITES = ["stripe.com", "linear.app", "notion.so", "vercel.com", "apple.com/fr", "airbnb.fr", "figma.com",
         "www.blablacar.fr", "doctolib.fr", "qonto.com", "alan.com", "back market.com", "malt.fr", "spendesk.com",
         "https://www.lemonde.fr", "https://ledger.com", "https://www.decathlon.fr", "mistral.ai", "swile.co",
         "https://www.welcometothejungle.com/fr", "payfit.com", "https://www.sncf-connect.com"]  # fmt: skip
SITES = [s for s in SITES if " " not in s]  # an address as people type it, never with a space
WHAT = {"fr": ["les couleurs", "la typographie", "l'en-tête", "la mise en page", "les boutons", "le pied de page"],
        "en": ["the colours", "the typography", "the header", "the layout", "the buttons", "the footer"]}
THING = {"fr": ["une page d'accueil", "une landing page", "mon portfolio", "un site vitrine", "une page de tarifs",
                "la page de mon association"],
         "en": ["a landing page", "my portfolio", "a homepage", "a pricing page", "my café's website"]}  # fmt: skip

# (template id, lang, words with {site} {thing} {what}, with « what » in the label)
YES = [
    ("ls_inspi", "fr", "fais-moi {thing} inspirée de {site}", False),
    ("ls_inspi2", "fr", "crée {thing} en t'inspirant de {site}", False),
    ("ls_style", "fr", "je veux {thing} dans le style de {site}", False),
    ("ls_look", "fr", "regarde {site} et fais {thing} du même genre", False),
    ("ls_what", "fr", "reprends {what} de {site} pour {thing}", True),
    ("ls_what2", "fr", "inspire-toi de {what} de {site}", True),
    ("ls_vibe", "fr", "j'aime bien le design de {site}, fais {thing} dans cet esprit", False),
    ("ls_compare", "fr", "compare le design de ma page avec {site}", False),
    ("ls_like", "fr", "{thing} qui ressemble à {site}, mais pour mon projet", False),
    ("ls_vous", "fr", "pourriez-vous concevoir {thing} inspirée du site {site} ?", False),
    ("ls_en", "en", "build {thing} inspired by {site}", False),
    ("ls_en2", "en", "make {thing} in the style of {site}", False),
    ("ls_en_what", "en", "take {what} from {site} for {thing}", True),
    ("ls_en_look", "en", "look at {site} and design {thing} with the same feel", False),
    ("ls_en_cmp", "en", "compare my page's design with {site}", False),
]
_TAIL = {"fr": ["", "", " stp", ", merci", " s'il te plaît"], "en": ["", "", " please", ", thanks"]}

# a site is named for what it SAYS or does, or no site is named: no look (the router answers no module here; the main
# model reads a page with read_page, or simply writes)
NO = [
    ("lsno_sum", "fr", "résume-moi la page d'accueil de {site}"),
    ("lsno_price", "fr", "combien coûte l'abonnement sur {site} ?"),
    ("lsno_what", "fr", "c'est quoi {site} ?"),
    ("lsno_news", "fr", "quelles sont les dernières annonces de {site} ?"),
    ("lsno_none", "fr", "fais {thing} pour ma boulangerie"),
    ("lsno_none2", "fr", "crée {thing} moderne et sobre"),
    ("lsno_howto", "fr", "comment choisir une palette de couleurs pour un site ?"),
    ("lsno_code", "fr", "explique-moi comment centrer une div en CSS"),
    ("lsno_sum_en", "en", "summarise the homepage of {site}"),
    ("lsno_what_en", "en", "what does {site} do?"),
    ("lsno_none_en", "en", "build {thing} for my bakery"),
    ("lsno_howto_en", "en", "how do I pick fonts for a website?"),
    ("lsno_jobs", "fr", "est-ce que {site} recrute en ce moment ?"),
    ("lsno_status", "fr", "{site} est en panne ou c'est moi ?"),
    ("lsno_contact", "fr", "comment contacter le service client de {site} ?"),
    ("lsno_none3", "fr", "ajoute un bouton de contact à {thing}"),
    ("lsno_price_en", "en", "how much is a subscription on {site}?"),
    ("lsno_news_en", "en", "what's new on {site} this month?"),
    ("lsno_none2_en", "en", "make {thing} clean and minimal"),
]


def names() -> set[str]:
    """The catalogue of the model that codes freely (router.available_names with look_at_site)."""
    return {m.name for m in catalog.MODULES if m.available} | {"look_at_site"}


def _fill(tpl: str, lang: str, rng) -> tuple[str, dict]:
    slots = {"site": rng.choice(SITES), "thing": rng.choice(THING[lang]), "what": rng.choice(WHAT[lang])}
    return tpl.format(**slots), slots


def _router(text, lang, modules, mod, rid) -> dict:
    msgs = R.messages(text, hints=None, lang=lang, names=names())
    msgs.append({"role": "assistant", "content": mod.decision_json({"modules": modules, "agent": "off",
                                                                     "needs_web": False})})  # fmt: skip
    return {"id": rid, "source": mod.SOURCE, "license": mod.LICENSE, "lang": lang, "task": "router",
            "thinking": False, "messages": msgs}  # fmt: skip


def _native(text, lang, args, mod, rid) -> dict:
    from birds.site_schemas import SITE_SCHEMAS

    tools = mod.BIRD_TOOLS + [t for t in mod.EXTRA_TOOLS if t["function"]["name"] in mod.NATIVE] + list(SITE_SCHEMAS)
    msgs = [{"role": "system", "content": mod.DEFAULT_SYSTEM[lang]}, {"role": "user", "content": text},
            {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
                "name": "look_at_site", "arguments": args}}]}]  # fmt: skip
    return {"id": rid, "source": mod.SOURCE, "license": mod.LICENSE, "lang": lang, "task": "tool_call_extra",
            "thinking": False, "tools": tools, "messages": msgs}  # fmt: skip


def label(text: str, lang: str, slots: dict, with_what: bool) -> dict | None:
    """The module call taught for these words, or None when the harness would refuse it (never taught)."""
    args = {"url": slots["site"], **({"what": slots["what"]} if with_what else {})}  # copied from the words
    clean, _why = catalog.check_args("look_at_site", args)
    if clean is None or R.ground(R.Call("look_at_site", clean), text, "", lang):
        return None
    return clean


def records(mod, seed: int = 0, per_template: int = 6, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}; ``mod`` is scripts/build_tools_mix (its constants)."""
    rng = random.Random(f"{seed}-look-at-site")
    ids = [t[0] for t in YES + NO]
    held = {t for t in ids if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000 < heldout_share * 1000 * 2}
    bench = {R.fold(it["text"]) for it in router_items()}
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    for tid, lang, tpl, with_what in YES:
        split = "eval" if tid in held else "train"
        for _ in range(per_template):
            text, slots = _fill(tpl, lang, rng)
            text = text.rstrip(" ?") + rng.choice(_TAIL[lang])
            key = R.fold(text)
            if key in seen or key in bench:
                continue
            args = label(text, lang, slots, with_what)
            if args is None:
                continue
            seen.add(key)
            n = len(out[split])
            out[split].append({**_router(text, lang, [{"tool": "look_at_site", "args": args}], mod,
                                         f"{mod.SOURCE}-{split}-ls{n:06d}"), "template": tid})  # fmt: skip
            out[split].append({**_native(text, lang, {"url": args["url"]}, mod, f"{mod.SOURCE}-{split}-lsn{n:06d}"),
                               "template": tid})  # fmt: skip
    for tid, lang, tpl in NO:
        split = "eval" if tid in held else "train"
        for _ in range(per_template * 2):  # the look-alikes outnumber the asks, as in the rest of the mix
            text, _slots = _fill(tpl, lang, rng)
            key = R.fold(text)
            if key in seen or key in bench:
                continue
            seen.add(key)
            n = len(out[split])
            out[split].append({**_router(text, lang, [], mod, f"{mod.SOURCE}-{split}-lsno{n:06d}"), "template": tid})
    return out


# the router's evaluation cases: phrases never used to build train (worded apart from the templates above)
EVAL_YES = [
    ("Je refais le site de mon cabinet : inspire-toi de doctolib.fr pour l'ambiance", "doctolib.fr"),
    ("fais une page produit avec le même esprit visuel que https://www.apple.com/fr/iphone/", "https://www.apple.com/fr/iphone/"),
    ("j'adore la sobriété de linear.app, une landing dans ce goût-là pour mon appli", "linear.app"),
    ("prends exemple sur le site de qonto.com pour les couleurs de ma page", "qonto.com"),
    ("design my startup's homepage after stripe.com", "stripe.com"),
    ("could you borrow the look of vercel.com for my portfolio?", "vercel.com"),
]  # fmt: skip
EVAL_NO = [
    "lis-moi la page https://www.service-public.fr/particuliers/vosdroits/F1342",
    "que propose alan.com comme mutuelle ?",
    "fais un site web pour mon club de foot",
    "mets ton code dans un fichier index.html",
    "what are stripe.com's fees in Europe?",
    "make me a simple landing page for a yoga studio",
]


def router_items() -> list[dict]:
    """The router's cases (scripts/router_eval.py --look-at-site): look_at_site offered (the 35B's catalogue)."""
    item = lambda q, label, expect=None: {  # noqa: E731
        "family": "look_at_site", "text": q, "history": None, "label": label, "expect": expect,
        "tools": ["look_at_site"], "agent": False, "files": []}  # fmt: skip
    out = [item(q, "yes", {"tool": "look_at_site", "args": {"url": url}}) for q, url in EVAL_YES]
    return out + [item(q, "no") for q in EVAL_NO]
