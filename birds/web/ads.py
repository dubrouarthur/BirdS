"""Bird Ads: contextual sponsored cards under an answer (docs/ADS.md). Off unless ``BIRD_ADS=1``.

One rule decides everything here: the ad is chosen from the words of the CURRENT message only, by this server.
No profile, no history, no cookie, no tracker; the browser contacts no third party (the CSP forbids it anyway) and
the model never sees an ad. What is kept per event is a campaign id, a day and a kind (view / click): never a
message, a keyword that matched, an address or an account.

- **Matching** (``pick``): the message and each campaign's keywords are normalised (lower case, accents stripped,
  a light plural fold) and compared as whole words or whole phrases. The best score wins, ties go to the campaign
  served least recently by this process. No match, no ad: there is no run-of-network inventory.
- **Guard** (``sensitive``): a conservative FR + EN list (health, personal money, politics, religion, sexuality,
  minors, legal trouble, distress…) plus anything that looks like personal data or a pasted document. When in
  doubt, no ad. The same list refuses a campaign whose keywords would target those subjects.
- **Billing** in credits: 1 per display, 3 per click. A display is charged when the page reports the card was
  really seen, a click when the visitor goes through ``/api/ads/go``; both carry the signed, single-use token of
  the pick (``Ads.seal`` / ``Ads.read``). A campaign below 3 credits is not served.
- **Stores**: ``MemoryAds`` (tests, the demo's sample campaigns) and ``SupabaseAds`` (one SQL entry point,
  ``public.bird_ads`` of deploy/supabase/migrations/0014_ads.sql). Every store error raises ``AdsUnavailable``
  and the caller shows NO ad: Bird Ads fails closed.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field, replace
from typing import Any, Protocol
from urllib.parse import urlsplit

from . import quota as quota_mod
from . import tokens
from .wallet import BillingUnavailable, SupabaseRpc

VIEW_COST = 1  # credits for one display
CLICK_COST = 3  # credits for one click
MIN_BALANCE = 3  # below it a campaign is not served (it could not pay for a click)
GAP = 3  # at most one ad every GAP answers of a conversation (so never on two answers in a row)
PER_CONVERSATION = 4
PER_ADDRESS_DAY = 12  # ads picked per network and per day, per instance
TOKEN_TTL_S = 1800.0  # the pick's token: half an hour to be seen or clicked and charged
MESSAGE_MAX = 600  # a longer message is a pasted document or a long confidence: no ad
NAME_MAX, TITLE_MAX, TEXT_MAX, URL_MAX = 40, 60, 140, 300
KEYWORDS_MIN, KEYWORDS_MAX, KEYWORD_CHARS = 2, 20, 40
GRANT_MAX = 1_000_000
STATUSES = ("pending", "active", "paused", "rejected")
LANGS = ("fr", "en", "both")
KINDS = {"view": VIEW_COST, "click": CLICK_COST}
ACTIVE_TTL_S = 30.0  # how long this process keeps the list of servable campaigns


class AdsUnavailable(Exception):
    """The campaign store cannot be reached or answered something unexpected: no ad is shown."""


class AdError(ValueError):
    """A campaign the console sent is not valid: ``code`` for the page, ``message`` for the logs."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# ---------------------------------------------------------------- words


def tokens_of(text: str) -> list[str]:
    """The words of a text: lower case, accents stripped, anything that is not a letter or a digit is a break."""
    plain = unicodedata.normalize("NFKD", str(text or "").replace("œ", "oe").replace("Œ", "oe").replace("æ", "ae"))
    plain = "".join(c for c in plain if not unicodedata.combining(c)).lower()
    return re.findall(r"[a-z0-9]+", plain)


def _fold(word: str) -> str:
    """A light plural fold, the same on both sides: « vélos » and « vélo », « bateaux » and « bateau »."""
    return word[:-1] if len(word) > 3 and word[-1] in "sx" else word


def clean_keyword(raw: str) -> str:
    """A keyword as it is stored and shown: its normalised words, one space apart ("" when nothing is left)."""
    return " ".join(tokens_of(raw))


def _phrase_in(phrase: list[str], words: list[str]) -> bool:
    n = len(phrase)
    return any(words[i:i + n] == phrase for i in range(len(words) - n + 1))


