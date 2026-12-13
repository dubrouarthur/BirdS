"""Hints for connect_mcp (birds/harness/tools/connectors.py): the person asks to add, remove or list one of THEIR MCP
connectors (« ajoute le connecteur Notion », « connecte-moi à Linear », « ajoute ce serveur MCP : https://… »,
« retire Notion », « mes connecteurs »). The model decides (catalogue entry ``connect_mcp``); this parser only
prefills the clear asks, and names the known look-alikes: a question about MCP or a how-to, code that builds a
server, grammar's « connecteurs logiques », a cable or a network to plug, an edit of a document that mentions a
product. Pure, no I/O."""

from __future__ import annotations

import re
import unicodedata

from birds.harness.intents import Intent

# services people connect by name (the checked catalogue and well-known MCP publishers): a name alone is not enough,
# a connecting verb must go with it (« Linear vs Jira » is a comparison, « régression linéaire » is maths)
KNOWN = (
    "jira et confluence", "monday.com", "data.gouv.fr", "cloudflare docs", "documentation openai",
    "langchain docs", "firecrawl docs", "perplexity docs", "notion docs", "zapier docs", "mintlify docs",
    "wikimedia enterprise docs", "artbook society", "most recommended books",
    "notion", "linear", "sentry", "github", "gitlab", "stripe", "slack", "jira", "confluence", "atlassian", "asana",
    "hubspot", "figma", "canva", "context7", "hugging face", "huggingface", "cloudflare", "deepwiki", "airtable",
    "monday", "todoist", "intercom", "paypal", "square", "dropbox", "box", "zapier", "google drive", "gmail",
    "google agenda", "google calendar", "outlook", "supabase", "vercel", "netlify", "neon", "shopify", "webflow",
    "clickup", "trello", "miro", "zendesk", "salesforce", "pipedrive", "attio", "plaid", "data.gouv", "microsoft learn", "exa",
    "openai docs", "langchain", "firecrawl", "perplexity", "postman", "railway", "amplitude", "posthog",
    "mermaid chart", "tavily", "granola", "typeform", "gamma", "wix", "wixel", "make", "openalex", "resend",
    "ahrefs", "fireflies.ai", "fireflies", "cloudinary", "beehiiv", "jotform", "padlet", "productboard", "pandadoc",
    "typefully", "fathom", "calendly", "cal.com", "calcom", "aws knowledge", "wolfram",
    "basecamp", "lucid", "mural", "buffer", "framer", "lottiefiles", "sanity", "contentful", "prisma",
    "planetscale insights", "planetscale", "nuxt ui", "svelte", "documentation astro", "astro docs",
)  # fmt: skip
_KNOWN = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in KNOWN) + r")\b", re.I)
# Keep a request for a public guide distinct from a request to connect a private account.
_DOC_BRAND = r"Notion|Zapier|Mintlify|Wikimedia Enterprise"
_PUBLIC_DOCS = re.compile(
    rf"\b(?:({_DOC_BRAND})(?:'s)?[ -](?:public )?(?:API )?(?:docs|documentation)|"
    rf"(?:API )?(?:docs|documentation) (?:publique )?(?:(?:de|for) )?(?:l'API )?({_DOC_BRAND}))\b", re.I,
)
CUE = re.compile(r"\b(?:connecteurs?|connectors?|serveurs?\s+mcp|mcp\s+servers?|mcp)\b", re.I)
_URL = re.compile(r"\bhttps?://\S{3,}", re.I)
_ADD = re.compile(
    r"\b(?:ajoute[rz]?|rajoute[rz]?|connecte[rz]?(?:-moi|-nous|-toi)?|reconnecte[rz]?|branche[rz]?|relie[rz]?|"
    r"installe[rz]?|active[rz]?|int[èée]gre[rz]?|lie[rz]?|associe[rz]?|configure[rz]?|"
    r"add|connect|reconnect|hook\s+up|link|install|enable|integrate|set\s+up|plug\s+in)\b",
    re.I,
)
_REMOVE = re.compile(
    r"\b(?:retire[rz]?|supprime[rz]?|enl[èe]ve[rz]?|d[ée]connecte[rz]?|d[ée]branche[rz]?|d[ée]sactive[rz]?|"
    r"oublie[rz]?|remove|disconnect|delete|unlink|uninstall|disable|drop)\b",
    re.I,
)
# In "add a task in Todoist" the object is the task. Avoid intercepting normal
# work, particularly for ambiguous product names like Make, Resend or Granola.
_EDIT = re.compile(r"\b(?:r?ajoute[rz]?|retire[rz]?|supprime[rz]?|enl[èe]ve[rz]?|add|remove|delete|drop)\s+", re.I)
_SERVICE_PREFIX = re.compile(r"(?:(?:le|la|l'|mon|ma|notre|un|une|the|my|our|a|an)\s*)?"
                             r"(?:(?:compte|int[ée]gration|service|application|plugin|account|integration)\s+)?", re.I)
_LIST = re.compile(
    r"\b(?:mes\s+connecteurs|nos\s+connecteurs|connecteurs\s+(?:connect[ée]s|actifs|install[ée]s|branch[ée]s)|"
    r"(?:quels?|liste[rz]?|montre[rz]?(?:-moi)?|affiche[rz]?)\s+(?:sont\s+)?(?:les\s+|mes\s+)?connecteurs|"
    r"my\s+connectors|(?:which|what|list|show(?:\s+me)?)\s+(?:my\s+|the\s+)?connectors|connected\s+connectors)\b",
    re.I,
)
_HOWTO = re.compile(
    r"^\s*(?:comment\s+(?:cr[ée]er|[ée]crire|coder|d[ée]velopper|fabriquer|construire|faire\s+un|marche|fonctionne)|"
    r"c['’]est\s+quoi|qu['’]est-ce\s+qu|explique|pourquoi|what\s+is|what\s+are|how\s+(?:do|does|to)\s+"
    r"(?:i\s+)?(?:build|write|make|create|code|develop|work)|how\s+(?:does|do)\s+[\w.\- ]{1,40}?\s+work\b|why\b)|\b(?:protocole|protocol)\s+mcp\b.*\?|"
    r"\b(?:diff[ée]rence|difference|vs\.?|versus|compar\w+|mieux\s+que|better\s+than)\b",
    re.I,
)
_CODE = re.compile(r"\b(?:python|typescript|javascript|node|sdk|fastmcp|code|script|[ée]cris|[ée]crire|write\s+an?|"
                   r"impl[ée]mente[rz]?|implement|stdio|docker|npm|npx|pip|uvx)\b", re.I)  # fmt: skip
_GRAMMAR = re.compile(r"\b(?:connecteurs?\s+(?:logiques?|de\s+(?:coh[ée]rence|liaison|temps|cause|but|"
                      r"cons[ée]quence|transition|opposition|concession|addition))|mots?\s+de\s+liaison|"
                      r"connectives?|linking\s+words|conjonctions?|transition\s+words)\b", re.I)  # fmt: skip
_HARDWARE = re.compile(r"\b(?:usb|usb-c|hdmi|jack|rj45|c[âa]ble|prise|fiche|broche|pin|batterie|voiture|moteur|"
                       r"imprimante|printer|wi-?fi|vpn|bluetooth|ethernet|internet|r[ée]seau|network|t[ée]l[ée]|tv|"
                       r"casque|enceinte|[ée]lectrique|electrical|cable|plug|socket|charger|chargeur)\b",
                       re.I)  # fmt: skip
_DOC_EDIT = re.compile(r"\b(?:dans|du|de\s+la|de\s+ma|au|[àa]\s+la|[àa]\s+ma)\s+(?:le\s+|la\s+|ma\s+|mon\s+)?"
                       r"(?:document|doc|pr[ée]sentation|diapo\w*|slides?|tableau|liste|paragraphe|section|texte|mail|"
                       r"courriel|graphique|sch[ée]ma|site|page|fichier|code|bibliographie)\b|\b(?:in|from|to)\s+(?:the|my)\s+"
                       r"(?:document|doc|deck|slides?|table|list|paragraph|section|text|email|chart|page|file|bibliography|reading list)\b",
                       re.I)  # fmt: skip