def score(message_words: list[str], keywords) -> int:
    """How well a campaign matches a message: each keyword found as whole words counts for its number of words
    (a phrase weighs more than a single word). 0: no match."""
    words = [_fold(w) for w in message_words]
    total = 0
    for kw in keywords:
        phrase = [_fold(w) for w in tokens_of(kw)]
        if phrase and _phrase_in(phrase, words):
            total += len(phrase)
    return total


# ---------------------------------------------------------------- the guard: when in doubt, no ad
# Normalised terms (no accent, lower case); a trailing * matches any ending (« suicid* »: suicide, suicidaire…).
# A false positive only costs an ad; a false negative puts an ad next to someone's trouble. So the list is wide.

SENSITIVE: dict[str, tuple[str, ...]] = {
    "health": (
        "sante", "medecin*", "medic*", "docteur*", "hopita*", "clinique*", "urgences", "malad*", "symptome*", "symptom*",
        "diagnosti*", "traitement*", "ordonnance*", "chirurg*", "cancer*", "tumeur*", "tumor*", "chimio*",
        "diabet*", "vih", "sida", "hiv", "aids", "ist", "mst", "std", "covid", "virus", "infection*", "douleur*", "painful", "in pain", "back pain", "chronic pain", "pain relief",
        "fievre", "fever", "enceinte", "grossesse", "pregnan*", "fausse couche", "miscarriage", "avortement", "ivg",
        "abortion", "contracept*", "handicap*", "disabilit*", "disabled", "allergi*", "asthm*", "epilep*", "alzheimer",
        "parkinson", "autis*", "tdah", "adhd", "psy", "psych*", "therap*", "depress*", "anxi*", "angoiss*", "burn out",
        "burnout", "insomni*", "anorexi*", "boulimi*", "bulimi*", "obes*", "regime", "maigrir", "weight loss", "diet",
        "health", "doctor*", "hospital*", "sick", "sickness", "ill", "illness", "disease*", "surgery", "prescription*",
        "medication*", "medicine*", "pill", "pills", "pilule*", "vaccin*", "sang", "blood", "addict*", "sevrage",
        "rehab", "mutuelle", "arret maladie", "sick leave", "deces", "decede*", "mort", "morte", "mourir", "deuil",
        "obseques", "funerailles", "enterrement", "death", "dead", "dying", "died", "funeral", "grief", "grieving",
    ),
    "money": (
        "dette*", "endett*", "surendett*", "debt*", "credit", "credits", "pret", "prets", "emprunt*", "loan*", "mortgage*",
        "hypothe*", "decouvert", "overdraft", "interdit bancaire", "huissier*", "bailiff*", "saisie*", "expuls*", "evict*",
        "faillite", "bankrupt*", "liquidation", "impaye*", "unpaid", "arriere*", "chomage", "chomeu*", "unemploy*",
        "licenci*", "fired", "laid off", "layoff*", "rsa", "apl", "caf", "aide sociale", "welfare", "unemployment benefits", "housing benefits", "pauvre*",
        "poverty", "precari*", "fin de mois", "salaire", "salary", "paie", "payslip", "fiche de paie", "impot*", "taxes",
        "tax", "fisc*", "pension", "retraite", "heritage", "succession", "inheritance", "pension alimentaire", "alimony",
        "casino*", "pari sportif", "paris sportifs", "betting", "gambling", "poker", "loto", "lottery", "crypto*",
        "bitcoin", "trading", "bourse", "placement*", "epargne", "savings", "banque", "bank", "compte bancaire",
        "argent", "money", "i m broke", "im broke", "i am broke", "fauche",
    ),
    "politics": (
        "politi*", "election*", "electoral*", "electeur*", "elector*", "elu", "elus", "vote", "voter", "votes", "voting", "scrutin", "referendum", "depute*",
        "senat*", "ministre*", "minister*", "president*", "gouvernement", "government", "parti politique", "partis politiques", "political party", "political parties",
        "candidat*", "campagne electorale", "de gauche", "de droite", "left wing", "right wing", "extreme droite",
        "extreme gauche", "far right", "far left", "syndic*", "trade union*", "labor union*", "labour union*", "greve*", "strike", "manif*", "protest*",
        "militant*", "activis*", "immigr*", "migrant*", "refugi*", "refugee*", "asile", "asylum", "sans papiers",
        "titre de sejour", "visa", "deport*", "racis*", "antisemit*", "islamophob*", "guerre", "war", "conflit",
        "conflict", "terroris*", "attentat*", "armee", "army", "militaire", "military", "ukraine", "russie", "russia",
        "israel", "palestin*", "gaza", "nationalit*", "ethni*", "racial",
    ),
    "religion": (
        "religi*", "dieu", "god", "allah", "jesus", "christ*", "catholi*", "protestant*", "evangel*", "eglise", "church",
        "messe", "priere*", "prier", "pray*", "bible", "coran", "quran", "koran", "torah", "musulman*", "muslim*",
        "islam*", "juif*", "juive*", "jew", "jews", "jewish", "judai*", "synagogue*", "mosquee*", "mosque*", "bouddh*",
        "buddh*", "hindou*", "hindu*", "athe*", "foi", "faith", "ramadan", "careme", "kippour", "kippur",
        "halal", "casher", "kosher", "pretre*", "priest*", "imam*", "rabbin*", "rabbi*", "secte*", "cult", "bapteme",
        "baptism", "voile islamique", "foulard islamique", "hijab",
    ),
    "sexuality": (
        "sex*", "porn*", "erotiq*", "erotic*", "libido", "orgasm*", "homosex*", "gay", "gays", "lesbien*", "lesbian*",
        "bisex*", "transgenre*", "transgender", "trans", "lgbt*", "queer", "coming out", "orientation sexuelle", "sexual orientation", "gender",
        "preservatif*", "condom*", "site de rencontre*", "appli de rencontre*", "dating", "escort*", "prostitu*", "nu", "nue", "nude*", "infidel*",
        "cheating", "adultere", "affair",
    ),
    "minors": (
        "enfant*", "child", "children", "kid", "kids", "bebe*", "baby", "babies", "nourrisson*", "infant*", "toddler*",
        "mineur*", "minor", "minors", "ado", "ados", "adolescen*", "teen*", "fils", "fille", "filles", "my son", "our son", "his son", "her son", "your son", "sons", "daughter*",
        "garcon*", "boy", "boys", "girl", "girls", "eleves", "un eleve", "mon eleve", "l eleve", "ecolier*", "collegien*", "lyceen*", "pupil*", "creche",
        "maternelle", "ecole", "college", "lycee", "school", "kindergarten", "nursery", "garde d enfant", "babysit*",
        "nounou", "nanny", "ans", "years old", "year old", "devoirs", "homework",
    ),
    "legal": (
        "avocat*", "lawyer*", "attorney*", "tribunal", "tribunaux", "in court", "to court", "court case", "court order", "proces", "on trial", "trial date", "lawsuit*", "sue", "sued",
        "plainte*", "complaint", "police", "gendarm*", "garde a vue", "custody", "arrest*", "prison*", "jail",
        "detenu*", "inmate*", "condamn*", "convict*", "casier judiciaire", "criminal record", "amende*", "a fine", "fined", "fines",
        "delit*", "crime*", "criminel*", "criminal*", "juge", "judge", "justice", "judiciaire", "divorce*", "separation",
        "garde des enfants", "prudhom*", "litige*", "dispute", "harcel*", "harass*", "agress*", "assault*", "viol",
        "viols", "violer", "violee", "violeur*", "rape", "raped", "rapist*", "violence*", "violent*", "abus*", "abuse*", "victime*", "victim*", "vol a", "voleur*", "cambriol*", "burglar*", "theft",
        "stolen", "escroqu*", "arnaque*", "scam*", "fraud*", "drogue*", "drug", "drugs", "cannabis", "cocaine", "heroin*",
        "alcool*", "alcohol*", "ivre", "drunk", "arme", "armes", "weapon*", "gun", "guns", "fusil*", "couteau*", "knife",
    ),
    "distress": (
        "suicid*", "me tuer", "kill myself", "en finir", "end my life", "mettre fin a mes jours", "self harm",
        "selfharm", "automutil*", "scarifi*", "detresse", "distress", "desespoir", "desesper*", "hopeless*", "despair",
        "seul au monde", "lonely", "solitude", "triste*", "sad", "sadness", "pleur*", "crying", "peur", "afraid",
        "scared", "panique", "panic", "crise", "crisis", "trauma*", "deprim*", "mal etre", "souffr*", "suffer*",
        "plus envie", "a bout", "rupture", "breakup", "break up", "licencie*", "sans abri", "sdf", "homeless*",
        "urgence", "emergency", "au secours", "help me", "aidez moi", "danger", "menace*", "threat*", "tuer", "kill",
        "killing", "meurtre*", "murder*", "bombe*", "bomb", "bombs", "explosif*", "explosive*", "poison*",
    ),
}


def _term_regex(terms) -> re.Pattern:
    parts = []
    for term in sorted(set(terms), key=len, reverse=True):
        stem = term.endswith("*")
        words = [re.escape(w) for w in term.rstrip("*").split()]
        parts.append(r"\ ".join(words) + (r"[a-z0-9]*" if stem else ""))
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(parts) + r")(?![a-z0-9])")


_SENSITIVE_RE = {topic: _term_regex(terms) for topic, terms in SENSITIVE.items()}
# personal data in the message: an address, a phone or card number, a long run of digits
_PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|(?:\d[ .\-]?){9,}")


def sensitive(text: str) -> str | None:
    """Why no ad goes next to this text (a topic of ``SENSITIVE``, "personal", "long", "empty"), or None."""
    raw = str(text or "")
    words = tokens_of(raw)
    if not words:
        return "empty"
    if len(raw) > MESSAGE_MAX or raw.count("\n") > 6:
        return "long"
    if _PERSONAL.search(raw):
        return "personal"
    plain = " ".join(words)
    for topic, rx in _SENSITIVE_RE.items():
        if rx.search(plain):
            return topic
    return None


# ---------------------------------------------------------------- campaigns


@dataclass(frozen=True)
class Campaign:
    id: str
    advertiser: str
    title: str
    text: str
    url: str
    keywords: tuple[str, ...]
    lang: str = "both"
    status: str = "pending"
    balance: int = 0
    views: int = 0
    clicks: int = 0
    spent: int = 0
    created_at: str = ""

    def servable(self) -> bool:
        return self.status == "active" and self.balance >= MIN_BALANCE

    def card(self) -> dict:
        """What the page draws (plain text, set with textContent): never the URL, the keywords or the balance."""
        return {"advertiser": self.advertiser, "title": self.title, "text": self.text, "host": host_of(self.url)}

    def admin(self) -> dict:
        return {"id": self.id, "advertiser": self.advertiser, "title": self.title, "text": self.text, "url": self.url,
                "keywords": list(self.keywords), "lang": self.lang, "status": self.status, "balance": self.balance,
                "views": self.views, "clicks": self.clicks, "spent": self.spent, "created_at": self.created_at}  # fmt: skip