# a part of a deliverable as the object (« supprime le paragraphe sur Slack »): an edit, never a connector
_DOC_PART = re.compile(r"\b(?:paragraphes?|sections?|diapos?|diapositives?|slides?|lignes?|colonnes?|phrases?|chapitres?|"
                       r"titres?|puces?|paragraphs?|rows?|columns?|sentences?|chapters?|bullets?|headings?)\b",
                       re.I)  # fmt: skip
_MATHS = re.compile(r"\b(?:r[ée]gression|regression|alg[èe]bre|algebra|lin[ée]aire\b|equation|[ée]quation|notion\s+de|"
                    r"notions?\s+(?:d['’]|de\s+base|en)|(?:a|the)\s+notion(?!\s+docs\b))\b", re.I)  # fmt: skip


def _clean(text: str) -> str:
    t = " ".join(str(text or "").replace("’", "'").split())
    if _URL.search(t):
        return t
    return _PUBLIC_DOCS.sub(lambda m: (m[1] or m[2]) + " Docs", t)


def public_docs_name(text: str) -> str:
    """Keep the exact public service when the person named only its documentation."""
    t = _clean(text)
    m = _PUBLIC_DOCS.search(t)
    if not m or _URL.search(t) or _KNOWN.search(_PUBLIC_DOCS.sub(" ", t)):
        return ""
    return m[0]


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def action_of(text: str) -> str:
    """add | remove | list | '' from the person's words."""
    t = _clean(text)
    if _LIST.search(t) and not _REMOVE.search(t) and not (_ADD.search(t) and (_URL.search(t) or _KNOWN.search(t))):
        return "list"
    if _REMOVE.search(t):
        return "remove"
    if _ADD.search(t):
        return "add"
    return ""


def name_of(text: str) -> str:
    """The connector the person names: a web address, a known service, else the words after « connecteur »."""
    t = _clean(text)
    m = _URL.search(t)
    if m:
        return m.group(0).rstrip(".,;:!?)»]")[:300]
    m = _KNOWN.search(t)
    if m:
        return m.group(0)[:40]
    m = re.search(r"\b(?:connecteurs?|connectors?|serveurs?\s+mcp|mcp\s+servers?)\s+(?:de\s+|d['’]|pour\s+|for\s+|"
                  r"called\s+|nomm[ée]\s+)?([A-Z0-9][\w.\-]{1,30}(?:\s+[A-Z0-9][\w.\-]{1,30})?)", t)
    if m and m.group(1).lower() not in ("mcp", "un", "une", "le", "la", "a", "the"):
        return m.group(1)[:40]
    m = re.search(r"\b(?:the\s+)?([A-Z][\w.\-]{1,30})\s+(?:connector|mcp\s+server)\b", t)
    if m and m.group(1).lower() not in ("mcp", "the", "a", "an", "my", "this"):
        return m.group(1)[:40]
    # « retire Carnet de mes connecteurs », « disconnect Acme from my connectors »: the words between the verb and
    # the connectors named after it
    m = re.search(r"\b(?:retire[rz]?|supprime[rz]?|enl[èe]ve[rz]?|d[ée]connecte[rz]?|d[ée]branche[rz]?|remove|"
                  r"disconnect|delete|unlink)\s+(?:le\s+|la\s+|l['’]|the\s+|my\s+|mon\s+)?([\w.\-]{2,30}(?:\s+[\w.\-]{2,30})?)"
                  r"\s+(?:de|des|d['’]|from)\s+(?:mes|nos|my|our|the)?\s*(?:connecteurs?|connectors?)\b", t, re.I)
    if m and m.group(1).lower() not in ("connecteur", "connector", "mcp"):
        return m.group(1)[:40]
    return ""


def veto(text: str) -> str:
    """'' when the words may be about the person's connectors, else why they are not."""
    t = _clean(text)
    if not t:
        return "connectors: empty"
    named = bool(CUE.search(t) or _URL.search(t) and re.search(r"\bmcp\b", t, re.I))
    if _GRAMMAR.search(t):
        return "connectors false trigger (grammar: connecteurs logiques, linking words)"
    if _HOWTO.search(t) and not _LIST.search(t):
        return "connectors false trigger (a question or a how-to about MCP or a product)"
    # « comment ajouter une réunion à mon agenda Outlook ? »: a how-to about a product, unless a connector is named
    if re.match(r"\s*(?:comment|how\s+(?:do|can|could|should)\s+(?:i|we|you)|how\s+to)\b", t, re.I) and not CUE.search(t):
        return "connectors false trigger (a how-to about a product, no connector named)"
    if _CODE.search(t) and not _URL.search(t):
        return "connectors false trigger (code that builds a server or a client)"
    # « le connecteur USB-C de mon téléphone »: a cable's connector, unless MCP, an address or a service is named
    if _HARDWARE.search(t) and not (re.search(r"\bmcp\b", t, re.I) or _URL.search(t) or _KNOWN.search(t)):
        return "connectors false trigger (a cable, a device or a network to plug)"
    if _DOC_EDIT.search(t) and not named:
        return "connectors false trigger (an edit of a document, a table or a list)"
    if _DOC_PART.search(t) and not named:
        return "connectors false trigger (a part of a document or a deck to edit)"
    if not named and re.search(r"\b(?:add|remove|delete) the most recommended books\b", t, re.I):
        return "connectors false trigger (books to add to a list)"
    if _MATHS.search(t) and not named:
        return "connectors false trigger (maths or a figure of speech)"
    if not named and re.search(
        r"\b(?:install(?:e[rz]?)?|add|remove|delete|ajoute[rz]?|retire[rz]?|supprime[rz]?)\s+"
        r"(?:(?:un|une|le|a|the)\s+(?:buffer|mural)|(?:a\s+)?sanity\s+check|"
        r"(?:prisma|svelte|nuxt ui|framer)(?:\s+(?:motion|dans|in|to|on|sur)|$))\b", t, re.I,
    ):
        return "connectors false trigger (code dependency, buffer, check or wall painting)"
    if not named and (edit := _EDIT.search(t)):
        service = _KNOWN.search(t, edit.end())
        if not service or not _SERVICE_PREFIX.fullmatch(t[edit.end():service.start()]):
            return "connectors false trigger (adding or removing an item in a service)"
    if not named and not (_KNOWN.search(t) and (_ADD.search(t) or _REMOVE.search(t))):
        return "connectors: no connector, MCP server or service to connect named in the user's words"
    return ""


def connectors(text: str, lang: str = "fr") -> Intent | None:
    """connect_mcp for these words when they clearly ask to add, remove or list a connector."""
    t = _clean(text)
    if not t or len(t) > 600 or veto(t):
        return None
    action = action_of(t)
    if not action:
        return None
    name = name_of(t)
    if action == "remove" and not name:
        return None
    if action == "add" and not name and not CUE.search(t):
        return None
    args = {"action": action, **({"name": name} if name else {})}
    return Intent("connect_mcp", args, keep_web=False, mode="connector")


def ground(args: dict, text: str) -> str:
    """'' when the name the model wrote is in the person's words (an address exactly, a name by its words)."""
    name = str(args.get("name") or "").strip()
    if not name:
        return "" if args.get("action") in ("list", "add") else "remove needs the connector's name"
    t = _clean(text)
    if name.lower().startswith(("http://", "https://")):
        return "" if name.rstrip("/") in t or name in t else "address not in the user's words"
    if re.fullmatch(_DOC_BRAND, name, re.I):
        t = _PUBLIC_DOCS.sub(" ", t)  # A separate mention of the workspace still counts.
    words = [w for w in re.findall(r"[a-z0-9]+", _fold(name)) if len(w) >= 2]
    said = set(re.findall(r"[a-z0-9]+", _fold(t)))
    joined = _fold(t).replace(" ", "")
    if words and (all(w in said for w in words) or "".join(words) in joined):
        return ""
    return "connector name not in the user's words"