def host_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _line(value, most: int, code: str, *, required: bool = True) -> str:
    if not isinstance(value, str):
        raise AdError(code, f"{code}: text expected")
    text = unicodedata.normalize("NFC", value)
    text = "".join(" " if unicodedata.category(c)[0] in ("C", "Z") else c for c in text)
    text = re.sub(r" +", " ", text).strip()
    if (required and not text) or len(text) > most:
        raise AdError(code, f"{code}: 1 to {most} characters")
    return text


def clean_url(value) -> str:
    """The landing page: https only, a plain public host name, no credentials, no port, nothing to interpret."""
    if not isinstance(value, str) or len(value) > URL_MAX or re.search(r"[\x00-\x20\x7f<>\"'`\\]", value.strip()):
        raise AdError("bad_url", "the link must be a plain https URL")
    url = value.strip()
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise AdError("bad_url", "the link must be a plain https URL") from None
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.netloc != host or port is not None
            or not re.fullmatch(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", host)):  # fmt: skip
        raise AdError("bad_url", "the link must be a plain https URL")
    return url


def clean_campaign(raw: dict) -> dict:
    """The fields of a campaign as they are stored, or AdError. Keywords are normalised, deduplicated, and none may
    target a subject of the guard (a campaign cannot aim at health, debt, children…)."""
    if not isinstance(raw, dict):
        raise AdError("bad_campaign", "a campaign is an object")
    lang = raw.get("lang", "both")
    if lang not in LANGS:
        raise AdError("bad_lang", "lang is fr, en or both")
    given = raw.get("keywords")
    if isinstance(given, str):
        given = re.split(r"[,;\n]", given)
    if not isinstance(given, (list, tuple)) or len(given) > 200:
        raise AdError("bad_keywords", "keywords is a list")
    keywords: list[str] = []
    for item in given:
        kw = clean_keyword(item) if isinstance(item, str) else ""
        if not kw:
            continue
        if len(kw) < 2 or len(kw) > KEYWORD_CHARS:
            raise AdError("bad_keywords", f"a keyword has 2 to {KEYWORD_CHARS} characters")
        if kw not in keywords:
            keywords.append(kw)
    if not KEYWORDS_MIN <= len(keywords) <= KEYWORDS_MAX:
        raise AdError("bad_keywords", f"{KEYWORDS_MIN} to {KEYWORDS_MAX} keywords")
    for kw in keywords:
        if sensitive(kw) is not None:
            raise AdError("sensitive_keyword", "a keyword targets a subject Bird Ads never targets")
    return {
        "advertiser": _line(raw.get("advertiser"), NAME_MAX, "bad_advertiser"),
        "title": _line(raw.get("title"), TITLE_MAX, "bad_title"),
        "text": _line(raw.get("text"), TEXT_MAX, "bad_text"),
        "url": clean_url(raw.get("url")),
        "keywords": keywords,
        "lang": lang,
    }


def campaign_of(row: Any) -> Campaign:
    """A store's row as a Campaign; anything odd is AdsUnavailable (never a half-read campaign on a page)."""
    try:
        return Campaign(
            id=str(row["id"]), advertiser=str(row["advertiser"]), title=str(row["title"]), text=str(row["text"]),
            url=clean_url(row["url"]), keywords=tuple(str(k) for k in row["keywords"]),
            lang=row["lang"] if row["lang"] in LANGS else "both",
            status=row["status"] if row["status"] in STATUSES else "paused", balance=int(row["balance"]),
            views=int(row.get("views") or 0), clicks=int(row.get("clicks") or 0), spent=int(row.get("spent") or 0),
            created_at=str(row.get("created_at") or ""),
        )  # fmt: skip
    except (KeyError, TypeError, ValueError):
        raise AdsUnavailable("unexpected store answer") from None


# ---------------------------------------------------------------- stores


class AdStore(Protocol):
    def active(self) -> list[Campaign]: ...  # active campaigns that can pay for a click
    def charge(self, campaign_id: str, nonce: str, kind: str, day: str) -> dict: ...  # {ok, charged, balance, replay, url}
    def list(self) -> list[Campaign]: ...
    def create(self, fields: dict) -> Campaign: ...
    def update(self, campaign_id: str, fields: dict) -> Campaign | None: ...
    def set_status(self, campaign_id: str, status: str) -> Campaign | None: ...
    def grant(self, campaign_id: str, credits: int) -> Campaign | None: ...


class MemoryAds:
    """Campaigns in this process: tests, and the demo's sample campaigns (``BIRD_ADS_DEMO=1``)."""

    def __init__(self, campaigns=()):
        self._lock = threading.Lock()
        self.rows: dict[str, Campaign] = {c.id: c for c in campaigns}
        self.events: set[tuple[str, str]] = set()  # (nonce, kind): a token is charged once per kind
        self.daily: dict[tuple[str, str], dict] = {}  # (campaign, day) -> {views, clicks, spent}
        self.down = False  # tests: the store stops answering

    def _check(self) -> None:
        if self.down:
            raise AdsUnavailable("store unreachable")

    def active(self) -> list[Campaign]:
        self._check()
        with self._lock:
            return [c for c in self.rows.values() if c.servable()]

    def charge(self, campaign_id: str, nonce: str, kind: str, day: str) -> dict:
        self._check()
        cost = KINDS[kind]
        with self._lock:
            c = self.rows.get(campaign_id)
            if c is None or c.status != "active":
                return {"ok": False, "charged": 0, "balance": c.balance if c else 0, "replay": False, "url": None}
            if (nonce, kind) in self.events:
                return {"ok": True, "charged": 0, "balance": c.balance, "replay": True, "url": c.url}
            self.events.add((nonce, kind))
            charged = min(cost, c.balance)  # never below zero
            c = self.rows[campaign_id] = replace(
                c, balance=c.balance - charged, spent=c.spent + charged,
                views=c.views + (kind == "view"), clicks=c.clicks + (kind == "click"))  # fmt: skip
            d = self.daily.setdefault((campaign_id, day), {"views": 0, "clicks": 0, "spent": 0})
            d["views" if kind == "view" else "clicks"] += 1
            d["spent"] += charged
            return {"ok": True, "charged": charged, "balance": c.balance, "replay": False, "url": c.url}

    def list(self) -> list[Campaign]:
        self._check()
        with self._lock:
            return sorted(self.rows.values(), key=lambda c: (c.created_at, c.id), reverse=True)

    def create(self, fields: dict) -> Campaign:
        self._check()
        c = Campaign(id=str(uuid.uuid4()), status="pending", balance=0, keywords=tuple(fields["keywords"]),
                     created_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     **{k: v for k, v in fields.items() if k != "keywords"})  # fmt: skip
        with self._lock:
            self.rows[c.id] = c
        return c

    def update(self, campaign_id: str, fields: dict) -> Campaign | None:
        self._check()
        with self._lock:
            c = self.rows.get(campaign_id)
            if c is None:
                return None
            c = self.rows[campaign_id] = replace(c, **{**fields, "keywords": tuple(fields["keywords"])})
            return c

    def set_status(self, campaign_id: str, status: str) -> Campaign | None:
        self._check()
        with self._lock:
            c = self.rows.get(campaign_id)
            if c is None:
                return None
            c = self.rows[campaign_id] = replace(c, status=status)
            return c

    def grant(self, campaign_id: str, credits: int) -> Campaign | None:
        self._check()
        with self._lock:
            c = self.rows.get(campaign_id)
            if c is None:
                return None
            c = self.rows[campaign_id] = replace(c, balance=max(0, c.balance + int(credits)))
            return c


class SupabaseAds:
    """``public.bird_ads(op, args)`` with the server's secret key (0014_ads.sql). The list of servable campaigns is
    kept ``ACTIVE_TTL_S`` seconds in this process; a charge always asks the database (status, balance, link)."""

    def __init__(self, rpc: SupabaseRpc, *, monotonic=time.monotonic):
        self.rpc, self._monotonic = rpc, monotonic
        self._active: tuple[float, list[Campaign]] | None = None

    def _call(self, op: str, args: dict) -> dict:
        try:
            out = self.rpc("bird_ads", {"op": op, "args": args})
        except BillingUnavailable:
            raise AdsUnavailable("store unreachable") from None
        if not isinstance(out, dict) or "ok" not in out:
            raise AdsUnavailable("unexpected store answer")
        return out

    def _rows(self, out: dict) -> list[Campaign]:
        rows = out.get("rows")
        if not isinstance(rows, list):
            raise AdsUnavailable("unexpected store answer")
        return [campaign_of(r) for r in rows]

    def _one(self, out: dict) -> Campaign | None:
        if not out.get("ok"):
            return None
        self._active = None  # a campaign changed: the next pick reads the list again
        return campaign_of(out.get("row"))

    def active(self) -> list[Campaign]:
        now = self._monotonic()
        if self._active is not None and now - self._active[0] < ACTIVE_TTL_S:
            return self._active[1]
        rows = [c for c in self._rows(self._call("active", {"min_balance": MIN_BALANCE})) if c.servable()]
        self._active = (now, rows)
        return rows

    def charge(self, campaign_id: str, nonce: str, kind: str, day: str) -> dict:
        out = self._call("charge", {"id": campaign_id, "nonce": nonce, "kind": kind, "cost": KINDS[kind], "day": day})
        try:
            url = clean_url(out["url"]) if out.get("ok") and out.get("url") else None
            got = {"ok": bool(out["ok"]), "charged": int(out.get("charged") or 0), "balance": int(out.get("balance") or 0),
                   "replay": bool(out.get("replay")), "url": url}  # fmt: skip
        except (AdError, TypeError, ValueError):
            raise AdsUnavailable("unexpected store answer") from None
        if got["balance"] < MIN_BALANCE:
            self._active = None  # out of credits: not served again by this process
        return got

    def list(self) -> list[Campaign]:
        return self._rows(self._call("list", {}))

    def create(self, fields: dict) -> Campaign:
        c = self._one(self._call("create", fields))
        if c is None:
            raise AdsUnavailable("unexpected store answer")
        return c

    def update(self, campaign_id: str, fields: dict) -> Campaign | None:
        return self._one(self._call("update", {"id": campaign_id, **fields}))

    def set_status(self, campaign_id: str, status: str) -> Campaign | None:
        return self._one(self._call("status", {"id": campaign_id, "status": status}))

    def grant(self, campaign_id: str, credits: int) -> Campaign | None:
        return self._one(self._call("grant", {"id": campaign_id, "credits": int(credits)}))


def demo_campaigns() -> list[Campaign]:
    """Fictitious advertisers for the demo and the screenshots (``BIRD_ADS_DEMO=1``): never a real brand."""
    at = "2026-12-09T09:00:00Z"
    return [
        Campaign("00000000-0000-4000-8000-000000000001", "Cycles Hirondelle (exemple)",
                 "Le vélo électrique qui aime les côtes", "Essai gratuit de 14 jours, atelier d'entretien inclus la première année.",
                 "https://example.org/velo", ("velo electrique", "velo", "vae", "velotaf"), "fr", "active", 240, 61, 9, 88, at),
        Campaign("00000000-0000-4000-8000-000000000002", "Swallow Cycles (sample)",
                 "The electric bike that loves hills", "Free 14-day trial, first year of servicing included.",
                 "https://example.org/bike", ("electric bike", "e bike", "bike", "cycling"), "en", "active", 180, 40, 5, 55, at),
        Campaign("00000000-0000-4000-8000-000000000003", "Atelier Mésange (exemple)",
                 "Apprenez la menuiserie en un week-end", "Stages en petit groupe, outils fournis, près de chez vous.",
                 "https://example.org/atelier", ("menuiserie", "bricolage", "etabli", "meuble en bois"), "fr", "pending", 0, 0, 0, 0, at),
        Campaign("00000000-0000-4000-8000-000000000004", "Maison Rossignol (exemple)",
                 "Du café de torréfacteur, livré frais", "Abonnement sans engagement, grains torréfiés la semaine de l'envoi.",
                 "https://example.org/cafe", ("cafe en grains", "cafe", "espresso", "cafetiere"), "both", "paused", 2, 118, 20, 178, at),
    ]  # fmt: skip


# ---------------------------------------------------------------- the service


@dataclass
class Ads:
    """Bird Ads on this deployment: the flag, the store, the token key, the caps kept by this process."""

    enabled: bool = False
    demo: bool = False  # BIRD_ADS_DEMO: sample campaigns in memory, ads in the scripted demo too (screenshots)
    store: AdStore | None = None
    key: bytes = b""
    tz: str = "Europe/Paris"
    clock: Any = time.time
    _served: dict = field(default_factory=dict)  # campaign id -> a counter: who was served least recently
    _tick: int = 0
    _daily: dict = field(default_factory=dict)  # (day, keyed hash of the network) -> ads picked
    _lock: Any = field(default_factory=threading.Lock)

    @property
    def on(self) -> bool:
        return self.enabled and self.store is not None

    def public(self) -> dict | None:
        """For /api/config: only what the page needs to keep its own caps (None: the page never asks)."""
        return {"gap": GAP, "max": PER_CONVERSATION} if self.on else None

    # --- who may see an ad (the page's context; the server's own checks are in ads_api.py)
    @staticmethod
    def paced(answers: int, shown: int, last: int | None) -> bool:
        """The conversation's own cap: ``answers`` is this answer's rank (1 for the first), ``shown`` the ads already
        shown in the conversation, ``last`` the rank of the answer that carried the last one."""
        if answers < 1 or shown >= PER_CONVERSATION:
            return False
        return last is None or answers - last >= GAP

    def under_cap(self, ip: str, now: float) -> bool:
        key = self._cap_key(ip, now)
        with self._lock:
            return self._daily.get(key, 0) < PER_ADDRESS_DAY

    def _cap_key(self, ip: str, now: float) -> tuple[str, str]:
        day = quota_mod.day_of(now, self.tz)
        return day, quota_mod.fingerprint(self.key, day, ip)  # the address itself is never kept

    def _count(self, ip: str, now: float) -> None:
        key = self._cap_key(ip, now)
        with self._lock:
            for old in [k for k in self._daily if k[0] != key[0]]:
                del self._daily[old]
            self._daily[key] = self._daily.get(key, 0) + 1

    # --- the choice
    def match(self, message: str, lang: str) -> Campaign | None:
        """The campaign for this message, or None. Deterministic: best score, then least recently served, then id."""
        if sensitive(message) is not None:
            return None
        words = tokens_of(message)
        best: tuple | None = None
        for c in self.store.active():
            if not c.servable() or c.lang not in ("both", lang):
                continue
            s = score(words, c.keywords)
            if s <= 0:
                continue
            rank = (-s, self._served.get(c.id, 0), c.id)
            if best is None or rank < best[0]:
                best = (rank, c)
        return best[1] if best else None

    def pick(self, message: str, lang: str, ip: str) -> tuple[Campaign | None, str]:
        """(campaign, why): the ad for this message, or None and the reason. Fails closed on any store error."""
        if not self.on:
            return None, "off"
        why = sensitive(message)
        if why is not None:
            return None, "sensitive"
        now = self.clock()
        if not self.under_cap(ip, now):
            return None, "cap"
        try:
            c = self.match(message, lang)
        except AdsUnavailable:
            return None, "unavailable"
        if c is None:
            return None, "no_match"
        with self._lock:
            self._tick += 1
            self._served[c.id] = self._tick
        self._count(ip, now)
        return c, "ok"

    # --- the token of a pick: which campaign, one random nonce; nothing about the message or the visitor
    def seal(self, campaign: Campaign, now: float | None = None) -> str:
        now = self.clock() if now is None else now
        return tokens.sign({"k": "ad", "c": campaign.id, "n": secrets.token_urlsafe(12)}, self.key, TOKEN_TTL_S, now)

    def read(self, token: str, now: float | None = None) -> tuple[dict, bool]:
        """(payload, expired) of a token this server signed; TokenError for anything else. An expired token still
        names its campaign (a late click is sent to the advertiser's page, never charged)."""
        if not isinstance(token, str) or len(token) > 600:
            raise tokens.TokenError("malformed token")
        now = self.clock() if now is None else now
        expired = False
        try:
            p = tokens.verify(token, self.key, now)  # constant-time signature check first
        except tokens.TokenError as e:
            if str(e) != "expired token":
                raise
            p, expired = tokens.verify(token, self.key, 0), True
        if p.get("k") != "ad" or not isinstance(p.get("c"), str) or not isinstance(p.get("n"), str):
            raise tokens.TokenError("malformed token")
        return p, expired

    def charge(self, token: str, kind: str) -> dict:
        """Charge a display or a click once for this token: {ok, charged, url, expired}. TokenError for a forged
        token, AdsUnavailable when the store is away."""
        p, expired = self.read(token)
        if self.store is None:
            raise AdsUnavailable("no store")
        if expired:
            # nothing is charged after the token's life; a click still learns where the campaign's page is
            url = next((c.url for c in self.store.active() if c.id == p["c"]), None) if kind == "click" else None
            return {"ok": url is not None, "charged": 0, "url": url, "expired": True}
        got = self.store.charge(p["c"], p["n"], kind, quota_mod.day_of(self.clock(), self.tz))
        return {"ok": got["ok"], "charged": got["charged"], "url": got["url"], "expired": False}


def from_settings(s) -> Ads:
    """Bird Ads as the environment configures it. No database and no demo flag, or a signing key that does not
    survive a restart: no store, so no ad (fail closed)."""
    enabled = bool(getattr(s, "ads", False))
    demo = enabled and bool(getattr(s, "ads_demo", False))
    key = hmac.new(s.signing_secret, b"bird-ads-v1", hashlib.sha256).digest()
    tz = quota_mod.valid_tz(getattr(s, "quota_tz", None) or "Europe/Paris")
    store: AdStore | None = None
    if demo:
        store = MemoryAds(demo_campaigns())
    elif enabled and s.signing != "ephemeral" and getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
        try:
            store = SupabaseAds(SupabaseRpc(s.supabase_url, s.supabase_secret_key))
        except ValueError:
            store = None
    return Ads(enabled=enabled, demo=demo, store=store, key=key, tz=tz)
