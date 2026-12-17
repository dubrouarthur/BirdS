"""FastAPI app for the Bird web chat: static frontend + a small stateless API (see docs/WEB.md).

Nothing is kept in memory between requests except a best-effort rate-limit window and the note queues of the Mode
Agent runs at work in this process (birds.harness.crew_plan.REGISTRY; a note that misses its run is carried by the
browser into the next slice): the app runs unchanged on a long-lived local server (scripts/serve.py) and on
serverless functions (app.py, Vercel).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import tempfile
import threading
import time
from collections import deque
from dataclasses import replace as _replace_dc
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from birds.canvas.tokens import Theme as CanvasTheme
from birds.harness import cachepolicy
from birds.harness.tools.scope import parse as scope_parse  # « + Outils » › Recherche

from . import accounts as accounts_mod
from . import assets, chat_upload, outbound_stats, search_stats, session_web, tokens
from . import contact as contact_mod
from . import endpoint as ep
from . import local_beta as local_beta_mod
from . import quota as quota_mod
from . import sso as sso_mod
from . import webinar as webinar_mod
from . import widgets as widgets_mod
from .backends import (
    IMG_MAX_BYTES,
    Backend,
    Cancelled,
    ChatRequest,
    DemoBackend,
    Event,
    HarnessBackend,
    RunContext,
    pin_lang,
    sanitize_filename,
    turn_lang,
)
from .backends import (
    conv_lang as backend_conv_lang,
)
from .notes_web import NotesIn
from .settings import ENERGY_SOURCES, Settings

STATIC_DIR = Path(__file__).parent / "static"
SITE_DIR = Path(__file__).resolve().parents[2] / "site"  # corporate site, served under /a-propos/
FILM_URL = "/films/une-journee-avec-bird-v1.mp4"


class _PageGZip:
    """GZip for the pages and static files only: /api/ answers go out as they are written."""

    def __init__(self, app) -> None:
        self.app, self.gzip = app, GZipMiddleware(app, minimum_size=1024)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and not scope["path"].startswith("/api/"):
            await self.gzip(scope, receive, send)
        else:
            await self.app(scope, receive, send)


def csp_for(local_port: int | None) -> str:
    """The app's CSP. The one exception to « no other origin »: Bird local, the user's own machine, on its exact
    loopback origins (connect for the API, img for its signed pictures); nothing wider, no other port."""
    local = f" http://127.0.0.1:{local_port} http://localhost:{local_port}" if local_port else ""
    return (
        f"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:{local}; font-src 'self'; "
        "media-src 'self'; "  # the morning brief's muted loop on /a-propos/ (site/assets/video), same origin only
        f"connect-src 'self'{local}; "
        "frame-src 'self'; "  # only the canvas preview frame (/canvas/frame, sandboxed, no network: see canvas_web)
        "manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


CSP = csp_for(8765)  # the default deployment (Settings.local_bird_port)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    # geolocation for this origin only: the morning brief's « Utiliser ma position », asked on a tap, rounded to ≈ 1 km
    # by the page and never stored (birds/harness/tools/opendata/brief.py); every frame and third party stays without
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(self)",
}
MODES = ("demo", "server", "user")
INTERNAL_ERROR = {"fr": "Une erreur interne est survenue.", "en": "Something went wrong on our side."}
CHAT_TIMEOUT = {"fr": "Ce tour a dépassé le temps prévu : Bird l'a arrêté. Relancez-le pour une réponse complète.",
                "en": "This turn ran past its time: Bird stopped it. Send it again for a full answer."}


_ChartCell = Annotated[str, Field(max_length=80)] | float | int | None


class DataSourceIn(BaseModel):
    """Where an open-data chart's figures come from (stats.py, finance.py ``data_source``), sent back with it so an
    edit keeps its source line and licence; checked again against the providers' own hosts (chartedit.data_source)."""

    # every field at most 300 (app.js sentSource slices to 300): a longer label never turns the whole message away
    label: str | None = Field(default=None, max_length=300)  # none: chartedit.data_source drops the line
    dataset: str | None = Field(default=None, max_length=300)
    url: str | None = Field(default=None, max_length=300)
    license: str | None = Field(default=None, max_length=300)
    license_url: str | None = Field(default=None, max_length=300)
    updated: str | None = Field(default=None, max_length=300)
    subtitle: str | None = Field(default=None, max_length=300)
    note: str | None = Field(default=None, max_length=300)


class ChartIn(BaseModel):
    """The chart an answer showed (answer.charts[0]), sent back with that answer so a follow-up (« Trie par valeur »,
    « Ajoute une série : … ») edits its rows; checked again by birds.harness.followup.previous_chart."""

    title: str = Field(default="", max_length=200)
    type: str = Field(max_length=16)
    columns: list[Annotated[str, Field(max_length=80)]] = Field(max_length=7)
    rows: list[Annotated[list[_ChartCell], Field(max_length=7)]] = Field(max_length=50)
    unit: str | None = Field(default=None, max_length=12)
    source: str | None = Field(default=None, max_length=12)
    # what a later edit keeps (birds/harness/chartedit.py): the colours the user named, horizontal bars, the version
    colors: dict[Literal["points", "series"], dict[Annotated[str, Field(max_length=80)], Annotated[str, Field(
        max_length=12)]]] | None = None  # fmt: skip
    horizontal: bool | None = None
    version: int | None = Field(default=None, ge=1, le=999)
    data_source: DataSourceIn | None = None  # an official series: its provider, kept through an edit (audit 4)


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    memo: str | None = Field(default=None, max_length=4000)  # compact record of the tools of that turn
    interrupted: bool = False  # the answer was stopped or cut by max_tokens: marked as such in the history
    chart: ChartIn | None = None  # the chart that answer showed (data for the harness, never for the model)
    # the drawing that answer showed ({scene, version, history}: birds/harness/draw.previous_drawing checks it again),
    # sent back so « ajoute un soleil » makes its next version; data for the harness, never for the model
    drawing: dict | None = None
    # the diagram that answer showed ({code, title, kind, version, history}: birds/harness/diagram.previous_diagram
    # reads the code again), sent back so « ajoute une étape » makes its next version; data for the harness only
    diagram: dict | None = None
    # the reasoning of an answer that wrote a code page (app.js apiMessages: the last two): sent back to the model
    # only under the measured « keepthink » arm (birds/harness/codearms.py), within the history budget
    reasoning: str | None = None

    @field_validator("reasoning", mode="before")
    @classmethod
    def _reasoning_tail(cls, value):
        """At most its last KEEP_MSG_CHARS characters (its end holds the plan); anything else is dropped."""
        from birds.harness.codearms import KEEP_MSG_CHARS

        return value[-KEEP_MSG_CHARS:] if isinstance(value, str) and value.strip() else None

    @field_validator("diagram", mode="before")
    @classmethod
    def _diagram_or_nothing(cls, value):
        """A diagram of another shape, or too large (12 versions of 6 000 characters stay below 96 KB), is dropped."""
        import json as _json

        if not isinstance(value, dict):
            return None
        try:
            return value if len(_json.dumps(value)) <= 96_000 else None
        except (TypeError, ValueError):
            return None

    @field_validator("drawing", mode="before")
    @classmethod
    def _drawing_or_nothing(cls, value):
        """A drawing of another shape, or too large (20 versions of 24 shapes stay far below 64 KB), is dropped."""
        import json as _json

        if not isinstance(value, dict):
            return None
        try:
            return value if len(_json.dumps(value)) <= 64_000 else None
        except (TypeError, ValueError):
            return None

    @field_validator("chart", mode="wrap")
    @classmethod
    def _chart_or_nothing(cls, value, handler):
        """A chart of another shape (a richer analysis chart, an older app) is dropped, never the whole request."""
        try:
            return handler(value)
        except ValidationError:
            return None


class ImageIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    url: str = Field(min_length=32, max_length=1_500_000)  # data:image/(png|jpeg|webp);base64,...


class WbSelection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sheet: str = Field(min_length=1, max_length=64)
    range: str = Field(min_length=2, max_length=40, pattern=r"^\$?[A-Za-z]{1,3}\$?\d{1,7}(:\$?[A-Za-z]{1,3}\$?\d{1,7})?$")
    # True: selected in the open sheet with no chip saying so; used only when the words point at it (« la sélection »)
    soft: bool = False
    # a selection in several parts (Ctrl + click), the active range included: same shape, ten at most
    ranges: list[Annotated[str, Field(min_length=2, max_length=40, pattern=r"^\$?[A-Za-z]{1,3}\$?\d{1,7}(:\$?[A-Za-z]{1,3}\$?\d{1,7})?$")]] | None = Field(default=None, max_length=10)  # fmt: skip


class Attachment(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    content: str
    upload_id: str | None = Field(default=None, pattern=r"^[a-z2-7]{26}$", max_length=26)
    encoding: Literal["text", "base64"] = "text"  # base64: an office file or PDF, read by read_file on the server
    # what an earlier turn of this conversation read on the scanned pages of this PDF ({"2": "text"}): sent back by
    # the browser so the pages are not read again. Untrusted like the file itself: capped and defanged on use.
    ocr: dict[str, str] | None = Field(default=None, max_length=50)
    # brought by THIS message (the app re-sends every attachment of the conversation each turn): a table of an
    # earlier message is computed on only when the turn asks for it (birds/harness/analysis/hooks.brought)
    fresh: bool | None = None
    # the workbook module's patch log for this file (birds/harness/workbook/ops.py): kept by the browser with the
    # file, replayed by the server each turn, never stored. Each patch is validated again before it is replayed.
    patches: list[dict] | None = Field(default=None, max_length=200)
    # the range selected in the workbook's Bird panel (sheet-assist.js) when the turn is asked from it: A1 only, checked
    # again against the workbook by the planner (birds/harness/workbook/planner.scope_of), ignored when invalid
    selection: WbSelection | None = None


BINARY_ATTACHMENTS = (".pdf", ".docx", ".xls", ".xlsx", ".xlsm", ".pptx")
from birds.harness.runner import COMPUTER_FILES  # noqa: E402  (accepted only with Bird Runner)


class MadeFile(BaseModel):
    """A file Bird delivered in an earlier turn of the conversation (a document it made, a figure a run drew, a
    converted file), sent back by the app so a later turn can work on it (birds/web/made.py). Untrusted like an
    attachment: the name is reduced to a safe basename of a known type, the content is data."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1)  # base64
    turn: int = Field(default=0, ge=0, le=9998)  # the position of the answer that delivered it (order only)


_Short = Annotated[str, Field(max_length=300)]


class PlanEditsIn(BaseModel):
    """The plan card's typed fields only (crew_plan.apply_edits re-validates each value: enums, 3–12 slides,
    headings and domains cleaned). Unknown keys are dropped; a value of the wrong type is a 422, never a 500."""

    model_config = ConfigDict(extra="ignore")

    audience: Literal["general", "decision", "experts"] | None = None
    length: Literal["short", "standard", "long"] | None = None
    n_slides: int | None = Field(default=None, ge=1, le=50)
    sections: list[_Short] | None = Field(default=None, max_length=16)
    prefer: list[_Short] | None = Field(default=None, max_length=12)
    exclude: list[_Short] | None = Field(default=None, max_length=12)
    focus: str | None = Field(default=None, max_length=400)


class AgentPlanIn(BaseModel):
    """« Lancer » on the plan card: the signed plan and the user's edits of its typed fields (crew_plan.apply_edits)."""

    token: str = Field(min_length=16, max_length=60_000)
    edits: PlanEditsIn = Field(default_factory=PlanEditsIn)


class AgentNoteIn(BaseModel):
    """A typed instruction added while the team works (crew_plan.parse_note validates the value for its kind)."""

    kind: Literal["exclude_site", "prefer_site", "audience", "length", "add_section", "focus"]
    value: str = Field(min_length=1, max_length=200)
    id: str = Field(default="", max_length=24)


class AgentNoteBody(AgentNoteIn):
    run: str = Field(min_length=8, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")


class SteerIn(BaseModel):
    """A message the person sends to Bird while its code work loop runs (« Envoyer maintenant à l'agent »)."""

    id: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    text: str = Field(min_length=1, max_length=8000)


class SteerBody(SteerIn):
    run: str = Field(min_length=8, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")


class PersonalIn(BaseModel):
    """« Instructions personnalisées » (Réglages → Personnalisation): the person's preferences, capped like the form;
    birds.harness.personal cleans and quotes them, they never become Bird's rules."""

    model_config = ConfigDict(extra="ignore")

    about: str = Field(default="", max_length=1500)  # « Ce que Bird doit savoir de vous »
    style: str = Field(default="", max_length=1500)  # « Comment Bird doit répondre »
    voice: VoiceIn | None = None  # « Votre ton » (typed, docs/PERSONALIZATION.md): applied in a temporary chat too
    hints: HintsIn | None = None  # accepted defaults and one proposal candidate: never in a temporary chat


class VoiceIn(BaseModel):
    """« Votre ton »: enumerated fields only, rendered by birds.harness.personal's templates (never free text but
    the first name and the audience, 40 characters, cleaned there)."""

    model_config = ConfigDict(extra="ignore")
    address: Literal["auto", "tu", "vous"] = "auto"
    length: Literal["balanced", "short", "detailed"] = "balanced"
    layout: Literal["auto", "bullets", "prose"] = "auto"
    emoji: Literal["auto", "none", "some"] = "auto"
    warmth: Literal["neutral", "warm", "direct", "formal"] = "neutral"
    name: str = Field(default="", max_length=40)
    audience: str = Field(default="", max_length=40)


class HintsIn(BaseModel):
    """What the person's habits made of this turn (birds/web/static/habits.js): an accepted default, and at most one
    proposal the model may offer among its next steps (nextsteps.candidate_line); the key is one of a fixed list."""

    model_config = ConfigDict(extra="ignore")
    theme_deck: CanvasTheme | None = None
    candidate: str | None = Field(default=None, max_length=60)

    @field_validator("candidate", mode="before")
    @classmethod
    def _known_candidate(cls, v):
        """One of ``personal.CANDIDATES`` (a habit « voice.length=short » or a discovery « discover.voice »), else
        dropped: a stale or unknown key from an older page never fails the turn (it used to answer 422)."""
        from birds.harness.personal import candidate

        return candidate(v) or None


PersonalIn.model_rebuild()


class ProjectIn(BaseModel):
    """« Projets » (docs/PROJECTS.md): the project this conversation belongs to, its name, its instructions and the
    names of its files (their content travels as attachments, under the same limits). The person's words, quoted in
    their own block by birds.harness.personal.project_block, never Bird's rules."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(default="", max_length=80)
    instructions: str = Field(default="", max_length=4000)
    files: list[Annotated[str, Field(max_length=160)]] = Field(default_factory=list, max_length=8)


from birds.web import knowledge_api as knowledge_api_mod  # noqa: E402  (« Bases de connaissances »)
from birds.web.knowledge_api import KnowledgeIn  # noqa: E402


class ChatBody(BaseModel):
    messages: list[Message] = Field(min_length=1)
    thinking: bool = False
    # Mode Réflexion (birds.harness.reflexion): « auto » or a bird; omitted, ``thinking`` alone decides (older clients)
    reflexion: Literal["auto", "colibri", "hirondelle", "faucon", "chouette", "albatros"] | None = None
    agent: Literal["auto", "on", "off"] = "auto"  # Mode Agent (birds.harness.crew): Auto, Activé, Désactivé
    # Mode Agent, wave 2: "plan" asks for the plan card first (the app); omitted, a decided team starts at once (API)
    agent_flow: Literal["plan", "run"] | None = None  # "run": the app, the team starts at once (no plan card first)
    agent_plan: AgentPlanIn | None = None  # « Lancer »: the signed plan, edited
    agent_slice: str | None = Field(default=None, max_length=600_000)  # the next slice of a long task (signed state)
    agent_notes: list[AgentNoteIn] = Field(default_factory=list, max_length=12)  # notes not delivered live
    # the person's messages to a running code work loop not delivered live (between two segments): read at the next
    # segment's first step (birds/canvas/work.py STEER)
    work_steer: list[SteerIn] = Field(default_factory=list, max_length=8)
    lang: Literal["fr", "en"] = "fr"
    # the hosted model chosen in the selector (birds/harness/models.py ids); checked against the registry, anything
    # unknown or unavailable answered by the default model with a notice (birds/web/models_web.py)
    model: str | None = Field(default=None, max_length=40, pattern=r"^[a-z0-9-]{1,40}$")
    attachments: list[Attachment] = Field(default_factory=list)
    images: list[ImageIn] = Field(default_factory=list, max_length=3)  # for the last user message only
    approved: list[str] = Field(default_factory=list, max_length=1)  # confirm token the user approved
    denied: list[str] = Field(default_factory=list, max_length=1)  # confirm token the user refused
    conv_lang: Literal["fr", "en"] | None = None  # the language the server decided at the first message (user event)
    conv_lang_src: Literal["text", "ui"] | None = None  # how it was decided (backends.decided_lang); none: older app
    conversation_id: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
    )
    sync_history: bool = Field(default=False, strict=True)
    history_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,80}$")
    tz: str | None = Field(default=None, max_length=64)  # Intl.DateTimeFormat().resolvedOptions().timeZone
    canvas: dict | None = None  # the artifact open in the canvas ({aid, version, doc, target}): see canvas_web
    # the code repository attached to the conversation (« Connecter un dépôt », {"id": cp_…, "head"?}): its note in
    # the system message and its project tools (birds/web/codegit_web.turn_repo); another person's: ignored
    repo: dict | None = None
    # the files Bird delivered earlier in this conversation (birds/web/made.py), and the pictures of the open
    # deliverable ({media id: base64}) when the message may need its file (« exporte en PDF »)
    made: list[MadeFile] = Field(default_factory=list, max_length=8)
    canvas_media: dict[str, str] = Field(default_factory=dict, max_length=10)
    home: HomeIn | None = None  # the morning brief's place: « Ma ville », or a position rounded to ≈ 1 km (HomeIn)
    personal: PersonalIn | None = None  # « Instructions personnalisées », when the person turned them on
    project: ProjectIn | None = None  # « Projets »: the conversation's project (never in a temporary chat)
    knowledge: KnowledgeIn | None = None  # « Bases de connaissances »: the bases of this turn (birds/web/knowledge_api)
    studio: dict | None = None  # a Bird AI Studio agent for this turn (birds/web/studio/spec.clean_payload)
    # the person's MCP connectors (docs/MCP.md, birds/web/studio/chat_connectors.resolve_chat): {"account": true}
    # signed in (the database's), or {"items": [records with sealed secrets]} kept by this browser
    connectors: dict | None = None
    # the memo of repeated questions (birds/harness/answer_cache.py): the page says whether the chat is temporary
    # (absent: an older page, never written to the memo) and whether this is « Régénérer » (the memo is not read)
    temporary: bool | None = None
    fresh: bool = False
    temp: bool = False  # a temporary chat: the memory is neither read nor fed (docs/SYNC.md)
    nopers: bool = False  # « Pas cette fois »: this question once without any personalization (no tone, no note)
    # « Refaire autrement » (birds/harness/redo.py): a typed intent for this new version, and the previous version's
    # length in words (counted by the page) for « Plus court » / « Plus détaillé »
    redo: Literal["shorter", "longer", "web"] | None = None
    redo_words: int | None = Field(default=None, ge=0, le=20000)
    mem_rev: int | None = Field(default=None, ge=0, le=10**9)  # the memory snapshot the conversation pinned
    search: SearchIn | None = None  # « + Outils » › Recherche: sources and speed of web_search (tools/scope.py)
    # « Demander avant chaque exécution » (the chat's tools menu): absent until the person chose, then their boolean;
    # anything but a real boolean counts as « never chose » (never read as a choice: canvas_work.asks_runs)
    runner_ask: bool | None = None
    # Bird's notepad for this conversation or its project (birds/web/notes_web.py): kept by the page, sent with each
    # request, never in a temporary chat; absent = no notepad this turn (the `notes` tool is then not offered)
    notes: NotesIn | None = None

    @field_validator("runner_ask", mode="before")
    @classmethod
    def _runner_ask_bool(cls, v):
        return v if isinstance(v, bool) else None


class SearchIn(BaseModel):
    """The person's search sources and speed (« + Outils » › Recherche): a hint for web_search, never a reason to
    search; checked here and again by birds/harness/tools/scope.parse."""

    model_config = ConfigDict(extra="forbid")

    sources: Literal["web", "public", "academic"] = "web"
    depth: Literal["fast", "deep"] = "fast"


class HomeIn(BaseModel):
    """The morning brief's place (birds/harness/tools/opendata/brief.py): « Ma ville » as the person saved it in
    this browser, or, after a tap on « Utiliser ma position », coordinates the page rounded to 2 decimals (≈ 1 km).
    Used by that tool and, as the centre of a kind of place asked with no place (« il me faut une pizza »,
    birds/harness/tools/places.py home_centre), by find_places; rounded again here, never logged nor stored."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, max_length=80, pattern=r"^[^<>{}\[\]\\|\"\n\r\t]+$")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)

    def plain(self) -> dict | None:
        if self.lat is not None and self.lon is not None:
            return {"lat": round(self.lat, 2), "lon": round(self.lon, 2)}
        name = " ".join((self.name or "").split())
        return {"name": name} if name else None


class CancelBody(BaseModel):
    turn: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class TestBody(BaseModel):
    lang: Literal["fr", "en"] = "fr"


class ExportBody(BaseModel):
    format: Literal["docx", "md"] = "docx"
    title: str = Field(default="Bird", max_length=200)
    content: str = Field(min_length=1, max_length=120_000)


class TitleBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    answer: str = Field(default="", max_length=4000)
    lang: Literal["fr", "en"] = "fr"
    subject: str = Field(default="", max_length=300)  # a mail drafted in the answer: its subject is the title
    ticket: str = Field(default="", max_length=600)  # the hosted model's title ticket, from the turn's « final »


TITLE_TTL = 600.0  # a title ticket is valid 10 minutes after its turn, once (birds/harness/crew_plan.ONCE)
TITLE_CHARS = 600  # what the title call reads of the question and of the answer: enough for a title


class QuoteRelayBody(BaseModel):
    key: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_-]+$")  # an instrument of Bird's checked list
    days: int = Field(default=31, ge=1, le=1900)


class RelayBody(BaseModel):
    q: str = Field(min_length=1, max_length=300)
    n: int = Field(default=6, ge=1, le=10)
    lang: Literal["fr", "en"] | None = None
    recency: Literal["day", "week", "month", "year"] | None = None
    budget: float | None = Field(default=None, ge=0.5, le=30)  # seconds the Bird local client waits for the answer


class ToolBody(BaseModel):
    tool: Literal["make_slides", "make_document", "make_sheet"]
    arguments: dict
    lang: Literal["fr", "en"] = "fr"
    # the chart card's .xlsx export: the chart drawn as a native Excel chart beside its table (type, horizontal bars,
    # the colours the user named), checked in _sheet_chart
    chart: dict | None = None


def _code_owner(request: Request):
    """Who owns a code project this turn creates (canvas_work.run_new: a new project from the chat), asked only when
    one is made; None without the project store."""
    from . import codegit_web

    who = codegit_web.WHO
    return None if who is None else (lambda: who(request))


def _sheet_chart(raw) -> dict | None:
    """The chart part of a .xlsx export, kept only in its checked shape: a type, a title, horizontal, and palette keys
    (birds.harness.chartedit.COLORS) per label or series name. Anything else is dropped."""
    from birds.harness.chartedit import COLORS

    if not isinstance(raw, dict):
        return None
    out: dict = {"type": raw.get("type") if raw.get("type") in ("bar", "line", "pie") else "bar",
                 "title": " ".join(str(raw.get("title") or "").split())[:120], "horizontal": raw.get("horizontal") is True}
    colors = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
    for kind in ("points", "series"):
        got = colors.get(kind)
        if isinstance(got, dict):
            keep = {str(k)[:60]: v for k, v in list(got.items())[:60] if v in COLORS}
            if keep:
                out.setdefault("colors", {})[kind] = keep
    return out


class ApiError(HTTPException):
    def __init__(self, status: int, code: str, message: str, *, headers: dict | None = None, **extra):
        super().__init__(status, {"code": code, "message": message, **extra}, headers=headers)


class QuotaBody(BaseModel):
    ticket: str | None = Field(default=None, max_length=2000)  # an adjustment issued in a /api/chat stream


def apply_carbon(event: Event, grid_intensity: float | None) -> Event:
    """Fill ``co2_g`` only from a reported energy and an explicitly configured grid intensity."""
    if event.get("type") != "usage":
        return event
    energy = event.get("energy_wh")
    if energy is None or event.get("energy_kind") not in ("measured", "estimated"):
        event["energy_wh"], event["energy_kind"], event["co2_g"] = None, None, None
    elif grid_intensity is None:
        event["co2_g"] = None
    else:
        event["co2_g"] = round(float(energy) / 1000.0 * grid_intensity, 4)
    return event


class RateLimiter:
    """Sliding one-minute window per client address, in this process only.

    On serverless this is best effort: each instance has its own window and instances come and go. A real limit
    needs shared storage (Vercel KV / Upstash) or the platform firewall.
    """

    def __init__(self, per_minute: int, max_clients: int = 5000):
        self.per_minute, self.max_clients = per_minute, max_clients
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client: str, now: float | None = None) -> bool:
        return self.admit(client, now) == 0

    def admit(self, client: str, now: float | None = None) -> int:
        """Consume one slot or return how many whole seconds to wait, in one critical section."""
        from math import ceil

        if self.per_minute <= 0:
            return 0
        now = time.monotonic() if now is None else now
        client = quota_mod.network(client)  # an IPv6 /64 is one client: rotating its addresses gives nothing more
        with self._lock:
            if client not in self._hits and len(self._hits) >= self.max_clients:
                self._evict(now)
            window = self._hits.setdefault(client, deque())
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= self.per_minute:
                return max(1, ceil(60 - (now - window[0])))
            window.append(now)
            return 0

    def _evict(self, now: float) -> None:
        """Room for a new client: the windows already over first, then the clients with the fewest hits, seen
        longest ago (a client at its limit stays refused). Never a reset of everyone's window (5001 addresses used to
        clear the limit of every client, audit P2)."""
        for key in [k for k, w in self._hits.items() if not w or now - w[-1] > 60]:
            del self._hits[key]
        if len(self._hits) >= self.max_clients:
            keep = self.max_clients * 9 // 10
            by_age = sorted(self._hits, key=lambda k: (len(self._hits[k]), self._hits[k][-1]))
            for key in by_age[: len(by_age) - keep]:
                del self._hits[key]


class StreamSlots:
    """The /api/chat streams each client network holds at once (a client at 20 requests a minute could otherwise run
    about 80 turns side by side, each calling the model: audit P2). A slot is freed when its worker ends; one that
    was never freed (a stream that never started) expires after ``ttl`` seconds."""

    def __init__(self, per_client: int, ttl: float):
        self.per_client, self.ttl = per_client, ttl
        self._held: dict[str, dict[int, float]] = {}
        self._lock = threading.Lock()
        self._seq = 0

    def acquire(self, client: str, now: float | None = None) -> int | None:
        """A slot id, or None when the client holds all of its slots."""
        now = time.monotonic() if now is None else now
        client = quota_mod.network(client)
        with self._lock:
            mine = {k: t for k, t in self._held.get(client, {}).items() if now - t < self.ttl}
            if len(mine) >= self.per_client:
                self._held[client] = mine
                return None
            self._seq += 1
            mine[self._seq] = now
            self._held[client] = mine
            return self._seq

    def release(self, client: str, slot: int | None) -> None:
        client = quota_mod.network(client)
        with self._lock:
            mine = self._held.get(client)
            if mine is not None and slot is not None:
                mine.pop(slot, None)
                if not mine:
                    del self._held[client]

    def held(self) -> int:
        with self._lock:
            return sum(len(v) for v in self._held.values())


def harness_config(s: Settings) -> dict:
    from birds.tools import PRODUCT_TOOL_NAMES

    held = () if s.air_quality else ("air_quality",)  # docs/OPENDATA.md: Open-Meteo's terms, BIRD_AIR_QUALITY
    from birds.harness import imagegen  # docs/IMAGES.md: no image endpoint with its key, no generate_image

    held += () if imagegen.configured() else ("generate_image",)
    return {
        **({"allowed_tools": tuple(t for t in PRODUCT_TOOL_NAMES if t not in held)} if held else {}),
        "searxng_url": s.searxng_url,
        "searxng_urls": s.searxng_urls,
        "searxng_key": s.searxng_key,
        "runner_url": s.runner_url,
        "runner_token": s.runner_token,
        "runner_kind": "shared" if s.runner_url and s.runner_token else None,
        "browser_url": s.browser_url,
        "browser_token": s.browser_token,
        "search_relay_url": s.search_relay_url,
        "search_relay_token": s.search_relay_token,
        "brave_api_key": s.brave_api_key,
        "tavily_api_key": s.tavily_api_key,
        "twelvedata_api_key": s.twelvedata_api_key,
        "coingecko_api_key": s.coingecko_api_key,
        "search_default": s.search_default,
        "search_contact": s.search_contact,
        "pin_dns": s.pin_dns,
        **s.energy_config,
        "gpu_watts": s.gpu_watts,
        "gpu_label": s.gpu_label,
        "pue": s.pue,
        "measure_gpu": s.measure_gpu,
        "wh_per_1k_tokens": s.wh_per_1k_tokens,
        "calibration_source": s.calibration_source,
        "max_steps": s.max_steps,
        "max_calls_per_step": s.max_calls_per_step,
        "max_tokens": s.max_tokens,
        "timeout_s": s.max_seconds,
        "widgets": s.geo,
        "geo_user_agent": s.geo_user_agent,
        "geo_cache_dir": s.geo_cache_dir,
        **{
            k: getattr(s, k)
            for k in ("nominatim_url", "photon_url", "ban_url", "company_url", "fx_url", "met_url", "overpass_url")
            if getattr(s, k, None)
        },
    }


def build_server_backend(s: Settings) -> Backend | None:
    """The operator's model: an OpenAI-compatible endpoint, or a model loaded in this process (local use)."""
    if s.local_llm is not None:
        local = HarnessBackend(
            s.local_llm,
            s.local_tok,
            kind="local",
            model=s.model,
            workspace=s.workspace,
            config=harness_config(s),
            history_tokens=s.history_tokens,
            msg_cap_tokens=s.history_msg_tokens,
            cache_isolation=s.cache_isolation,
        )
        local.canvas = s.canvas
        local.history_facts = s.history_facts
        local.model_key = "bird-s-4b"  # birds/harness/models.py: the default model
        return local
    if not s.base_url:
        return None
    from birds.harness import CompletionsClient

    tok = None
    if s.tokenizer:  # optional: the real tokenizer instead of the vendored chat template (needs transformers)
        from transformers import AutoTokenizer

        tok = AutoTokenizer.from_pretrained(s.tokenizer)
    from birds.harness import answer_cache, models

    # the model behind BIRD_BASE_URL (BIRD_SERVED_MODEL): Bird S 4B, as always, or Bird 35B in a Bird local installed
    # with it; then its profile (template, identity, vision, autonomy, budgets) applies, exactly as on its own endpoint
    m = models.spec(getattr(s, "served_model", None))
    if m.key in models.EXTERNAL_KEYS:
        raise ValueError("The provider backup cannot be used as the primary endpoint")
    client = CompletionsClient(s.base_url, s.model, s.api_key, timeout=s.max_seconds)
    config, history = harness_config(s), (s.history_tokens, s.history_msg_tokens)
    config["context_tokens"] = m.context_tokens  # Bird S 4B: 8 192, what its deployments serve (agent._fit_window)
    if m.key != models.DEFAULT:
        from birds.harness.template import TemplateTokenizer

        client.model_spec, client.route = m, m.route
        tok = tok or models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))
        config, history = {**config, **m.config()}, (m.history_tokens, m.history_msg_tokens)
        config.update(models.energy_config(m))  # its own figures, never the 4B's (a nvidia-smi measure still wins)
    # the memo of repeated questions wraps the hosted model's one client (BIRD_ANSWER_CACHE: shadow | on)
    llm = answer_cache.wrap(client, s)
    backend = HarnessBackend(
        llm,
        tok,
        kind="completions",
        model=s.model,
        workspace=s.workspace,
        config=config,
        http=fetch_client(s),
        history_tokens=history[0],
        msg_cap_tokens=history[1],
        cache_isolation=s.cache_isolation,
    )
    backend.canvas = s.canvas
    backend.history_facts = s.history_facts
    backend.model_key = m.key  # birds/harness/models.py: the default model, or the one a Bird local serves
    return backend


def fetch_client(s: Settings):
    """read_page's HTTP client. Behind a filtering egress proxy (BIRD_PIN_DNS=0) it uses the proxy settings."""
    if s.pin_dns:
        return None  # the harness default: no proxy variables, connection pinned to the validated address
    import httpx

    return httpx.Client(follow_redirects=False)


def image_client(s: Settings):
    """A fresh client for one /api/img fetch: no proxy variables (unless behind a filtering proxy, like read_page),
    no redirects followed by httpx (guard.fetch_image checks each hop), and so no cookie jar shared between images."""
    import httpx

    return fetch_client(s) or httpx.Client(trust_env=False, follow_redirects=False)


class ImageCache:
    """Small in-process LRU of re-encoded images: 32 entries, 6 MB, 1 hour. Best effort, per instance."""

    def __init__(self, entries: int = 32, max_bytes: int = 6_000_000, ttl: float = 3600.0):
        from collections import OrderedDict

        self.entries, self.max_bytes, self.ttl = entries, max_bytes, ttl
        self._data: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            hit = self._data.get(key)
            if hit is None or time.monotonic() - hit[0] > self.ttl:
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return hit[1]

    def put(self, key: str, data: bytes) -> None:
        with self._lock:
            self._data[key] = (time.monotonic(), data)
            self._data.move_to_end(key)
            while len(self._data) > self.entries or sum(len(v[1]) for v in self._data.values()) > self.max_bytes:
                self._data.popitem(last=False)


# 16 Mpx is ample for a 640 px card. A small compressible file can still decode big (an 8000 x 5000 RGBA PNG of
# 165 KB is 160 MB of pixels), so decoding is also bounded in concurrency.
IMG_MAX_PIXELS = 16_000_000
IMG_DECODES = threading.BoundedSemaphore(3)
IMG_MAX_SIDE, IMG_MIN_SIDE, IMG_OUT_SIDE = 8000, 64, 640
_MAGIC = {
    "image/png": lambda b: b.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    "image/gif": lambda b: b[:6] in (b"GIF87a", b"GIF89a"),
    "image/webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP",
}


def reencode_image(ctype: str, raw: bytes) -> bytes:
    """Check the bytes really are the declared type, then re-encode the first frame as WebP, long side <= 640 px.
    Re-encoding drops EXIF/GPS and any payload hidden in the file. Raises ApiError."""
    import io

    from PIL import Image, ImageOps

    if not _MAGIC.get(ctype, lambda b: False)(raw):
        raise ApiError(415, "image_type", "the file is not the image type it claims to be")
    import warnings

    try:
        with warnings.catch_warnings():  # the size check below refuses bombs before decoding: no warning needed
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            im = Image.open(io.BytesIO(raw))
        with im:
            w, h = im.size
            if w * h > IMG_MAX_PIXELS or max(w, h) > IMG_MAX_SIDE:
                raise ApiError(422, "image_invalid", "image too large to decode")
            if min(w, h) < IMG_MIN_SIDE:
                raise ApiError(422, "image_too_small", "image too small to show")
            im.seek(0)
            # no full-size copy: JPEG decodes at a reduced scale (draft), the rest is reduced in place
            if im.format == "JPEG":
                im.draft("RGB", (2 * IMG_OUT_SIDE, 2 * IMG_OUT_SIDE))
            with IMG_DECODES:
                im.thumbnail((IMG_OUT_SIDE, IMG_OUT_SIDE), reducing_gap=2.0)
            frame = ImageOps.exif_transpose(im)  # on the small image: a small copy, detached from the file
            alpha = frame.mode in ("RGBA", "LA") or (frame.mode == "P" and "transparency" in frame.info)
            frame = frame.convert("RGBA" if alpha else "RGB")
    except ApiError:
        raise
    except Exception:  # noqa: BLE001 - truncated, corrupt or a decompression bomb
        raise ApiError(422, "image_invalid", "this image cannot be read") from None
    out = io.BytesIO()
    frame.save(out, "WEBP", quality=80, method=4)
    return out.getvalue()


TOOL_TEXT = {  # why a tool is on or off on this deployment, for the "available tools" panel
    "web_search": ("Recherche : {label}", "Search: {label}"),
    # no search backend label (the demo, or a backend that does not name itself): a whole sentence, never "Recherche :"
    "web_search_plain": ("Cherche sur le web et cite ses sources", "Searches the web and cites its sources"),
    "web_search_off": (
        "Désactivée par l'exploitant (BIRD_SEARCH_DEFAULT=none)",
        "Switched off (BIRD_SEARCH_DEFAULT=none)",
    ),
    "read_page": (
        "Lit une page publique (http/https, adresses publiques, 2 Mo au plus)",
        "Reads a public page (http/https, public addresses, 2 MB at most)",
    ),
    "read_file": (
        "Actif quand vous joignez un document (texte, PDF, Word, Excel, PowerPoint) ou une image",
        "Active when you attach a document (text, PDF, Word, Excel, PowerPoint) or an image",
    ),
    "read_file_ws": ("Lit les documents mis à sa disposition", "Reads the documents made available to it"),
    "draft_email": ("Prépare un brouillon ; rien n'est envoyé", "Prepares a draft; nothing is sent"),
    "make_slides": ("Crée un .pptx, téléchargeable ici", "Creates a .pptx, downloadable here"),
    "make_document": ("Crée un .docx, téléchargeable ici", "Creates a .docx, downloadable here"),
    "make_sheet": ("Crée un .xlsx, téléchargeable ici", "Creates a .xlsx, downloadable here"),
    "make_chart": (
        "Affiche un graphique dans la conversation (barres, courbe, camembert)",
        "Shows a chart in the chat (bar, line, pie)",
    ),
    "edit_chart": (
        "Modifie le graphique affiché (couleurs, type, tri, titre, valeurs) : une nouvelle version",
        "Changes the chart shown (colours, type, order, title, values): a new version",
    ),
    "find_places": ("Cherche des lieux et adresses (OpenStreetMap)", "Finds places and addresses (OpenStreetMap)"),
    "find_company": ("Consulte l'annuaire officiel des entreprises", "Looks up the official French company register"),
    "convert_currency": ("Convertit une somme au taux BCE du jour", "Converts an amount at the ECB rate of the day"),
    "get_weather": ("Prévisions météo (MET Norway)", "Weather forecast (MET Norway)"),
    "run_python": (
        "Désactivé : exécuter du code demande un vrai bac à sable, absent de ce déploiement",
        "Off: running code needs a real sandbox, which this deployment does not have",
    ),
    "run_python_remote": (
        "Exécute du code Python sur un ordinateur distant isolé, séparé de vos conversations",
        "Runs Python code on an isolated remote computer, away from your conversations",
    ),
}
# --- open data (birds/opendata_schemas.py)
from birds.opendata_schemas import OPENDATA_TEXT  # noqa: E402

TOOL_TEXT.update(OPENDATA_TEXT)
from birds.recall_schemas import RECALL_TEXT  # noqa: E402  (the personal recall: the person's own exchanges)

TOOL_TEXT.update(RECALL_TEXT)
from birds.knowledge_schemas import KNOWLEDGE_TEXT  # noqa: E402  (knowledge bases: the person's documents)

TOOL_TEXT.update(KNOWLEDGE_TEXT)
from birds.filejob_schemas import FILEJOB_TEXT  # noqa: E402  (file jobs on Bird's remote computer)

TOOL_TEXT.update(FILEJOB_TEXT)
from birds.console_schemas import CONSOLE_TEXT  # noqa: E402  (the console of Bird's remote computer)

TOOL_TEXT.update(CONSOLE_TEXT)
from birds.site_schemas import SITE_TEXT  # noqa: E402

TOOL_TEXT.update(SITE_TEXT)
import birds.harness.tools.image  # noqa: E402, F401  (registers generate_image in the harness's tables)
from birds.image_schemas import IMAGE_TEXT  # noqa: E402  (image generation, docs/IMAGES.md)

TOOL_TEXT.update(IMAGE_TEXT)
# --- end open data


SEARCH_PROBE_TTL_S = 300.0  # the SearXNG health is probed at most once in this long
SEARCH_PROBE_WAIT_S = 1.5  # /api/health waits this long for a fresh probe, then answers « checking »
_PROBE: dict = {"at": -1e9, "value": None, "running": False}
_PROBE_LOCK = threading.Lock()


def _search_probe(s: Settings) -> dict | None:
    """The cached health of the SearXNG instances (birds.harness.tools.search.probe): engines that answer, results
    on a canary query, unresponsive engines, per-engine errors (/stats/errors through the gate), one row per instance
    under ``instances`` (an id, never the URL). Probed in a thread at most every SEARCH_PROBE_TTL_S; never blocks
    health for more than SEARCH_PROBE_WAIT_S."""
    if not s.searxng_url:
        return None
    with _PROBE_LOCK:
        fresh = time.monotonic() - _PROBE["at"] < SEARCH_PROBE_TTL_S
        start = not fresh and not _PROBE["running"]
        if start:
            _PROBE["running"] = True
    if start:
        done = threading.Event()

        def run() -> None:
            import httpx

            from birds.harness.tools.search import engine_errors, probe, searxng_urls
            from birds.harness.tools.search_budget import public_id

            rows = []
            try:
                with httpx.Client(timeout=4.0, follow_redirects=False) as http:
                    for url in searxng_urls(s):  # every instance, with the parameters of a real search
                        row = probe(url, http, key=s.searxng_key)
                        row["id"] = public_id(f"searxng|{url.rstrip('/')}/search")  # never the URL itself
                        row["engine_errors"] = engine_errors(url, http, key=s.searxng_key)
                        rows.append(row)
                value = dict(rows[0], instances=rows)
            except Exception as e:  # noqa: BLE001 - the probe reports, never breaks health
                value = {"backend": "searxng", "ok": False, "error": type(e).__name__}
            with _PROBE_LOCK:
                _PROBE.update(at=time.monotonic(), value=value, running=False)
            done.set()

        threading.Thread(target=run, name="bird-search-probe", daemon=True).start()
        done.wait(SEARCH_PROBE_WAIT_S)
    value = _PROBE["value"]
    return dict(value) if value is not None else {"backend": "searxng", "status": "checking"}


def search_chain_health() -> dict:
    """The search chain as this process lived it (docs/SEARCH.md): circuit breakers (open or not, why, for how long)
    and counters per backend and code, latencies, cache hits, fallbacks, recency hints; the licensed APIs' monthly
    spend against the operator's cap (tools/search_spend.py). No URL, no query."""
    from birds.harness.tools import search_spend
    from birds.harness.tools.search_budget import BREAKERS, STATS

    return {"breakers": BREAKERS.snapshot(), "stats": STATS.snapshot(), "spend": search_spend.snapshot()}


def tools_info(s: Settings, backend, *, image_enabled: bool = True) -> dict:
    """Which tools the model may use here, which are off, and why. Also which search backend answers."""
    from birds.tools import PRODUCT_TOOL_NAMES

    offered = set(getattr(backend, "tools", []) or [])
    if not image_enabled:
        offered.discard("generate_image")
    search = getattr(backend, "search_info", None) or {}
    out = []
    for name in PRODUCT_TOOL_NAMES:
        state = "on" if name in offered else "off"
        key = name
        if name == "read_file" and s.workspace is None and getattr(backend, "kind", "") != "demo":
            state, key = "attach", "read_file"
        elif name == "read_file":
            key = "read_file_ws"
        elif name == "web_search" and state == "off":
            key = "web_search_off"
        elif name == "run_python" and state == "on" and s.runner_url and s.runner_token:
            key = "run_python_remote"
        elif name == "file_job":  # needs Bird Runner; then offered on the turns that hold a file
            on = bool(s.runner_url and s.runner_token) and getattr(backend, "kind", "") != "demo"
            state, key = ("on", "file_job") if on else ("off", "file_job_off")
        elif name == "run_command":  # the console of Bird Runner, with run_python
            on = bool(s.runner_url and s.runner_token) and getattr(backend, "kind", "") != "demo"
            state, key = ("on", "run_command") if on else ("off", "run_command_off")
        elif name == "look_at_site" and state == "off":  # offered by the router to Bird 35B, in the code canvas
            key = "look_at_site_off"
        elif name == "generate_image" and state == "off":  # no image endpoint configured (docs/IMAGES.md)
            key = "generate_image_off"
        label = search.get("label") or ""
        if key == "web_search" and not label.strip():
            key = "web_search_plain"
        fr, en = TOOL_TEXT.get(key, ("", ""))
        out.append({"name": name, "state": state, "fr": fr.format(label=label), "en": en.format(label=label)})
    # only the label people read (« via … »); the backend and its fallback stay in /api/health/full
    return {"tools": out, "web_label": search.get("label") or ""}


def peer_ip(request, trusted_proxies: int = 0) -> str:
    """The client address for the rate limiters. X-Forwarded-For is written by the client and is only read when the
    operator says how many proxies of their own sit in front (``BIRD_TRUSTED_PROXIES``, 1 on Vercel): each proxy
    appends the address it saw, so the client is the N-th entry from the right, never the first one."""
    peer = request.client.host if request.client else "?"
    if trusted_proxies <= 0:
        return peer
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    return hops[-min(trusted_proxies, len(hops))] if hops else peer


def create_app(
    settings: Settings | None = None, *, server_backend: Backend | None = None, demo: Backend | None = None
) -> FastAPI:
    """Build the app. ``server_backend`` / ``demo`` override what the settings would build (tests)."""
    s = settings or Settings()
    if s.grid_intensity is not None and s.grid_intensity < 0:
        raise ValueError("grid_intensity must be >= 0")
    # which outside services this process calls (counters per service class, never a URL): birds/harness/outbound.py
    from birds.harness import outbound

    outbound.install()
    outbound.register(s.base_url, "model")
    for u in (s.searxng_url, *s.searxng_urls):
        outbound.register(u, "searxng")
    outbound.register(getattr(s, "supabase_url", None), "supabase")
    demo = demo or DemoBackend(delay=s.demo_delay, energy=s.energy_config if s.demo_energy else None)
    server = server_backend if server_backend is not None else build_server_backend(s)
    # the models of the selector (birds/harness/models.py, birds/web/models_web.py): the default one is ``server``;
    # the others only where their endpoint is configured (BIRD_MODEL_35B_BASE_URL…), never for a test's own backend
    from . import model_switch, models_web

    for epnt in (getattr(s, "model_endpoints", None) or {}).values():
        outbound.register(epnt.base_url, "model")
    selector = models_web.Hosted(
        server, models_web.build_extra(s, harness_config, fetch_client) if server_backend is None and server else {},
        preferred=getattr(s, "model_eval", "") or None, served=getattr(s, "served_model", None),
        choice=bool(getattr(s, "model_choice", False)),
        # which models the owner switched on (/admin « Modèles », birds/web/model_switch.py): Bird's database once
        # accounts are built (attached below), else BIRD_MODELS_ENABLED, else every model
        switch=model_switch.ModelSwitch(model_switch.from_env(getattr(s, "models_enabled", "") or None)))
    # the side features follow the priority model (never the default's machine while a higher model answers)
    side = models_web.Following(selector.current) if server is not None and selector.extra else server
    limiter = RateLimiter(s.rate_limit)
    # A title, a session refresh or opening a workbook must never spend a chat message.
    chat_limiter = RateLimiter(s.rate_limit)
    chat_streams = StreamSlots(s.chat_streams_per_client, s.max_seconds + s.chat_overrun_seconds + 60)
    img_limiter = RateLimiter(s.img_rate_limit)
    img_cache = ImageCache()

    # FastAPI's own OpenTelemetry off: Bird exports no telemetry, and on Vercel the runtime's logger provider made
    # every request crash (get_logger TypeError, 04/12/2026)
    app = FastAPI(title="Bird", docs_url=None, redoc_url=None, openapi_url=None,
                  telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False})  # fmt: skip
    app.state.chat_streams = chat_streams
    from . import atelier_resume, history_replay
    from .live_turns import Gone, LiveTurns

    # answers that pick up after a dropped connection (birds/web/live_turns.py, docs/RESUME.md)
    live_turns = app.state.live_turns = LiveTurns()
    # the first screen's files travel compressed; never /api/ (the SSE stream of /api/chat must not be buffered,
    # whatever the installed Starlette excludes on its own)
    app.add_middleware(_PageGZip)
    app.state.settings, app.state.demo, app.state.server_backend = s, demo, server
    app.state.hosted = selector
    # upstream client for /api/img: a fresh one per image (no cookie jar survives); tests swap in a mock transport
    app.state.image_client = lambda: image_client(s)
    app_csp = csp_for(s.local_bird_port)

    from . import ms365
    from .http_headers import HTTPHeaders

    def refuse_frame(request: Request):
        from .canvas_web import frame_request_refused

        if ms365.is_panel(request) and request.headers.get("sec-fetch-dest") == "iframe":
            return None  # Office hosts are restricted by the task pane's frame-ancestors policy.
        if frame_request_refused(request):
            return PlainTextResponse("frame refused", status_code=403)
        return None

    def security_headers(request: Request, status, headers):
        for key, value in SECURITY_HEADERS.items():
            headers[key] = value
        headers["Content-Security-Policy"] = app_csp
        path = request.url.path
        if path.startswith("/static/v/") and status == 200:
            pass  # versioned (birds.web.assets): immutable, or no-cache for a version this process does not serve
        elif path.startswith("/static/"):
            # unversioned URLs (manifest icons, old pages): browsers revalidate; a CDN may keep a copy a day
            headers["Cache-Control"] = assets.REVALIDATE
        elif path == "/" or path == "/manifest.webmanifest":
            headers["Cache-Control"] = "no-cache"
        elif path == "/api/img" and status == 200:
            pass  # a re-encoded public image, signed URL: cacheable (set by the route)
        elif path in ("/api/map", "/api/icon") and status == 200:
            pass  # same-origin images: "private, max-age=86400" set by birds.web.mapimg
        elif path.startswith("/api/"):
            headers["Cache-Control"] = "no-store"
        if path.startswith("/api/") and "X-Bird-Version" not in headers:
            # every answer says the deployed front-end version: a page left open learns of a deployment at its next
            # request, whatever it is (update.js), not only at its next chat message
            headers["X-Bird-Version"] = assets.current()
        if path.startswith("/s/"):  # a shared conversation's public page: no frame at all (birds/web/share.py)
            from .share import SHARE_CSP

            headers["Content-Security-Policy"] = SHARE_CSP
        if path == "/canvas/frame":
            from .canvas_web import frame_headers

            frame_headers(headers)  # the sandboxed preview frame has its own, stricter-on-network policy
        if status == 200 and ms365.is_panel(request) and headers.get("content-type", "").startswith("text/html"):
            ms365.panel_headers(headers)
        if status == 200 and path.startswith("/microsoft365/") and path.removeprefix("/microsoft365/") in ms365.ICONS:
            headers["Cross-Origin-Resource-Policy"] = "cross-origin"

    app.add_middleware(HTTPHeaders, guard=refuse_frame, update=security_headers)

    # the project's own vercel.app aliases (a mistyped or old link) go to the real domain, path and query kept;
    # deployment URLs (bird-<hash>-<team>.vercel.app, previews) are not touched: they are how a build is checked
    import os as _os

    canonical = (_os.environ.get("BIRD_CANONICAL_HOST") or "www.askbird.io").strip().lower()
    mistaken = {h.strip().lower() for h in (_os.environ.get("BIRD_REDIRECT_HOSTS")
                                            or "bird-s.vercel.app,bird-s-dubrou.vercel.app").split(",") if h.strip()}  # fmt: skip

    def canonical_host(request: Request):
        host = (request.headers.get("host") or "").split(":")[0].strip().lower()
        if canonical and host in mistaken and host != canonical:
            url = f"https://{canonical}{request.url.path}" + (f"?{request.url.query}" if request.url.query else "")
            return RedirectResponse(url, status_code=308)
        return None

    app.add_middleware(HTTPHeaders, guard=canonical_host)

    # ------------------------------------------------------------------ request guards

    def client_ip(request: Request) -> str:
        return peer_ip(request, settings.trusted_proxies)

    def same_origin(request: Request) -> None:
        if getattr(request.state, "bird_local_cross", False):
            return  # Bird local: the guard (birds.web.local) accepted this origin and its pairing code
        origin = request.headers.get("origin")
        if origin:
            host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
            if origin.split("://", 1)[-1].rstrip("/").lower() != host.lower():
                raise ApiError(403, "cross_origin", "cross-origin requests are not accepted")
        if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
            raise ApiError(403, "cross_origin", "cross-origin requests are not accepted")

    def guard_request(request: Request, *, chat_message: bool = False) -> None:
        """Same-origin only (no CORS headers are ever sent), then the best-effort rate limit."""
        same_origin(request)
        wait = (chat_limiter if chat_message else limiter).admit(client_ip(request))
        if wait:
            raise ApiError(429, "rate_limited", "too many requests, try again shortly",
                           headers={"Retry-After": str(wait)}, retry_after=wait)

    def default_mode() -> str:
        return "server" if server is not None else "demo"

    # ------------------------------------------------------------------ daily quota without an account
    # birds/web/quota.py, docs/QUOTAS.md. Only the hosted model (mode « server ») on an online deployment: never
    # the demo, a visitor's own endpoint, Bird local or the secure mode; off when the signing key is not stable.
    quota_policy_all = quota_mod.policy_from(s)
    quota_key = quota_mod.quota_key(s.signing_secret)
    quota_zone = quota_mod.valid_tz(s.quota_tz)
    app.state.quota_clock = time.time  # tests set the day
    store = quota_mod.store_from(s) if s.signing != "ephemeral" else None
    from birds.harness.tools import search_spend

    search_spend.install(store)  # the licensed search APIs' monthly cap, counted across instances (docs/SEARCH.md)
    app.state.quota_shared = quota_mod.Shared(store, quota_key) if store is not None else None  # stage 2, optional
    # caches for repeated questions (docs/CACHES.md): the repeat counters (HMACs of the day only) in the quota store,
    # the shared level of public API answers under geo.POLICY, for the hosted model only (never Bird local)
    from birds.harness import answer_cache, toolcache

    from . import repeat_stats

    hosted_cache = server is not None and s.local_llm is None and getattr(server, "kind", "") == "completions"
    repeat_stats.configure(s.signing_secret if s.repeat_stats and s.signing != "ephemeral" else None, quota_zone,
                           enabled=hosted_cache)  # fmt: skip
    app.state.tool_cache = toolcache.install(s) if hosted_cache else None
    quota_said_off: list = []

    def quota_applies(mode: str) -> bool:
        return mode == "server" and server is not None and getattr(app.state, "bird_local", None) is None

    def quota_policy(mode: str, member=None) -> quota_mod.Policy | None:
        if not quota_applies(mode):
            return None
        if member is not None:  # a free account (birds/web/accounts.py): the caps of the member's tier
            return accounts.policy(member)
        if quota_policy_all is None and s.signing == "ephemeral" and quota_mod.guest_credits(s):
            if not quota_said_off:  # once per process: caps are asked for but cannot be kept without a stable key
                quota_said_off.append(1)
                print(json.dumps({"event": "quota", "state": "off", "why": "ephemeral_signing"}), flush=True)
        if s.signing != "ephemeral" and (plan := app.state.subscriptions.visitor()) is not None:
            # the visitor profile holds the day's credits in hundredths (its stored « messages » field): the
            # administration's value wins, the environment is only the default of a profile never saved
            return quota_mod.Policy(credits=quota_mod.plan_credits(s, plan.messages), agent=0,
                                    tz=quota_zone, ip_factor=max(0, int(s.anon_ip_factor)), plan=plan)
        return quota_policy_all

    guest_book: list = [-1e18, quota_mod.DEFAULT_RATES]  # [next read (monotonic), rates]: one short read a minute

    def guest_rates(route: str) -> tuple:
        """The rate a visitor's tokens are counted at: the hosted model's in the published price book (the one a
        free account pays), else the built-in one. Never a refusal for a book that cannot be read."""
        rpc = stats_rpc()
        if rpc is None:
            return quota_mod.DEFAULT_RATES
        if time.monotonic() >= guest_book[0]:
            guest_book[0] = time.monotonic() + 60
            book = cloud_pricing.published_catalogue(rpc)
            rows = {m.id: m for m in book.models if m.enabled and m.id in ("bird35", "bird-factory")} if book else {}
            guest_book[1] = {key: (m.input_micros, m.output_micros, m.cached_input_micros)
                             for key, m in rows.items()} or quota_mod.DEFAULT_RATES
        book = guest_book[1]
        if isinstance(book, dict):
            return book.get(cloud_usage.rate_id(route)) or max(book.values(), key=lambda r: (r[1], r[0]))
        return book

    def quota_state(request: Request, policy: quota_mod.Policy, now: float) -> quota_mod.State:
        state = quota_mod.read(request.cookies.get(quota_mod.COOKIE), quota_key, now, policy.tz)
        state.plan = policy.plan
        return state

    def quota_cookie(request: Request, policy: quota_mod.Policy, state: quota_mod.State, now: float) -> str:
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https")
        token = quota_mod.write(state, quota_key, now, policy.tz)
        return quota_mod.cookie_header(token, now, policy.tz, secure=secure)

    def quota_refuse(policy, state, scope: str, now: float, cookie: str | None = None) -> ApiError:
        """429 « quota_reached »: a stable code of its own, Retry-After until the reset, RateLimit-* headers."""
        print(json.dumps({"event": "quota", "scope": scope, "refused": True}), flush=True)  # no address, no id
        wait = quota_mod.reset_in(now, policy.tz)
        zero = {"RateLimit-Remaining": "0"} if scope == "address" else {}
        headers = {"Retry-After": str(wait), **quota_mod.headers(policy, state, now, scope), **zero}
        if cookie:
            headers["Set-Cookie"] = cookie
        return ApiError(
            429,
            "quota_reached",
            "daily limit reached for " + ("visitors without an account" if policy.tier == "anon" else "this account"),
            headers=headers,
            quota={"scope": scope, **quota_mod.public(policy, state, now)},
        )

    def quota_public(request: Request, member=None) -> dict | None:
        member = member or member_of(request)
        policy = quota_policy(default_mode(), member)
        if policy is None:
            return None
        now = app.state.quota_clock()
        if member is not None:  # counted per person in Bird's database
            # The hosted picker resolves current model rights on every health request.
            # Do not pair them with a different worker's stale plan, VM or file grants.
            refresh = request.url.path in ("/api/auth/me", "/api/quota") or (
                request.url.path == "/api/health" and tracking and hosted_cache)
            used = accounts.usage(member, policy, now, fresh=refresh)
            if used and tracking and hosted_cache:
                used.monthly = True
            return quota_mod.public(policy, used, now) if used is not None else None
        return quota_mod.public(policy, quota_state(request, policy, now), now)  # the cookie only: never the store

    # ------------------------------------------------------------------ free accounts (birds/web/accounts.py)
    # sign-in by an emailed code through this server (the page never talks to Supabase), the day's use per person
    accounts = app.state.accounts = accounts_mod.from_settings(s)
    if getattr(accounts, "auth", None) is not None:
        # the models switched on are read from Bird's database (every instance follows the console within 30 s)
        _auth = accounts.auth
        selector.switch.attach(lambda name, args: _auth.rpc(name, args, timeout=model_switch.READ_TIMEOUT_S))

    def stats_rpc():
        """Where the outside-service counters go (bird.outbound_daily, the server's secret key), or None."""
        auth = getattr(accounts, "auth", None)
        return (lambda name, args: auth.rpc(name, args, timeout=3.0)) if auth is not None else None

    def personalize_on(member) -> bool:
        """BIRD_PERSONALIZE: "1" everyone (a visitor's declared tone too), "owner" the admin accounts, "0" off."""
        m = s.personalize_mode
        return m == "1" or (m == "owner" and member is not None and
                            str(getattr(member, "email", "")).lower() in {e.lower() for e in s.admin_emails})

    def member_of(request: Request):
        """The signed-in person, when accounts are on and the hosted model's quota applies; else None."""
        if not accounts.enabled or not quota_applies(default_mode()):
            return None
        return app.state.account_of(request)

    def policy_who(request: Request, person=None):
        """Who asks, for a usage-policy incident only (birds/web/policy_turn.py): the account's id when the person is
        signed in, else the day's fingerprint of the address (quota.fingerprint: an HMAC that changes every day)."""
        from .policy_turn import Who

        uid = str(getattr(person, "id", "") or "")
        if uid:
            return Who(user_id=uid)
        return Who(visitor=quota_mod.fingerprint(quota_key, quota_mod.day_of(time.time(), quota_zone),
                                                 client_ip(request)))  # fmt: skip

    def policy_llm(mode: str, request: Request):
        """The model that screens words sent outside a turn (a running task's message, a team's instruction): the
        model a new conversation starts on (never the external backup: selector.current), a personal endpoint's own
        model, none in the demo (the child-case net alone)."""
        if mode == "demo":
            return None
        if mode == "server":
            return getattr(selector.current(), "llm", None)
        try:
            return getattr(backend_for(mode, request)[0], "llm", None)
        except Exception:  # noqa: BLE001 - an endpoint that cannot be reached: the net alone
            return None

    def policy_guard(request: Request, words: str, surface: str) -> None:
        """The usage-policy guard on words that reach a running task or team outside a turn (« Envoyer maintenant à
        l'agent », « Ajouter une consigne »): refused with the route's own error shape, recorded like a turn."""
        from birds.harness.lang import guess

        from . import policy_turn

        mode = resolve_mode(request)
        person = app.state.account_of(request) if accounts.enabled else None
        _, block = policy_turn.check(policy_llm(mode, request), words, (), surface=surface, mode=mode,
                                     local=getattr(app.state, "bird_local", None) is not None,
                                     who=policy_who(request, person), recorder=app.state.policy_recorder,
                                     lang=guess(words) or "fr")  # fmt: skip
        if block is not None:
            raise ApiError(422, "usage_policy", block.sentence(), policy=block.payload())

    from . import catalogue_backend, cloud_pricing, cloud_usage

    tracking = s.cloud_metering or s.monthly_tracking

    def cloud_offer(request):
        if not tracking or not hosted_cache or not (member := member_of(request)):
            return None
        if not hasattr(request.state, "cloud_offer"):
            request.state.cloud_offer = cloud_pricing.account_offer(stats_rpc(), member.id)
        return request.state.cloud_offer

    # Checking a balance must not in itself grant access to paid routes or larger VMs.
    app.state.monthly_offer = cloud_offer
    app.state.cloud_offer = cloud_offer if s.cloud_metering else lambda _request: None
    cloud_names = {"bird-35b": "Bird35B", models_web.FACTORY: "Bird35B"}

    def account_admission(member, policy, now, monthly, model, dm, da):
        # Never charge messages as a fallback on BirdCloud. A zero increment obtains
        # the current access rules under the assignment lock, even at the old limit.
        if tracking and hosted_cache and quota_applies("server"):
            if not cloud_usage.monthly_rate(monthly, member.id, model):
                raise ApiError(503, "monthly_unavailable", "Could not verify the monthly allowance or rate.")
            got = accounts.charge(member, policy, 0, 0, now)
            if got is None or got[1] is not None:
                raise ApiError(503, "monthly_unavailable", "Could not verify the current subscription.")
            got[0].monthly = True
            return got, 0, 0
        return accounts.charge(member, policy, dm, da, now), dm, da

    def cloud_mode():
        return s.cloud_metering and hosted_cache and selector.choice and quota_applies("server")

    def monthly_policy():
        # Report the same runtime decision used in /api/chat, even when the
        # deployment has pricing data but currently runs against a local model.
        if not (tracking and hosted_cache and accounts.enabled and quota_applies("server")):
            return "unavailable"
        return "check"

    app.state.monthly_policy = monthly_policy

    def partner_routes(offer):
        if not offer or not offer.get("remaining_micros"):
            return []
        rows = []
        for key, rate in offer["rates"].items():
            if key.startswith("ext-") and catalogue_backend.ready(rate):
                row = catalogue_backend.public(rate)
                relative = 4 * rate["input_micros"] + rate["output_micros"]
                row["intensity"] = "standard" if relative <= 3600000 else "higher" if relative < 18000000 else "high"
                if row["available"]:
                    rows.append(row)
        return rows

    def cloud_models(offer):
        # Build from the account's routes only. Never probe a disabled or off-plan endpoint.
        from birds.harness import models
        rows = []
        for key in (*cloud_names, *sorted(models_web.EXPLICIT_KEYS)):
            if not selector.on(key) or selector.backend(key) is None:
                continue
            rate = offer and offer["rates"].get(cloud_usage.rate_id(key))
            if not rate and key != models_web.FACTORY:
                continue
            if offer and (not rate or not offer["remaining_micros"]):
                continue
            why = selector.why_not(key)
            row = models.public(models.REGISTRY[key], available=why is None, reason=why, default=False,
                                context=getattr(selector.backend(key), "served_context", None))
            if key in cloud_names:
                row["label"] = cloud_names[key]
                if not why and not any(m["default"] for m in rows):
                    row["default"] = True
            if rate:
                relative = 4 * rate["input_micros"] + rate["output_micros"]
                row["intensity"] = "standard" if relative <= 3600000 else "higher" if relative < 18000000 else "high"
            rows.append(row)
        return models_web.public_routes(rows)

    # sign-in with Google / Microsoft through Supabase, PKCE held here (birds/web/sso.py, docs/SSO.md); registered
    # first: with the emailed code off, its 404 for /api/auth/start and /verify takes precedence
    sso = app.state.sso = sso_mod.from_settings(s, accounts)
    sso_mod.register(app, sso, client_ip=client_ip, api_error=ApiError)
    if sso.enabled:
        from . import sso_draft

        sso_draft.register(app, sso, client_ip=client_ip, api_error=ApiError, same_origin=same_origin)
    accounts_mod.register(app, accounts, same_origin=same_origin, client_ip=client_ip, api_error=ApiError,
                          usage_of=quota_public, health_of=lambda request: public_health(request))  # fmt: skip
    # Bird local in closed beta (birds/web/local_beta.py): the install scripts, the tickets, the relay's tokens
    beta = local_beta_mod.from_settings(s, accounts)
    local_beta_mod.register(app, beta, same_origin=same_origin, client_ip=client_ip, api_error=ApiError,
                            script_path=lambda kind: Path(__file__).with_name(f"install.{kind}"))  # fmt: skip
    # the owner's console /admin (birds/web/admin.py, docs/ADMIN.md): BIRD_ADMIN_CODE or BIRD_ADMIN_EMAILS, else 404
    from . import admin as admin_mod
    from . import model_energy

    auth = getattr(accounts, "auth", None)
    app.state.energy_profiles = model_energy.Profiles(
        (lambda name, args: auth.rpc(name, args, timeout=1.5)) if auth is not None else None)

    admin_mod.register(app, s, accounts, same_origin=same_origin, client_ip=client_ip, api_error=ApiError,
                       quota_tz=quota_zone)  # fmt: skip
    # image generation (docs/IMAGES.md): the day's allowance, and the owner's « endpoints » page /admin/images
    from . import admin_images, images_web

    images_web.mount(app, s, store=store, quota_key=quota_key, quota_zone=quota_zone, client_ip=client_ip)
    admin_images.register(app, s, app.state.admin, accounts, api_error=ApiError, audit=admin_mod.audit)

    def image_generation(request: Request) -> dict:
        return image_capability(request, quota_public(request))

    def image_capability(request: Request, quota: dict | None) -> dict:
        """Public capabilities only. Chat admission independently verifies the atomic plan."""
        from birds.harness import imagegen
        from birds.web.subscriptions import Limits

        member = member_of(request)
        # A monthly snapshot exposes access rights but omits unused daily limits.
        plan = (Limits.model_validate({"messages": 0, "agent": 0, **quota["plan"]})
                if member and quota and quota.get("plan") else None)
        standalone = getattr(app.state, "bird_local", None) is not None
        limit, tier = images_web.limit_for(s, member, plan, require_plan=accounts.requires_plan, standalone=standalone)
        eligible = tier in ("pro", "admin") or (standalone and limit > 0)
        backend = server if server is not None else demo
        offered = "generate_image" in getattr(backend, "tools", ())
        if offered and eligible and monthly_policy() == "check":
            active, _ = images_web.monthly_access(member, plan, app.state.monthly_offer(request))
        else:
            active = imagegen.active() if offered and (limit > 0 or tier == "admin") else None
        return {"eligible": eligible, "enabled": active is not None,
                "model_label": active.model_label if active else None}

    app.state.image_generation = image_generation

    def resolve_mode(request: Request) -> str:
        mode = (request.headers.get("x-bird-mode") or "").strip().lower() or default_mode()
        if mode not in MODES:
            raise ApiError(400, "invalid_mode", "unknown mode")
        if mode == "server" and server is None:
            raise ApiError(400, "not_configured", "no model endpoint is configured on this server")
        if mode == "user" and not s.allow_user_endpoint:
            raise ApiError(403, "disabled", "user-supplied endpoints are disabled on this deployment")
        if mode != "demo" and s.access_code:
            given = request.headers.get("x-bird-access") or ""
            if not hmac.compare_digest(given.encode("utf-8"), s.access_code.encode("utf-8")):
                raise ApiError(401, "access_code", "a valid access code is required")
        return mode

    def user_client(request: Request, timeout: float):
        """Client for the endpoint typed in the app's settings. Its URL, token and model are never logged or echoed."""
        from birds.harness import CompletionsClient

        try:
            base, policy = ep.validate_user_endpoint(
                request.headers.get("x-bird-endpoint") or "", s.endpoint_allowed_hosts
            )
            token = ep.clean_token(request.headers.get("x-bird-token"))
            model = ep.clean_model(request.headers.get("x-bird-model"), s.model)
        except ep.EndpointRejected as e:
            lang = "en" if (request.headers.get("x-bird-lang") or "") == "en" else "fr"
            raise ApiError(400, e.code, ep.explain(e.code, lang)) from None
        return CompletionsClient(base, model, token, timeout=timeout, egress=policy), model, base

    def binding_of(backend) -> str:
        """Ties a confirm token to the backend that issued it (the default model's: as it always was)."""
        return "server:" + tokens.digest([backend.kind, backend.model])[:16]

    def backend_for(mode: str, request: Request) -> tuple[Backend, str]:
        """(backend, binding): the binding ties a confirm token to the backend that issued it."""
        if mode == "demo":
            return demo, "demo"
        if mode == "server":
            return server, binding_of(server)
        llm, model, base = user_client(request, s.max_seconds)
        cfg = harness_config(s)
        cfg.update(wh_per_1k_tokens=None, calibration_source=None, measure_gpu=False)  # not the operator's hardware
        backend = HarnessBackend(
            llm,
            kind="completions",
            model=model,
            config=cfg,
            http=fetch_client(s),
            history_tokens=s.history_tokens,
            msg_cap_tokens=s.history_msg_tokens,
            cache_isolation=s.cache_isolation,
        )
        backend.canvas = s.canvas
        backend.history_facts = s.history_facts
        return backend, "user:" + tokens.digest([base, model])[:16]

    # ------------------------------------------------------------------ API

    # /api/health is public: what the page needs, nothing about the infrastructure (no model repository, backend,
    # endpoint hosts, search engines or ports). The operator's diagnostics are on /api/health/full, behind
    # BIRD_ADMIN_CODE (404 when it is not set).
    def model_state() -> str:
        """The state of the model a new conversation starts on: Bird 35B first when it answers (the 4B's machine is
        then neither probed nor shown starting), else the default model's."""
        if server is None:
            return "ready"
        if not getattr(app.state, "bird_local", None):
            if selector.extra_ready():
                return "ready"
            if selector.extra_starting():
                return "waking"  # the priority model restarts: shown starting, the default's machine is not woken
            if not selector.on(models_web.DEFAULT):
                return selector.lead_state()  # the default switched off: never probed (a probe wakes it)
            # With several models the selector already watches the fallback.
            # Its own cache must also serve health, or one refresh probes it twice.
            if (st := selector.status.get(models_web.DEFAULT)) is not None:
                state = st.get()
                return state if st.value is not None else "probing"
        return ep.model_state(getattr(server, "llm", None))

    def waking_at() -> int | None:
        if not getattr(app.state, "bird_local", None) and selector.status:
            return selector.lead_since()
        return ep.waking_since()

    @app.api_route("/api/health", methods=["GET", "HEAD"])
    def health(request: Request) -> dict:
        return public_health(request)

    @app.get("/api/health/full")
    def health_full(request: Request) -> dict:
        given = request.headers.get("x-bird-admin") or ""
        if not s.admin_code or not given:
            raise ApiError(404, "not_found", "not found")
        # the same code opens the console: wrong guesses here count against the console's limits (5 per 15 minutes
        # per address, 30 an hour in all), else this header would be an unlimited oracle for BIRD_ADMIN_CODE
        adm, ip, now = app.state.admin, client_ip(request), time.time()
        if adm.guess_blocked(ip, now):
            raise ApiError(404, "not_found", "not found")
        if not hmac.compare_digest(given.encode("utf-8"), s.admin_code.encode("utf-8")):
            adm.guessed_wrong(ip, now)
            raise ApiError(404, "not_found", "not found")
        shown = server if server is not None else demo
        return {
            **public_health(request),
            "model": shown.model,
            "backend": shown.kind,
            "endpoint_hosts": ["*." + h for h in s.endpoint_allowed_hosts],
            "local_bird_port": s.local_bird_port,
            "search_backend": getattr(shown, "search_info", None),
            **({"search": probe} if (probe := _search_probe(s)) is not None else {}),
            "search_chain": search_chain_health(),
            "search_daily": search_daily(),
            "caches": cache_health(),
        }

    def cache_health() -> dict:
        """The cache flags and the last 7 days of repeat counters (birds/web/repeat_stats.py, docs/CACHES.md)."""
        now = time.time()
        repeat_stats.flush(store, now, force=True)
        llm = getattr(server, "llm", None)
        return {
            "tool_cache": app.state.tool_cache is not None,
            "tool_cache_store": s.tool_cache_store,
            "tool_cache_search": s.tool_cache_search,
            "answer_cache": llm.mode if isinstance(llm, answer_cache.Memo) else "off",
            "cache_k": s.cache_k,
            "cache_epoch": s.cache_epoch,
            "repeat_stats": repeat_stats.enabled(),
            "repeat_daily": repeat_stats.summary(store, [quota_mod.day_of(now - k * 86400, quota_zone) for k in range(7)]),
        }

    def search_daily() -> dict:
        """The last 7 days of search counters (birds/web/search_stats.py), after sending this process's own."""
        now = time.time()
        search_stats.flush(store, quota_mod.day_of(now, quota_zone), now, force=True)
        return search_stats.summary(store, [quota_mod.day_of(now - k * 86400, quota_zone) for k in range(7)])

    def local_fit(mode: str):
        """Bird local's policy for this turn (birds.harness.capacity.Fit), or None: the hosted deployment, the demo."""
        cap = getattr(getattr(app.state, "bird_local", None), "capacity", None)
        if cap is None or mode != "server":
            return None
        cap.refresh()  # a restarted model server is read again at the next turn too (background, at most every 30 s)
        return cap.fit()

    def models_paused(state: str, available: list[dict]) -> bool:
        """Use only the current selector snapshot and fresh cache evidence, never another probe."""
        if selector.local or server is None:
            return False
        if state == "off":
            return True
        if state != "down":
            return False
        enabled = [m for m in available if m["reason"] not in ("disabled", "not_configured")]
        if not enabled or any(m["reason"] != "down" for m in enabled):
            return False
        if not selector.extra:
            return ep.model_paused()
        return all(getattr(selector.status.get(m["id"]), "paused", False) for m in enabled)

    def public_health(request: Request) -> dict:
        shown = server if server is not None else demo
        local = getattr(app.state, "bird_local", None)  # this process IS a Bird local (scripts/bird_local.py)
        paired = bool(getattr(request.state, "bird_local_paired", False))
        cap = getattr(local, "capacity", None)
        if cap is not None:
            cap.refresh()  # the context again after a restart of the model server (background, at most every 30 s)
        selector.local = local is not None
        offer = app.state.cloud_offer(request) if (cloud_mode() or (
            selector.extra.keys() & models_web.EXPLICIT_KEYS)) else None
        progress = cloud_pricing.public_usage(offer)
        selection = selector.selection()
        pending = selection in ("probing", "down")
        initial_lookup = selector.switch.initial_lookup if not local and models_web.FACTORY in selector.extra else ""
        if pending:
            # A cold worker denies unconfirmed routes while the console choice is loading.
            # Don't probe them, or turn the empty set into an announcement of a deliberate pause.
            hosted_state, available = selection, []
        elif cloud_mode():
            unavailable = offer is None and member_of(request) is not None
            available = [] if unavailable else cloud_models(offer)
            if unavailable:
                progress = {"unavailable": True}
            if unavailable or (offer and not offer["remaining_micros"]):
                # An unavailable plan or an exhausted allowance is not a paused model.
                hosted_state = "ready"
            elif not available:
                # The selected model can be absent from just this person's plan or catalogue.
                hosted_state = "off" if selection == "off" else "down"
            else:
                hosted_state = "ready" if any(m["available"] for m in available) else "down"
        else:
            hosted_state = "off" if selection == "off" else model_state()
            available = models_web.public_routes([
                row for row in selector.public(hosted_state=hosted_state)
                if row["id"] not in models_web.EXPLICIT_KEYS
                or (offer and offer["remaining_micros"] and row["id"] in offer["rates"])
            ])
        # A separately published partner can be picked explicitly even when Bird's
        # own two upstreams are selected automatically. Never change that default.
        catalogue = offer
        if tracking and hosted_cache and not local and not cloud_mode() and not catalogue:
            catalogue = app.state.monthly_offer(request)
        partners = [] if pending else partner_routes(catalogue)
        if partners:
            if not selector.choice:
                available = [row for row in available if row["default"]]
            available.extend(partners)
            if hosted_state in ("off", "down"):
                hosted_state = "ready"
        # A cold worker can serve a working local route while the owner choice
        # loads. Its paused fallback alone cannot establish a global outage.
        if initial_lookup and not pending and hosted_state == "down" and not any(m["available"] for m in available):
            pending, hosted_state, available = True, initial_lookup, []
        # A paused primary is still the selected model. During startup name the
        # model whose waiting indicator is shown, even if a fallback is enabled.
        starting = selector.extra_starting() if hosted_state == "waking" and not local else None
        active = starting or next((m["id"] for m in available if m.get("default")), None)
        active_label = next((m["label"] for m in available if m["id"] == active and active != models_web.DEFAULT), None)
        if not local and s.energy_method == "tokens" and available and hosted_cache:
            model_energy.describe(available, app.state.energy_profiles.snapshot())
        quota = quota_public(request)
        generation = image_capability(request, quota)
        return {
            **({"bird_local": local.public(paired)} if local else {}),
            # what the model server can hold: the Mode Réflexion levels it allows (birds/harness/capacity.py)
            **({"local_model": cap.public()} if cap is not None and paired else {}),
            # the hosted page may look for a Bird local on this machine (its default port); None: not offered
            # Bird local, offered to all, or in closed beta to the allowed only (birds/web/local_beta.py)
            "local_bird": beta.public(request) if s.local_bird_port and not local else None,
            # the deployed front-end version (birds/web/assets.py): an open page older than it reloads (update.js)
            "version": assets.version(),
            "session_panel": session_web.mode(),  # the Session panel is offered: "0" | "owner" | "1"
            "model_label": active_label or s.model_label,
            "model_state": hosted_state,
            **({"model_selection_pending": True} if pending else {}),
            # when the current start of the hosted model was first seen (Unix s): the waiting sheet's bar counts from it
            "waking_since": waking_at() if hosted_state == "waking" else None,
            # the selector's models (birds/harness/models.py): id, label, FR/EN line, available or why not
            "models": available,
            **({"cloud_usage": progress} if progress else {}),
            **({"monthly_tracking": True} if tracking and hosted_cache and not local and not cloud_mode()
               and accounts.enabled else {}),
            # False: the priority system picks the model (models.PRIORITY), the page shows no selector
            "model_choice": bool(selector.choice or selector.local or partners),
            **({"catalog_version": catalogue["version"]} if partners else {}),
            # Keep the owner switch distinct from an explicit pause reported by the host.
            "models_off": hosted_state == "off",
            "models_paused": models_paused(hosted_state, available),
            "image_generation": generation,
            "tools": [name for name in shown.tools if name != "generate_image" or generation["enabled"]],
            "tools_info": tools_info(s, shown, image_enabled=generation["enabled"]),
            "energy": {
                "method": s.energy_method,
                "tokens": {
                    "wh_per_1k_out": s.wh_per_1k_out,
                    "wh_per_1k_in": s.wh_per_1k_in,
                    "wh_per_1k_out_range": s.energy_config["wh_per_1k_out_range"],
                    "wh_per_1k_in_range": s.energy_config["wh_per_1k_in_range"],
                    "serving_overhead": s.energy_config["serving_overhead"],
                    "sources": [dict(x) for x in ENERGY_SOURCES],
                },
                "gpu_watts": s.gpu_watts,
                "gpu_label": s.gpu_label,
                "gpu_source": s.gpu_source,
                "pue": s.pue,
                "calibrated": s.wh_per_1k_tokens is not None,
                "calibration_source": s.calibration_source,
                "measured": bool(s.measure_gpu or s.local_llm is not None),
            },
            "compare": {
                "active_params_b": s.active_params_b,
                "classes": [{"fr": fr, "en": en, "active_params_b": b} for fr, en, b in s.compare_classes],
                "reference": s.reference,
            },
            "thinking_default": True,
            "reflexion_default": "auto",
            "default_mode": default_mode(),
            "modes": {"demo": True, "server": server is not None, "user": bool(s.allow_user_endpoint)},
            "demo_model": demo.model,
            "access_required": bool(s.access_code),
            "api": {"enabled": bool(s.api_enabled and s.api_key_pepper)},  # the Bird API (docs/API.md), no counts
            "ads": app.state.ads.public(),  # Bird Ads (docs/ADS.md): the page's own caps, or None (never asks)
            # the day's quota of a visitor without an account (caps, what is left, the reset), or None: no quota
            "quota": quota,
            # free accounts are offered (the soft sign-up wall, /api/auth/*): the page asks /api/auth/me
            "accounts": accounts.enabled,
            # « Votre ton » and « Pourquoi ? » for everyone (True); "owner": only for the accounts /api/auth/me names
            "personalize": s.personalize_mode == "1",
            # the synced workspace and the memory offered on this deployment (docs/SYNC.md); never on Bird local
            "workspace": app.state.workspace.deploy() if hasattr(app.state, "workspace") and
            getattr(app.state, "bird_local", None) is None else {"sync": False, "memory": False},
            # « Lien de partage » offered on this deployment (the person's own right: GET /api/share/state)
            "share": bool(getattr(app.state, "share", None) and app.state.share.deploy(app)),
            "auth": {**sso.public(), "dev_password": True} if accounts.dev_local(request) else sso.public(),
            "images": bool(getattr(shown, "images", False)),
            "site_url": "/a-propos/" if (SITE_DIR / "index.html").is_file() else None,
            "images_modes": {
                "demo": bool(getattr(demo, "images", False)),
                "server": bool(getattr(server, "images", False)) if server is not None else False,
                "user": bool(s.allow_user_endpoint),  # confirmed per endpoint by "Tester la connexion"
            },
            "image_limits": {"min_pixels": IMAGE_MIN_PIXELS, "min_side": IMAGE_MIN_SIDE, "max_side": 1568, "max": 3},
            # the extensions accepted as attachments because Bird's remote computer can open them ([] without it)
            "computer_files": [e.lstrip(".") for e in COMPUTER_FILES] if s.runner_url and s.runner_token else [],
            "history_tokens": s.history_tokens,
            "history_msg_tokens": s.history_msg_tokens,
            "cache_isolation": "salted" if s.cache_isolation else "off",
            "signing": s.signing,
            "grid_intensity_g_per_kwh": s.grid_intensity,
            "equivalent": s.equivalent,
            "limits": {
                "max_messages": s.max_messages,
                "max_message_chars": s.max_message_chars,
                "max_attachments": s.max_attachments,
                "max_attachment_chars": s.max_attachment_chars,
                "max_binary_chars": s.max_binary_chars,
                "max_upload_bytes": chat_upload.MAX_UPLOAD_BYTES if app.state.engine["store"] is not None else 0,
                "max_seconds": s.max_seconds,
                "rate_per_minute": s.rate_limit,
            },
        }

    probe_limiter = RateLimiter(3 if s.rate_limit > 0 else 0)  # the hosted model's probe: 3 a minute per network

    @app.post("/api/endpoint/test")
    def endpoint_test(body: TestBody, request: Request) -> dict:
        guard_request(request)
        mode = (request.headers.get("x-bird-mode") or "").strip().lower() or default_mode()
        if mode == "demo":
            return {"ok": True, "status": "demo", "message": ep.explain("demo", body.lang)}
        try:
            mode = resolve_mode(request)
        except ApiError as e:
            if e.detail["code"] in ("disabled", "not_configured"):
                return {"ok": False, "status": e.detail["code"], "message": ep.explain(e.detail["code"], body.lang)}
            raise
        if mode == "server":
            llm = getattr(server, "llm", None)
            if not getattr(app.state, "bird_local", None):
                selection = selector.selection()
                if selection == "off":
                    return {"ok": False, "status": "models_disabled", "message": ep.explain("models_disabled", body.lang)}
                if selection != "ready":
                    return {"ok": False, "status": "endpoint_down", "message": ep.explain("maintenance", body.lang)}
                if selector.factory_ready():
                    # The public connectivity check may not consume provider credits or wake another endpoint.
                    return {"ok": True, "status": "configured", "message": (
                        "Bird35B configured. No message was sent." if body.lang == "en" else
                        "Bird35B configuré. Aucun message envoyé.")}
                if not selector.on(models_web.DEFAULT):
                    # With only a manual route or a cooling external provider, no backend may be probed.
                    current = selector.current()
                    if current is None:
                        return {"ok": False, "status": "endpoint_down", "message": ep.explain("maintenance", body.lang)}
                    llm = getattr(current, "llm", None)
            if not hasattr(llm, "probe"):
                return {"ok": True, "status": "ok", "message": ep.explain("ok", body.lang)}
            if not probe_limiter.allow(client_ip(request)):  # a model call outside every daily quota (audit 4)
                raise ApiError(429, "rate_limited", "too many requests, wait a minute")
            return ep.probe(llm, body.lang)
        try:
            llm, _, _ = user_client(request, 20.0)
        except ApiError as e:
            return {"ok": False, "status": e.detail["code"], "message": ep.explain(e.detail["code"], body.lang)}
        return ep.probe(llm, body.lang)

    def check_access(request: Request) -> None:
        if s.access_code:
            given = request.headers.get("x-bird-access") or ""
            if not hmac.compare_digest(given.encode("utf-8"), s.access_code.encode("utf-8")):
                raise ApiError(401, "access_code", "a valid access code is required")

    @app.post("/api/agent/steer")
    def agent_steer(body: SteerBody, request: Request) -> dict:
        """« Envoyer maintenant à l'agent »: the person's message for a code work loop at work in this process, read
        at its next step. Not here (another instance, or between two segments): ``delivered`` is false and the
        browser sends it with the next segment."""
        guard_request(request)
        from birds.canvas import work as workmod

        policy_guard(request, body.text.strip(), "steer")  # the person's words, outside a turn: screened here
        delivered = workmod.STEER.deliver(body.run, {"id": body.id, "text": body.text.strip()})
        return {"ok": True, "delivered": delivered, "id": body.id}

    @app.post("/api/agent/note")
    def agent_note(body: AgentNoteBody, request: Request) -> dict:
        """« Ajouter une consigne »: a typed instruction for a team at work in this process. Not here (another
        instance, or between two slices): ``delivered`` is false and the browser sends it with the next slice."""
        guard_request(request)
        from birds.harness import crew_plan

        note = crew_plan.parse_note(body.kind, body.value, body.id)
        if note is None:
            raise ApiError(422, "note_invalid", "this instruction is not valid for its kind")
        if note.kind in ("add_section", "focus"):  # free text (the other kinds are a site, an audience, a length)
            policy_guard(request, note.value, "note")
        return {"ok": True, "delivered": crew_plan.REGISTRY.deliver(body.run, note), "id": note.id,
                "kind": note.kind, "value": note.value}  # fmt: skip

    @app.post("/api/title")
    def title(body: TitleBody, request: Request) -> dict:
        """The conversation's title after its first answer: a mail's subject when there is one (from the result),
        else one short structured call to the model, checked (birds/harness/titles.py). ``title`` is "" when
        nothing usable came back: the app keeps the start of the question."""
        guard_request(request)
        from birds.harness import titles

        mode = resolve_mode(request)
        subject = titles.from_result({"subject": body.subject})
        if subject:
            return {"title": subject, "source": "result"}
        member = member_of(request) if quota_applies(mode) else None
        if quota_policy(mode, member) is not None and not title_ticket_ok(body.ticket):
            # the hosted model under the daily quota: a title only for a turn that was admitted (its ticket, once);
            # without one, no model call: the app keeps the start of the question (audit 4: unlimited calls after
            # the cap, 8,000 characters each)
            return {"title": "", "source": "none"}
        if member is not None and tracking and hosted_cache:
            allowance = app.state.monthly_offer(request)
            if not allowance or cloud_usage.exhausted(allowance):
                return {"title": "", "source": "none"}
        backend, _ = backend_for(mode, request)
        if mode == "server" and not getattr(app.state, "bird_local", None):
            if (first := selector.extra_ready()) is not None:
                if first == models_web.FACTORY:
                    return {"title": "", "source": "none"}  # never export a conversation to generate its title
                # the title by the model the conversation runs on (Bird 35B first): never a paused 4B woken for it
                backend = selector.backend(first) or backend
            elif not selector.on(models_web.DEFAULT):
                return {"title": "", "source": "none"}  # a model switched off is never woken for a title
        llm, tok = getattr(backend, "llm", None), getattr(backend, "tok", None)
        got = titles.propose(llm, tok, body.question[:TITLE_CHARS], body.answer[:TITLE_CHARS], lang=body.lang)
        return {"title": got["title"], "source": got["source"]}

    def title_ticket() -> str:
        return tokens.sign({"k": "title", "n": secrets.token_urlsafe(9)}, s.signing_secret, TITLE_TTL)

    def title_ticket_ok(ticket: str) -> bool:
        if not ticket:
            return False
        try:
            payload = tokens.verify(ticket, s.signing_secret)
        except tokens.TokenError:
            return False
        if payload.get("k") != "title":
            return False
        from birds.harness import crew_plan

        key = "title:" + tokens.digest(ticket)
        claim = crew_plan.ONCE.claim(key)
        if claim is None:
            return False
        crew_plan.ONCE.release(key, claim, True)  # used: never twice in this process
        return True

    @app.post("/api/export")
    def export(body: ExportBody, request: Request):
        """Any answer as a .docx (or .md): headings, lists and tables of its Markdown are kept. No model call."""
        guard_request(request)
        from fastapi.responses import Response

        name = sanitize_filename((body.title or "bird")[:60]).rsplit(".", 1)[0] or "bird"
        if body.format == "md":
            data, mime, ext = body.content.encode("utf-8"), "text/markdown; charset=utf-8", "md"
        else:
            import tempfile as _tmp

            from birds.harness.office import docx_from_markdown

            with _tmp.TemporaryDirectory(prefix="bird-export-") as tmp:
                path = Path(tmp) / "export.docx"
                docx_from_markdown(path, body.title or "Bird", body.content)
                data = path.read_bytes()
            mime, ext = "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
        if len(data) > s.max_inline_file_bytes:
            raise ApiError(413, "too_large", "the exported file is too large")
        return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"'})

    @app.post("/api/quota")
    def quota_adjust(body: QuotaBody, request: Request) -> JSONResponse:
        """The day's quota as the page sees it; with a ``ticket`` issued in a /api/chat stream (the refund of a turn
        that failed on the server, the mission of a team decided in « auto »), the counter is adjusted first."""
        guard_request(request)
        if (member := member_of(request)) is not None:  # a member's day is in the database: no ticket, no cookie
            return JSONResponse({"quota": quota_public(request, member), "applied": False})
        policy = quota_policy(default_mode())
        if policy is None:
            return JSONResponse({"quota": None, "applied": False})
        now = app.state.quota_clock()
        state = quota_state(request, policy, now)
        applied = bool(body.ticket) and quota_mod.apply_ticket(state, body.ticket, quota_key, now)
        headers = {"Set-Cookie": quota_cookie(request, policy, state, now)} if applied else {}
        return JSONResponse({"quota": quota_mod.public(policy, state, now), "applied": applied}, headers=headers)

    relay_limiter = RateLimiter(30)
    # webinar sign-ups from the « À propos » site (birds/web/webinar.py, docs/WEBINAR.md): 5 a minute per address
    webinar_mod.mount(app, s, same_origin=same_origin, client_ip=client_ip, api_error=ApiError, limiter=RateLimiter(5))
    # « Nous écrire » (birds/web/contact.py): stored in Supabase, e-mailed to the owner with Resend; 3 a minute per address
    contact_mod.mount(app, s, same_origin=same_origin, client_ip=client_ip, api_error=ApiError, limiter=RateLimiter(3))
    # the usage-policy incidents (birds/web/incidents.py, birds/web/policy_turn.py): the record (Supabase), the team's
    # e-mail for the severe tier (Resend, its own budget) and the keyring that seals a severe excerpt; one recorder for
    # every surface (chat, API, Microsoft 365, a running task)
    from . import incidents as incidents_mod
    from . import policy_turn

    incidents_mod.mount(app, s)
    app.state.policy_recorder = policy_turn.Recorder(app.state, quota_key)
    # the Bird API (docs/API.md): /api/v1/* by key, server to server, and the « Clés API » routes of the Settings
    from . import api_account, api_v1

    api_v1.mount(app, s, check_image=check_image, apply_carbon=apply_carbon, client_ip=client_ip)
    api_account.mount(app, s, guard_request=guard_request, api_error=ApiError, limiter=RateLimiter(5))
    relay_daily = quota_mod.DailyCounter()
    relay_search: list = []  # built once, on first use

    @app.post("/api/search/relay")
    def search_relay(body: RelayBody, request: Request) -> dict:
        """Web search only, for a Bird local with no engine of its own (birds.harness.tools.search.RelayBackend):
        the same chain as this site's turns (SearXNG, then its backups). A server call, not a page: no CORS.
        Never on a server that relays itself, rate limited per address, results reduced to title, link, extract."""
        if s.search_relay_url or s.search_default == "none":
            raise ApiError(404, "not_found", "no search relay here")
        if not relay_limiter.allow(client_ip(request)):
            raise ApiError(429, "rate_limited", "too many searches, wait a minute")
        if not beta.relay_ok(request.headers.get(local_beta_mod.RELAY_HEADER)):  # closed beta: a live install only
            raise ApiError(403, "beta_closed", "Bird local is in closed beta: this installation has no access")
        if s.relay_daily > 0:  # a daily cap per address, by its fingerprint of the day (never the address itself)
            now = app.state.quota_clock()
            day, ip = quota_mod.day_of(now, quota_zone), client_ip(request)
            used = relay_daily.add(day, quota_mod.fingerprint(quota_key, day, ip))
            if app.state.quota_shared is not None:  # shared between instances when a store is configured
                used = max(used, app.state.quota_shared.relay(day, ip, now, quota_zone) or 0)
            if used > s.relay_daily:
                wait = str(quota_mod.reset_in(now, quota_zone))
                raise ApiError(429, "quota_reached", "daily search limit reached", headers={"Retry-After": wait})
        if not relay_search:

            from birds.harness import Config
            from birds.harness.tools.search import make_search, shared_client

            cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, **harness_config(s))
            relay_search.append(make_search(cfg, shared_client()))
        engine = relay_search[0]
        if engine is None:
            raise ApiError(404, "not_found", "web search is off on this server")
        from birds.harness.tools import search as search_mod
        from birds.harness.tools.search_budget import RELAY_BUDGET_S, RELAY_MARGIN_S, Deadline

        # within what the client waits, minus a margin: an answer it would never read is no answer (Bird local's
        # client then opened its relay breaker and gave its Wikipedia tier no time)
        total = RELAY_BUDGET_S if body.budget is None else min(RELAY_BUDGET_S, max(1.0, body.budget - RELAY_MARGIN_S))
        try:  # (results, info) per call: two relayed searches at once never mix their « last »
            found, last = search_mod.search_with_info(engine, body.q, body.n, body.lang,
                                                      deadline=Deadline(total), recency=body.recency)  # fmt: skip
        except Exception as e:  # noqa: BLE001 - the local side falls back to Wikipedia, with the real reason
            wait = getattr(e, "retry_after", None)
            return {"results": [], "error": search_mod.code_of(e),
                    **({"retry_after": round(float(wait))} if isinstance(wait, (int, float)) else {})}  # fmt: skip
        from urllib.parse import urlsplit

        # a link with no real host (an engine's « http:///go/v1/… » redirect) is no source: dropped
        found = [x for x in found if (urlsplit(str(x.get("url") or "")).hostname or "").count(".") >= 1]
        from birds.harness import safety

        found = safety.clean_results(found)  # never an adult site, even relayed to a Bird local
        search_stats.flush_soon(store, quota_mod.day_of(time.time(), quota_zone))
        outbound_stats.flush_soon(stats_rpc(), quota_mod.day_of(time.time(), quota_zone))
        keep = [{"title": str(x.get("title") or "")[:300], "url": str(x.get("url") or "")[:2000],
                 "snippet": str(x.get("snippet") or "")[:1000],
                 **({"date": str(x["date"])[:10]} if x.get("date") else {})} for x in found[: body.n]]  # fmt: skip
        return {"results": keep, "via": last.get("backend") or "bird", "label": str(last.get("label") or "")[:40]}

    relay_quotes = quota_mod.DailyCounter()

    def relay_admit(request: Request, counter, what: str) -> None:
        """What every relay for Bird local checks: the rate per address, a live installation of the closed beta,
        the daily cap per address (by its fingerprint of the day, never the address itself)."""
        if not relay_limiter.allow(client_ip(request)):
            raise ApiError(429, "rate_limited", f"too many {what}, wait a minute")
        if not beta.relay_ok(request.headers.get(local_beta_mod.RELAY_HEADER)):  # closed beta: a live install only
            raise ApiError(403, "beta_closed", "Bird local is in closed beta: this installation has no access")
        if s.relay_daily > 0:
            now = app.state.quota_clock()
            day, ip = quota_mod.day_of(now, quota_zone), client_ip(request)
            if counter.add(day, quota_mod.fingerprint(quota_key, day, ip)) > s.relay_daily:
                wait = str(quota_mod.reset_in(now, quota_zone))
                raise ApiError(429, "quota_reached", f"daily {what} limit reached", headers={"Retry-After": wait})

    @app.post("/api/quote/relay")
    def quote_relay(body: QuoteRelayBody, request: Request) -> dict:
        """The closes of a share or an index for a Bird local without a key of its own (finance._twelve_relay): the
        licensed feed with this server's key, through its egress guard. Only an instrument of Bird's checked list,
        only the normalised series [(day, close)] and its currency, the source and licence named. Never on a
        server that relays itself or that has no key. A server call, not a page: no CORS."""
        if s.search_relay_url or not s.twelvedata_api_key:
            raise ApiError(404, "not_found", "no market data relay here")
        from birds.harness.tools.opendata import finance, markets

        inst = markets.INSTRUMENTS.get(body.key)
        if inst is None or inst.kind not in ("equity", "index", "etf"):
            raise ApiError(422, "unknown_instrument", "not an instrument of Bird's list")
        relay_admit(request, relay_quotes, "price requests")
        from birds.harness import Config, Context, guard
        from birds.harness.tools.search import shared_client

        cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, **harness_config(s))
        ctx = Context(config=cfg, http=shared_client(), lang="fr", request="")
        try:
            rows, meta = finance.twelve_series(ctx, inst, body.days, s.twelvedata_api_key)
        except (guard.ToolError, guard.Blocked) as e:
            busy = "429" in str(e)
            raise ApiError(429 if busy else 502, "rate_limited" if busy else "upstream", "no prices") from None
        outbound_stats.flush_soon(stats_rpc(), quota_mod.day_of(time.time(), quota_zone))
        src = finance.TWELVE_SRC
        return {"rows": [[d, c] for d, c in rows[-2000:]], "currency": meta.get("currency") or inst.currency,
                "source": {"label": src["label"], "url": src["url"], "license": src["license"],
                           "license_en": src["license_en"], "license_url": src["license_url"]}}  # fmt: skip

    @app.post("/api/tool")
    def run_tool(body: ToolBody, request: Request) -> dict:
        """Retry a file step that failed, without calling the model: same validation (with shape repair) and
        the same generators as the agent. Only the three file makers, which touch nothing but a temp folder."""
        guard_request(request)
        check_access(request)
        import shutil
        import tempfile as _tmp

        from birds.harness import Config, guard
        from birds.harness.config import Context
        from birds.harness.tools import TOOLS

        from .backends import inline_file, written_preview

        args, err = guard.validate_args(body.tool, body.arguments, (body.tool,))
        if err:
            return {"ok": False, "error": err}
        tmp = Path(_tmp.mkdtemp(prefix="bird-tool-"))
        try:
            ctx = Context(config=Config(workspace=tmp, audit_file=None), http=None)
            try:
                TOOLS[body.tool](args, ctx)
            except (guard.ToolError, guard.Blocked) as e:
                return {"ok": False, "error": str(e)}
            spec = _sheet_chart(body.chart) if body.tool == "make_sheet" else None
            if spec is not None and ctx.files:
                from birds.harness.office import add_xlsx_chart

                try:
                    add_xlsx_chart(tmp / ctx.files[0], spec)
                except Exception:  # noqa: BLE001 - the table alone is still the export the user asked for
                    pass
            files = [
                inline_file(tmp / rel, written_preview(body.tool, args, ctx.step_info), s.max_inline_file_bytes)
                for rel in ctx.files
            ]
            return {"ok": True, "files": files}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- data analysis hook (birds/web/data_api.py): the data card's full table and one-click analyses
    from .data_api import register as _data_routes

    _data_routes(app, guard_request, check_access, ApiError)

    # ---- computer algebra card (birds/web/algebra_api.py): an expression typed in the card, worked out again
    from .algebra_api import register as _algebra_routes

    _algebra_routes(app, guard_request, check_access, ApiError)

    # ---- knowledge bases and « Bird sur mesure » (birds/web/knowledge_api.py, docs/KNOWLEDGE.md): a document read
    # into passages (never kept), training examples proposed from passages, checked and exported
    from .knowledge_api import register as _knowledge_routes

    _knowledge_routes(app, guard_request, check_access, ApiError, lambda: side)

    # ---- everyday calculator cards (birds/web/calc_api.py): the fields of a card, computed again by the harness
    from .calc_api import register as _calc_routes

    _calc_routes(app, guard_request, check_access, ApiError)

    # ---- Bird Ads (birds/web/ads_api.py, docs/ADS.md): contextual sponsored cards, 404 unless BIRD_ADS=1
    from . import ads_api

    def _ads_mode(request: Request) -> str | None:
        try:
            return resolve_mode(request)
        except ApiError:
            return None

    ads_api.register(app, s, guard_request=guard_request, check_access=check_access, api_error=ApiError,
                     client_ip=client_ip, mode_of=_ads_mode, member_of=member_of)  # fmt: skip
    ads_api.register_admin(app, app.state.ads, app.state.admin, ApiError)

    # ---- the workbook module (birds/web/workbook_api.py): open, read, patch and export the user's own workbook
    from .workbook_api import register as _workbook_routes

    _workbook_routes(app, guard_request, check_access, ApiError)

    @app.get("/api/img")
    def web_image(request: Request):
        """A web image Bird credited in an answer, fetched by the server and re-encoded, so the browser never
        contacts a third-party host. Only URLs this server signed are served (not an open proxy)."""
        from fastapi.responses import Response

        from birds.harness import Config, guard

        same_origin(request)
        if not img_limiter.allow(client_ip(request)):
            raise ApiError(429, "rate_limited", "too many requests, wait a minute")
        q = request.query_params
        u, e, sig = q.get("u") or "", q.get("e") or "", q.get("s") or ""
        if (
            not u
            or len(u) > 2048
            or not re.fullmatch(r"https?://\S+", u)
            or not re.fullmatch(r"\d{1,12}", e)
            or not re.fullmatch(r"[0-9a-f]{32}", sig)
        ):
            raise ApiError(400, "bad_request", "missing or invalid image parameters")
        try:
            tokens.check_image_sig(u, e, sig, s.signing_secret)
        except tokens.TokenError as err:
            if str(err) == "expired":
                raise ApiError(410, "expired", "this image link has expired") from None
            raise ApiError(403, "bad_signature", "this image link was not issued here") from None
        host = (urlsplit(u).hostname or "?").lower()
        headers = {
            "Cache-Control": "public, max-age=3600, s-maxage=86400",
            "Content-Disposition": 'inline; filename="image.webp"',
        }
        cached = img_cache.get(u)
        if cached is not None:
            return Response(cached, media_type="image/webp", headers=headers)
        status, size = 200, 0
        try:
            cfg = Config(workspace=Path("."), audit_file=None, pin_dns=s.pin_dns)
            client = app.state.image_client()
            try:
                ctype, raw = guard.fetch_image(client, cfg, u, max_bytes=IMG_MAX_BYTES, timeout=8.0)
            finally:
                client.close()
            size = len(raw)
            data = reencode_image(ctype, raw)
        except guard.Blocked:
            status = 403
            raise ApiError(403, "blocked", "this address is not allowed") from None
        except guard.FetchError as err:
            status, code = {"image_type": (415, "image_type"), "too_large": (413, "too_large")}.get(
                err.code, (502, "upstream")
            )
            raise ApiError(status, code, "the image could not be fetched") from None
        except ApiError as err:
            status = err.status_code
            raise
        finally:
            print(json.dumps({"event": "img", "host": host, "status": status, "bytes": size}), flush=True)
        img_cache.put(u, data)
        return Response(data, media_type="image/webp", headers=headers)

    # Bird AI Studio: agents, skills, MCP servers (birds/web/studio/api.py, docs/STUDIO.md)
    from .studio import api as studio_api

    def studio_quota(request: Request, backend) -> dict:
        """As in chat, check access before drafting. Charge only a successful model draft to a monthly plan."""
        mode = default_mode()
        member = member_of(request) if quota_applies(mode) else None
        monthly = app.state.monthly_offer(request) if member is not None else None
        cloud_usage.require_balance(monthly, ApiError)
        qp = quota_policy(mode, member)
        if qp is None:
            return {}
        now = app.state.quota_clock()
        if member is not None:
            route_key = getattr(backend, "model_key", None) or models_web.DEFAULT
            got, charged, _ = account_admission(member, qp, now, monthly, route_key, 1, 0)
            if got is None:
                if accounts.requires_plan or monthly:
                    raise ApiError(503, "plan_unavailable", "could not verify plan access")
                return {}
            state, scope = got
            if scope is not None:
                raise quota_refuse(qp, state, scope, now)
            if state.monthly and state.plan and state.plan.id != monthly["plan_id"]:
                raise ApiError(409, "cloud_price_changed", "The account plan changed. Refresh the model list.")
            if state.plan and not state.plan.access.studio:
                if charged:
                    accounts.adjust(member, -charged, 0, now)
                raise ApiError(403, "plan_restricted", "Studio is disabled for this plan", feature="studio")
            if state.monthly:
                meter = cloud_usage.ChatMeter(member.id, route_key)

                def record(usage):
                    meter.observe({"type": "usage", "tokens_kind": "counted", **usage})
                    meter.finish(stats_rpc(), True)

                return {"_record": record}
            return {**quota_mod.headers(qp, state, now), "_undo": lambda: accounts.adjust(member, -1, 0, now)}
        state = quota_state(request, qp, now)
        if state.plan and not state.plan.access.studio:
            raise ApiError(403, "plan_restricted", "Studio is disabled for this plan", feature="studio")
        held = quota_mod.hold(qp, state)  # a visitor's draft: the hold, kept as its cost
        scope = quota_mod.refusal(qp, state, 1, 0, held)
        if scope is not None:
            raise quota_refuse(qp, state, scope, now)
        shared, ip = app.state.quota_shared, client_ip(request)
        counts = shared.charge(state, ip, 1, 0, now, qp.tz, held) if shared else None
        scope = quota_mod.store_refusal(qp, counts, 1, 0, held) if counts is not None else None
        if scope is not None:
            shared.adjust(state, ip, -1, 0, now, qp.tz, -held)
            quota_mod.realign(state, {"t": counts["t"] - 1, "ta": counts["ta"], "i": 0, "ia": 0,
                                      "c": counts.get("c", 0) - held})
            raise quota_refuse(qp, state, scope, now, quota_cookie(request, qp, state, now))
        state.m, state.c = state.m + 1, state.c + held
        if counts is not None:
            quota_mod.realign(state, counts)

        def undo() -> None:  # the cookie is not sent on a failure: the store comes back to it
            if counts is not None:
                shared.adjust(state, ip, -1, 0, now, qp.tz, -held)

        return {"Set-Cookie": quota_cookie(request, qp, state, now), **quota_mod.headers(qp, state, now), "_undo": undo}

    studio_cfg = studio_api.register(app, s, guard_request, RateLimiter(studio_api.connects_per_minute()), client_ip,
                                     getattr(server or demo, "tools", None), backend=side or demo,
                                     quota_gate=studio_quota)  # fmt: skip
    # the chat's MCP connectors (docs/MCP.md): add from a card or Réglages › Connecteurs, their tools in the turns
    from .studio import chat_connectors as connectors_api

    connectors_cfg = connectors_api.register(app, s, guard_request, RateLimiter(studio_api.connects_per_minute()),
                                             client_ip, studio_cfg)  # fmt: skip

    def turn_memo(body: ChatBody, request: Request, member, resume, agent_plan, agent_slice, studio_in, canvas_in):
        """The memo's view of a hosted turn (birds/harness/answer_cache.py), and the repeat counters of a first
        question (birds/web/repeat_stats.py): the person only as the day's HMAC fingerprint, the text only as an
        HMAC of the day. Returns the memo's Turn (None when the memo is off)."""
        now = time.time()
        day = quota_mod.day_of(now, quota_zone)
        if member is not None:
            ident = str(getattr(member, "id", "") or getattr(member, "user_id", "") or "")
            requester = hmac.new(quota_key, f"acct|{day}|{ident}".encode(), hashlib.sha256).hexdigest()[:16]
        else:
            requester = quota_mod.fingerprint(quota_key, day, client_ip(request))
        first = sum(1 for m in body.messages if m.role == "user") == 1 and resume is None
        eligible, why = answer_cache.eligibility(
            hosted=True, first=first, attachments=len(body.attachments), images=len(body.images),
            canvas=canvas_in is not None or body.canvas is not None or body.repo is not None,
            # a « Refaire autrement » version: never shared; « Projets »: the person's own words too
            personal=body.personal is not None or body.redo is not None or body.project is not None
            or body.knowledge is not None,
            home=body.home is not None, agent=body.agent, plan=agent_plan is not None or agent_slice is not None,
            resume=resume is not None, studio=studio_in is not None, temporary=body.temporary, fresh=body.fresh,
            confirm=bool(body.approved or body.denied),
        )  # fmt: skip
        # a temporary chat leaves nothing behind, not even a counter of the day
        if first and not body.fresh and body.temporary is not True:
            repeat_stats.observe_question(body.messages[-1].content, body.lang, requester, eligible, now)
        if not isinstance(getattr(server, "llm", None), answer_cache.Memo):
            return None
        # with the day in it: the counters of one day cannot be linked to the next (like repeat_stats' salt)
        topic = hmac.new(quota_key, f"memo|{day}|{body.lang}|{repeat_stats.normalize(body.messages[-1].content)}"
                         .encode(), hashlib.sha256).hexdigest()[:32]  # fmt: skip
        return answer_cache.Turn(eligible=eligible, why=why, requester=requester, writable=body.temporary is False,
                                 fresh=body.fresh, first=first, day=day, topic=topic)  # fmt: skip
    # the synced workspace and the memory (birds/web/workspace, docs/SYNC.md): off unless BIRD_SYNC / BIRD_MEMORY
    from .workspace import api as workspace_api

    workspace_api.register(
        app, workspace_api.config_from(s, store=getattr(app.state, "workspace_store", None),
                                       backend=side, enabled=accounts.enabled),
        same_origin=same_origin, api_error=ApiError,
    )  # fmt: skip
    # « Lien de partage » (birds/web/share.py, docs/SHARE.md): off unless BIRD_SHARE, never on Bird local's own page
    from . import share as share_mod

    share_mod.register(app, share_mod.config_from(s, store=getattr(app.state, "share_store", None),
                                                  enabled=accounts.enabled),
                       same_origin=same_origin, client_ip=client_ip)  # fmt: skip

    @app.post("/api/chat")
    async def chat(body: ChatBody, request: Request) -> StreamingResponse:
        guard_request(request, chat_message=True)
        # Also cap active streams per network. This is separate from the daily quota.
        slot = chat_streams.acquire(client_ip(request))
        if slot is None:
            raise ApiError(429, "concurrency_limit", "too many answers running at once, wait a moment",
                           headers={"Retry-After": "5"})  # fmt: skip
        try:
            return await chat_turn(body, request, slot)
        except BaseException:
            chat_streams.release(client_ip(request), slot)  # refused before its stream: the slot is free at once
            raise

    async def chat_turn(body: ChatBody, request: Request, slot: int) -> StreamingResponse:
        admitted = time.monotonic()
        search_stats.flush_soon(store, quota_mod.day_of(time.time(), quota_zone))  # the last turns' search counters
        outbound_stats.flush_soon(stats_rpc(), quota_mod.day_of(time.time(), quota_zone))  # services called
        repeat_stats.flush_soon(store)  # the repeat counters of the last turns (HMACs only)
        mode = resolve_mode(request)
        if mode == "server" and getattr(app.state, "bird_local", None) is None:
            # The first switch read can block for seconds. Refuse before consuming any quota or resume token.
            selection = await asyncio.to_thread(selector.selection)
            if selection == "off":
                raise ApiError(503, "models_disabled", ep.explain("models_disabled", "en"))
            if selection != "ready":
                raise ApiError(503, "endpoint_down", ep.explain("maintenance", "en"))
        if body.messages[-1].role != "user":
            raise ApiError(422, "invalid_request", "the last message must come from the user")
        from birds.harness.history import BRIEF_MAX_CHARS, project_brief

        earlier = ("", "")
        extra = user_sent_extra(s)
        if len(body.messages) > s.max_messages or sum(len(m.content) for m in body.messages) > s.max_request_chars:
            # The model's own window only sees the retained tail. Before that cut, extract a bounded
            # project brief from submitted user turns only, never fetch anything the client omitted.
            tail = keep_tail(body.messages, s.max_messages, s.max_request_chars)
            cut = len(body.messages) - len(tail)
            # Read a contiguous prefix or omit the hint. Sampling only the two ends could
            # resurrect a project the user explicitly dropped in the middle of the thread.
            if 2 <= cut <= 512 and len(tail) >= 3:
                asks = [
                    m.content if len(m.content) <= s.max_message_chars + extra else ""
                    for m in body.messages[:cut] if m.role == "user"
                ]
                if asks and all(asks):
                    earlier = await asyncio.to_thread(project_brief, asks)
                del asks
            body.messages = tail
        # earlier user turns come back as the exact text the model received (image transcriptions and attachment
        # notes included), so they may exceed the raw limit by USER_SENT_EXTRA, derived from the code's own caps
        if any(len(m.content) > s.max_message_chars + (extra if m.role == "user" else 0) for m in body.messages):
            raise ApiError(413, "message_too_long", f"a message is longer than {s.max_message_chars} characters")
        if (body.images or body.attachments) and len(body.messages[-1].content) > s.max_message_chars:
            raise ApiError(413, "message_too_long", f"a message is longer than {s.max_message_chars} characters")
        if len(body.attachments) > s.max_attachments:
            raise ApiError(413, "too_many_attachments", f"at most {s.max_attachments} attached documents")
        texts = [a for a in body.attachments if a.encoding == "text"]
        binaries = [a for a in body.attachments if a.encoding == "base64"]
        if any(len(a.content) > s.max_attachment_chars for a in texts):
            raise ApiError(
                413, "attachment_too_long", f"an attached document is longer than {s.max_attachment_chars} characters"
            )
        for a in binaries:
            # with Bird's remote computer, the files only it can open too (an archive, a database, an old Office file)
            if not a.name.lower().endswith(BINARY_ATTACHMENTS + (COMPUTER_FILES if s.runner_url and s.runner_token else ())):
                raise ApiError(415, "attachment_type", "only PDF, DOCX, XLS, XLSX, XLSM and PPTX files are sent as binary")
            if not re.fullmatch(r"[A-Za-z0-9+/=]*", a.content):
                raise ApiError(422, "attachment_invalid", "an attached file is not valid base64")
        from . import made as made_mod

        # the files Bird delivered earlier and the open deliverable's pictures: within the same budget as the
        # attachments (one request body), names and types checked, anything invalid left out (never a failed turn)
        made_in = made_mod.clean(body.made, sanitize_filename)
        canvas_media = {k: v for k, v in body.canvas_media.items()
                        if re.fullmatch(r"[a-z]{1,2}\d{1,4}", k) and re.fullmatch(r"[A-Za-z0-9+/=]{1,700000}", v)}
        sent_back = sum(len(m["content"]) for m in made_in) + sum(len(v) for v in canvas_media.values())
        if sum(len(a.content) for a in binaries) + sum(len(i.url) for i in body.images) + sent_back > s.max_binary_chars:
            raise ApiError(413, "attachment_too_long", "the attached files and images are too large together")
        total = sum(len(m.content) for m in body.messages) + sum(len(a.content) for a in texts)
        total += sum(len(k) + len(v) for a in body.attachments for k, v in (a.ocr or {}).items())
        total += len(body.personal.about) + len(body.personal.style) if body.personal else 0
        total += len(body.project.instructions) if body.project else 0
        total += body.knowledge.chars() if body.knowledge else 0
        if total > s.max_request_chars:
            raise ApiError(413, "request_too_large", "the conversation is too long: start a new one")
        if earlier[0] and total + BRIEF_MAX_CHARS > s.max_request_chars:
            earlier = ("", "")  # the actual request and its attachments always have priority
        if body.approved and body.denied:
            raise ApiError(422, "invalid_request", "approve or deny, not both")

        # A POST (including a signed continuation) may start new work. Check
        # the current account before opening connectors, selecting a provider,
        # claiming a one-use token or charging the day. GET resume only replays.
        hosted = mode == "server" and hosted_cache and quota_applies(mode)
        monthly = await asyncio.to_thread(app.state.monthly_offer, request) if tracking and hosted else None
        cloud_usage.require_balance(monthly, ApiError)

        studio_in = None
        if body.studio is not None:  # a Studio agent answers alone (its tools, no team): a message, never a mission
            studio_in = await studio_api.resolve_chat(request, body.studio, studio_cfg)
            body.agent = "off"
            # the agent's own reasoning level, from its validated payload: the Studio's « Tester » and the chat run
            # the same turn whatever the page sent (audit 11/12/2026: the chat added the level, the Tester did not)
            body.reflexion = studio_in["payload"]["agent"]["reflexion"]
        connectors_in = None  # a Studio agent answers with its own tools only; Bird with the person's connectors
        if body.connectors is not None and studio_in is None:
            connectors_in = await connectors_api.resolve_chat(request, body.connectors, connectors_cfg)
        canvas_in = None
        if body.canvas is not None:
            from . import canvas_web

            if len(json.dumps(body.canvas, ensure_ascii=False)) > canvas_web.MAX_DOC_CHARS:
                raise ApiError(413, "canvas_too_large", "the document open in the canvas is too large")
            canvas_in = canvas_web.canvas_in(body.canvas)  # invalid: the turn runs without it
            if isinstance(canvas_in, dict) and canvas_in.get("project"):  # another person's code project: not here
                from . import codegit_web

                canvas_in = await asyncio.to_thread(codegit_web.vet_canvas, canvas_in, request)
        repo_in = None
        if body.repo is not None:  # « Connecter un dépôt »: the conversation's repository, if it opens for this person
            from . import codegit_web

            repo_in = await asyncio.to_thread(codegit_web.turn_repo, body.repo, request, body.lang)
        images = [{"name": sanitize_filename(i.name), "url": check_image(i.url)} for i in body.images]
        # Only the small references count towards the HTTP transport. Reconstitute before
        # hashing the turn or charging for it, so retries bind to the same original bytes.
        if any(a.upload_id is not None for a in body.attachments):
            await chat_upload.resolve(request, body.attachments, ApiError)
        messages = [m.model_dump(exclude_none=True) for m in body.messages]
        attachments = [
            {
                "name": sanitize_filename(a.name),
                "content": a.content,
                "encoding": a.encoding,
                **({"ocr": a.ocr} if a.ocr and a.encoding == "base64" else {}),
                **({"fresh": a.fresh} if a.fresh is not None else {}),
                **({"patches": a.patches} if a.patches else {}),
                **({"selection": a.selection.model_dump(exclude_none=True)} if a.selection else {}),
            }
            for a in body.attachments
        ]
        # off the event loop: a visitor's endpoint is resolved (DNS, guard.check_url) before it is bound, and one
        # slow resolution must never freeze /api/health or another visitor's turn (audit 4)
        backend, binding = await asyncio.to_thread(backend_for, mode, request)
        # the hosted model of this turn (birds/web/models_web.py): the selector's choice, checked; a confirmation or
        # a long task goes on with the model that started it (its token's binding)
        model_key, model_notice = models_web.DEFAULT, None
        displayed = request.headers.get("x-bird-displayed-model")
        partner = (body.model or "").startswith("ext-")
        explicit = partner or body.model in models_web.EXPLICIT_KEYS
        if ((explicit or displayed in models_web.EXPLICIT_KEYS or (displayed or "").startswith("ext-"))
                and (displayed != body.model or mode != "server")):
            raise ApiError(409, "factory_notice_required", "Select an available hosted model.")
        managed = mode == "server" and cloud_mode()
        offer = None
        if mode == "server":
            selector.local = getattr(app.state, "bird_local", None) is not None
            if managed or explicit:
                resolve = app.state.monthly_offer if partner else app.state.cloud_offer
                offer = await asyncio.to_thread(resolve, request)
            if partner:
                model_key = body.model
            elif managed:
                model_key = body.model
                if not explicit:
                    if model_key and model_key not in cloud_names:
                        raise ApiError(409, "cloud_price_changed", "Check the models included in your plan.")
                    # Enforce the same provider as the picker. Never let a stale tab choose the
                    # reserve route, or silently send its attachments to a newly enabled provider.
                    routed = next((r["id"] for r in cloud_models(offer)
                                   if r["id"] in cloud_names and r["available"]), None)
                    if routed is None or (model_key and model_key != routed):
                        raise ApiError(409, "factory_notice_required", "Refresh the selected model.")
                    model_key = routed
            else:
                model_key, model_notice = selector.choose(body.model)
            selected = model_key
            states = [t for t in ((body.approved or body.denied or [None])[0], body.agent_slice,
                                  body.agent_plan.token if body.agent_plan is not None else None) if t]  # fmt: skip
            if states and not partner:
                model_key = selector.bound(states[0], s.signing_secret, model_key, lambda b: binding_of(b))
            if managed or explicit or model_key in models_web.EXPLICIT_KEYS:
                if (selected != model_key or selector.local or model_notice
                        or (model_key in models_web.EXPLICIT_KEYS and not explicit)):
                    raise ApiError(409, "factory_notice_required", "Select an available hosted model.")
                # Anonymous visitors retain only their existing, separately capped Factory trial.
                visitor = model_key == models_web.FACTORY and not await asyncio.to_thread(member_of, request)
                if not visitor and (not offer or not offer["remaining_micros"]
                                    or cloud_usage.rate_id(model_key) not in offer["rates"]
                                    or (offer.get("version") is not None and
                                        request.headers.get("x-bird-price-version") != str(offer["version"]))):
                    raise ApiError(409, "cloud_price_changed", "Check your monthly usage and model selection.")
                if partner:
                    rate = offer["rates"][model_key]
                    try:
                        backend = await asyncio.to_thread(catalogue_backend.build, rate, s, harness_config, fetch_client)
                    except ValueError:
                        raise ApiError(409, "cloud_price_changed", "Check the selected model.") from None
                    # A confirmation is valid only for the same provider, model and price revision.
                    binding = "catalogue:" + tokens.digest([model_key, rate["provider"], rate["remote_model"],
                                                            offer["version"]])[:24]
                else:
                    backend = selector.for_turn(model_key, allow_fallback=False)
                if backend is None:
                    raise ApiError(409, "factory_notice_required", "Select an available hosted model.")
                if body.images and not getattr(backend, "images", False):
                    raise ApiError(422, "invalid_request", "Select an image-capable model.")
            if not partner and not selector.on(model_key):
                # A switch during the request is evidence about one route only.
                raise ApiError(503, "endpoint_down", ep.explain("maintenance", "en"))
            if model_key == models_web.FACTORY:
                # The request carries the displayed route, never an assertion of consent. Older
                # clients used the name of the banner for this header.
                displayed = request.headers.get("x-bird-displayed-model", request.headers.get("x-bird-factory-notice"))
                if displayed != model_key:
                    # A stale tab may still show an internal model. Refresh the label before any
                    # transfer, quota debit or consumption of a single-use resume token.
                    raise ApiError(409, "factory_notice_required", "Review the backup provider before sending.")
            if not partner and model_key != models_web.DEFAULT:
                binding = binding_of(selector.backend(model_key))
        # The production monthly tracker also serves automatic Bird routes without
        # the legacy managed picker. Admit the exact route before charging either way.
        bird_turn = hosted and tracking and not explicit and model_key in models_web.BIRD_ROUTES
        if bird_turn and not managed:
            backend = selector.for_turn(model_key, allow_fallback=False)
            if backend is None:
                raise ApiError(409, "factory_notice_required", "Refresh the selected model.")
        conv = tokens.digest(
            {
                "m": [{k: m.get(k) for k in ("role", "content", "memo", "interrupted")} for m in messages],
                **({"earlier": earlier} if earlier[0] else {}),
                "a": [[a["name"], tokens.digest(a["content"])] for a in attachments],
                "cid": body.conversation_id,
                "lang": pin_lang(body.conv_lang, messages, body.lang, body.conv_lang_src),  # decided, not the UI's
            }
        )
        resume, decision = None, None
        if body.approved or body.denied:
            try:
                resume = tokens.verify((body.approved or body.denied)[0], s.signing_secret)
            except tokens.TokenError as e:
                raise ApiError(400, "confirm_invalid", f"this confirmation cannot be used: {e}") from None
            if resume.get("conv") != conv or resume.get("bind") != binding:
                raise ApiError(400, "confirm_invalid", "this confirmation belongs to another conversation or model")
            decision = bool(body.approved)
        agent_plan = agent_slice = None
        try:  # the plan card's « Lancer » and the next slice of a long task carry state signed by this server
            if body.agent_plan is not None:
                agent_plan = {"payload": tokens.verify(body.agent_plan.token, s.signing_secret),
                              "edits": body.agent_plan.edits.model_dump(exclude_none=True)}  # fmt: skip
                if agent_plan["payload"].get("k") != "crew_plan":
                    raise tokens.TokenError("not a plan")
            if body.agent_slice:
                agent_slice = tokens.verify(body.agent_slice, s.signing_secret)
                if agent_slice.get("k") != "crew_slice":
                    raise tokens.TokenError("not a slice")
        except tokens.TokenError as e:
            raise ApiError(400, "agent_state_invalid", f"this agent state cannot be used: {e}") from None
        for got in (agent_plan and agent_plan["payload"], agent_slice):
            if got is not None and (got.get("conv") != conv or got.get("bind") != binding):
                raise ApiError(400, "agent_state_invalid", "this agent state belongs to another conversation or model")
        once = ticket = None  # a signed agent state runs once at a time, and not again once its run ended normally
        if agent_slice is not None:
            once = f"slice:{agent_slice.get('run')}:{agent_slice.get('slice')}"
        elif agent_plan is not None:
            once = "plan:" + tokens.digest(body.agent_plan.token)
        elif resume is not None and resume.get("k") == "work":
            # the work loop's state (a confirmed command, a segment's « continue »): its counters and budgets travel
            # in it, so the same token run twice would start them again; one run per token, as for a slice
            once = "work:" + tokens.digest((body.approved or body.denied)[0])
        if once is not None:
            from birds.harness import crew_plan

            ticket = crew_plan.ONCE.claim(once)
            if ticket is None:
                raise ApiError(409, "agent_state_used", "this agent step is already running or done")

        def release(finished: bool) -> None:
            if once is not None:  # cut or failed: the same state can be used again (« Reprendre »)
                from birds.harness import crew_plan

                crew_plan.ONCE.release(once, ticket, finished)

        # the daily quota (visitors without an account, hosted model): after every validation and after the claim of
        # an agent step (409), so a refused request costs nothing; debited at admission, because the stream's headers
        # leave before the model answers
        member = await asyncio.to_thread(member_of, request) if quota_applies(mode) else None
        qp = await asyncio.to_thread(quota_policy, mode, member)
        q_state, q_m, q_a, q_headers, agent_capped, q_next = None, 0, 0, {}, False, False
        q_c = 0  # micro-credits a visitor's turn holds at admission, settled at its measured cost
        # [hold not settled yet, hold recorded in the shared store]: the page is told the balance without a hold
        # still pending (a first message must not read « 50 % left »), and a hold the store never recorded is never
        # taken back out of it
        q_hold = [0, True]

        def q_view():
            """The visitor's day as the page reads it: without the hold of the turn that is still running."""
            return _replace_dc(q_state, c=max(0, q_state.c - q_hold[0])) if q_hold[0] else q_state

        route_key = (getattr(backend, "model_key", None) or model_key) if model_key == models_web.DEFAULT else model_key

        async def check_access(state):
            entitlement = monthly if state.monthly else offer if partner else None
            if entitlement and state.plan is not None and state.plan.id != entitlement["plan_id"]:
                release(False)
                if member is not None and (q_m or q_a):
                    await asyncio.to_thread(accounts.adjust, member, -q_m, -q_a, q_now)
                raise ApiError(409, "cloud_price_changed", "The account plan changed. Refresh the model list.")
            if state.plan is None:
                return
            denied = state.plan.access.denied(body)
            if denied is None:
                return
            release(False)
            # The member snapshot comes from the same atomic reservation as its counters.
            # A visitor is checked before any charge, a continuation has no cost.
            if member is not None and (q_m or q_a):
                state = await asyncio.to_thread(accounts.adjust, member, -q_m, -q_a, q_now) or state
            raise ApiError(403, "plan_restricted", "this feature is disabled for this plan",
                           feature=denied, quota=quota_mod.public(qp, state, q_now))

        if qp is not None and member is not None:  # a free account: counted atomically per person, in the database
            q_now = app.state.quota_clock()
            q_next = agent_slice is not None or resume is not None
            q_m, q_a = quota_mod.cost(agent=body.agent, plan=agent_plan is not None, continuation=q_next)
            try:
                got, q_m, q_a = await asyncio.to_thread(account_admission, member, qp, q_now, monthly,
                                                       route_key, q_m, q_a)
            except ApiError:
                release(False)
                raise
            if got is None:
                if accounts.requires_plan or monthly:
                    release(False)
                    raise ApiError(503, "plan_unavailable", "could not verify plan access")
                qp = None  # legacy installation without access rules
            else:
                q_state, scope = got
                if scope is not None:
                    release(False)
                    raise quota_refuse(qp, q_state, scope, q_now)
                await check_access(q_state)
                agent_capped = (not q_state.monthly and not q_next and not q_a
                                and quota_mod.refusal(qp, q_state, 0, 1) == "agent")
                q_headers.update(quota_mod.headers(qp, q_state, q_now))
        if qp is not None and member is None:
            q_now = app.state.quota_clock()
            q_state = quota_state(request, qp, q_now)
            await check_access(q_state)
            q_next = agent_slice is not None or resume is not None  # the next part of a turn already counted
            q_m, q_a = quota_mod.cost(agent=body.agent, plan=agent_plan is not None, continuation=q_next)
            # every part of a turn holds credits, the next segments of a Mode Agent mission too: the day's credits
            # are the only limit, and a mission whose balance is used up stops at a segment boundary
            q_a = 0  # no count of missions for a visitor: Mode Agent uses the turn's credits
            q_c = quota_mod.hold(qp, q_state)
            scope = quota_mod.refusal(qp, q_state, q_m, q_a, q_c)
            if scope is not None:
                release(False)
                raise quota_refuse(qp, q_state, scope, q_now)
            if q_m or q_a or q_c:
                shared, ip = app.state.quota_shared, client_ip(request)
                # the store is asked in a thread: a slow one never holds the instance's other streams
                counts = (
                    await asyncio.to_thread(shared.charge, q_state, ip, q_m, q_a, q_now, qp.tz, q_c)
                    if shared else None
                )
                scope = quota_mod.store_refusal(qp, counts, q_m, q_a, q_c) if counts is not None else None
                if scope is not None:
                    # stage 2 refuses: the request is taken back out of the store (a refusal costs nothing, and a
                    # cookie played again in a loop must not use up the address of others), and the cookie is
                    # brought up to the store's count
                    await asyncio.to_thread(shared.adjust, q_state, ip, -q_m, -q_a, q_now, qp.tz, -q_c)
                    counts = {"t": counts["t"] - q_m, "ta": counts["ta"] - q_a, "i": 0, "ia": 0,
                              "c": counts.get("c", 0) - q_c}
                    quota_mod.realign(q_state, counts)
                    release(False)
                    raise quota_refuse(qp, q_state, scope, q_now, quota_cookie(request, qp, q_state, q_now))
                q_state.m, q_state.a, q_state.c = q_state.m + q_m, q_state.a + q_a, q_state.c + q_c
                q_hold[:] = [q_c, counts is not None or not shared]
                if counts is not None:  # the store's count wins when it is higher (a failed store answered None)
                    quota_mod.realign(q_state, counts)
                # An old cookie or another tab can be behind the shared counter. In auto mode count
                # the remaining missions only after realignment, including the network's own cap.
                agent_capped = bool(not q_a and qp.agent and (
                    q_state.a >= qp.agent or (counts and qp.ip_factor and counts["ia"] >= qp.ip_factor * qp.agent)
                ))
                q_headers["Set-Cookie"] = quota_cookie(request, qp, q_state, q_now)
            q_headers.update(quota_mod.headers(qp, q_view(), q_now))

        from birds.harness import personal as personal_mod
        from birds.harness import reflexion as reflexion_mod

        # Bird local (birds/harness/capacity.py): what the person's model server can hold decides the levels offered.
        # A level it cannot hold comes down to the nearest allowed, « auto » chooses among the allowed ones, the Mode
        # Agent team waits for a server that holds it, the history is bounded to the context. Nothing without Bird local.
        fitted = local_fit(mode)
        plan = q_state.plan if q_state else None
        reflexion_levels = plan.access.levels() if plan else None
        if reflexion_levels == ("colibri",) and body.reflexion is None:
            body.reflexion = "colibri"  # legacy clients send only a thinking switch
        history_cap = None
        agent_mode = "off" if agent_capped or (plan and not plan.access.agent) else body.agent
        if fitted is not None:
            from birds.harness import capacity

            reflexion_levels = fitted.levels
            if body.reflexion is not None:
                body.reflexion = capacity.within(body.reflexion, fitted.levels)
            if not fitted.agent and body.agent_slice is None:
                # a plan card shown while the server held the team (restarted smaller since): the single agent
                # answers the request; a long task already running keeps its slices (its state is the team's)
                agent_mode, agent_plan = "off", None
            if body.reflexion is None and body.thinking and "hirondelle" not in fitted.levels:
                body.thinking = False  # « thinking » alone (an older client): no reasoning where no level reasons
            history_cap = capacity.history_budget(
                fitted, body.reflexion or ("hirondelle" if body.thinking else "colibri"), max_tokens=s.max_tokens,
                history_tokens=s.history_tokens, msg_cap_tokens=s.history_msg_tokens,
            )  # fmt: skip

        # a chosen bird sets the reasoning switch the rest of the app reads; « auto » reasons unless Bird picks
        # Colibri (decided in the run, reflexion.decide)
        thinking = body.thinking if body.reflexion is None else body.reflexion == "auto" or (
            reflexion_mod.level(body.reflexion).thinking)  # fmt: skip
        if body.reflexion == "auto" and reflexion_levels is not None:  # Bird local: « Auto » among what it holds
            thinking = any(reflexion_mod.level(k).thinking for k in reflexion_mod.auto_levels(reflexion_levels))
        # « Ce que Bird retient » (birds/web/workspace): the notes of a signed-in person who chose the memory, on the
        # hosted model only, never in a temporary chat; the conversation's pinned snapshot keeps the prompt stable
        someone = await asyncio.to_thread(app.state.account_of, request) if accounts.enabled else None  # HTTP refresh
        # BIRD_PERSONALIZE (docs/PERSONALIZATION.md): what this turn may use, decided by one pure function
        # (personal.gate, also replayed by scripts/personalization_eval.py): a temporary chat keeps only the declared
        # tone, « Pas cette fois » (nopers) nothing, the notes and the recall only on the hosted model, signed in
        g = personal_mod.gate(body.personal.model_dump() if body.personal else None, perso_on=personalize_on(someone),
                              temporary=body.temp or body.temporary is True, nopers=body.nopers, mode=mode,
                              signed_in=someone is not None and accounts.enabled,
                              studio=studio_in is not None)  # fmt: skip
        personal_in, pref_candidate = g["personal"], g["candidate"]
        # « Projets »: the project's instructions are context the person set for the whole project, not a
        # personalization: « Pas cette fois » keeps them; a temporary chat never belongs to a project
        if body.project is not None and not (body.temp or body.temporary is True):
            personal_in = {**(personal_in or {"about": "", "style": ""}), "project": body.project.model_dump()}
        remember_of = getattr(app.state, "workspace_remember", None)
        if remember_of is not None and g["notes"]:
            notes, _rev = await asyncio.to_thread(remember_of, someone, body.mem_rev)
            if notes:
                personal_in = {**(personal_in or {"about": "", "style": ""}), "notes": notes}
        # the personal recall tools (birds/web/workspace/recall.py): the person's own synced exchanges
        recall_of = getattr(app.state, "workspace_recall", None)
        recaller = recall_of(someone) if recall_of is not None and g["recall"] else None
        personal_norm = personal_mod.normalize(personal_in) if personal_in else None
        used_notes = [n["id"] for n in (personal_norm or {}).get("notes") or [] if n.get("id")]
        from . import atelier_turn, workspace_access

        chat_request = ChatRequest(
            messages,
            thinking,
            body.lang,
            attachments,
            resume,
            decision,
            images,
            conv_lang=body.conv_lang,
            conv_lang_src=body.conv_lang_src,
            conversation_id=body.conversation_id,
            history_brief=earlier,
            tz=str(widgets_mod.tz_or_default(body.tz)),
            agent=agent_mode,
            agent_flow=body.agent_flow,
            agent_plan=agent_plan,
            agent_slice=agent_slice,
            agent_notes=[n.model_dump() for n in body.agent_notes],
            work_steer=[n.model_dump() for n in body.work_steer],
            runner_ask=body.runner_ask,
            notes=None if (body.temp or body.temporary is True or body.notes is None) else body.notes.plain(),
            reflexion=body.reflexion,
            canvas=canvas_in,
            repo=repo_in,
            code_owner=_code_owner(request),
            atelier_turn=(atelier_turn.bind(request, s, model_key, workspace_access.from_quota(member, q_state))
                          if mode == "server" and model_key != models_web.FACTORY and not explicit
                          and model_key not in models_web.EXPLICIT_KEYS else None),
            reflexion_levels=reflexion_levels,
            history_cap=history_cap,
            home=body.home.plain() if body.home else None,
            personal=personal_norm,
            studio=studio_in,
            connectors=connectors_in,
            recall=recaller,
            knowledge=knowledge_api_mod.library(body.knowledge),
            pref_candidate=pref_candidate,
            redo=body.redo,
            redo_words=body.redo_words,
            search=scope_parse(body.search.model_dump()) if body.search else None,
            made=made_in,
            canvas_media=canvas_media,
        )

        memo_turn, observed = None, False
        meter = None
        # As for daily quotas, a temporary chat counts only toward the allowance.
        # No conversation id, attachment name or message enters this receipt.
        if tracking and hosted and member is not None:
            previous = agent_slice or resume or (agent_plan and agent_plan["payload"])
            meter = cloud_usage.ChatMeter(member.id, route_key, previous)
        # a visitor's credits: the same reading of the turn's receipt (counted tokens only), never written anywhere
        guest_meter = cloud_usage.ChatMeter(None, route_key) if q_c else None
        # the hosted model (never Bird local, the demo or a visitor's endpoint)
        if hosted and (repeat_stats.enabled() or isinstance(getattr(server, "llm", None), answer_cache.Memo)):
            memo_turn = await asyncio.to_thread(turn_memo, body, request, member, resume, agent_plan, agent_slice,
                                                studio_in, canvas_in)  # fmt: skip
            observed = body.temporary is not True  # a temporary chat's tool calls are not counted either

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Event | None] = asyncio.Queue()
        cancel = threading.Event()

        def hand(item: Event | None) -> None:
            """To the page's queue, from the worker thread: a loop closed meanwhile (shutdown, reload, a test's
            client gone) drops the item instead of raising in the thread."""
            if loop.is_closed():
                return
            try:
                loop.call_soon_threadsafe(queue.put_nowait, item)
            except RuntimeError:  # closed between the check and the call
                pass

        # A team chosen by the model is only known at agent_start. Gate it synchronously in the
        # worker before the specialists run. Concurrent tabs may have used the last mission after
        # message admission. Repeated start events in one turn must never debit twice.
        auto_lock = threading.Lock()
        auto_checked, auto_state = False, None

        def emit(event: Event) -> None:
            nonlocal auto_checked, auto_state
            actual = route_key
            managed_usage = bird_turn and event.get("type") == "usage"
            if managed_usage:
                actual = getattr(backend.llm, "answered_by", model_key)
                event = {**event, "model_label": cloud_names.get(actual, "Bird35B"), "model_id": actual}
                if actual == model_key:
                    event.pop("model_switched", None)  # a reconnect did not change model
                else:
                    event["model_switched"] = True
            if (event.get("type") == "usage" and mode == "server" and not selector.local
                    and s.energy_method == "tokens"
                    and event.get("tokens_kind") != "scripted" and (hosted_cache or managed or explicit)):
                event = model_energy.enrich(event, actual, app.state.energy_profiles.snapshot())
            if guest_meter is not None:
                guest_meter.observe({**event, "model_switched": False} if managed_usage else event)
            if meter is not None:
                # The single cumulative receipt stays on the admitted Bird product and
                # price. Other kinds of mixed-model usage remain unbillable.
                if managed_usage and actual != model_key:
                    meter.observe({**event, "model_id": route_key, "model_switched": False})
                else:
                    meter.observe(event)
            if (event.get("type") == "agent_start" and member is not None and qp is not None
                    and not q_state.monthly and not q_next and not q_a and not cancel.is_set()):
                with auto_lock:
                    if not auto_checked:
                        auto_checked = True
                        result = accounts.charge(member, qp, 0, 1, q_now)
                        if result is None and accounts.requires_plan:
                            hand({"type": "error", "code": "plan_unavailable",
                                  "message": "Vérification de l’offre indisponible." if reply_lang() == "fr"
                                  else "Could not verify plan access."})
                            cancel.set()
                            raise Cancelled
                        if result is not None:
                            counters, scope = result
                            if not scope and counters.plan and (not counters.plan.access.agent or
                                                                 not counters.plan.access.chat):
                                accounts.adjust(member, 0, -1, q_now)
                                hand({"type": "error", "code": "plan_restricted",
                                      "message": "Mode Agent indisponible pour cette offre." if reply_lang() == "fr"
                                      else "Agent mode is unavailable on this plan."})
                                cancel.set()
                                raise Cancelled
                            if scope:
                                text = ("Le quota quotidien de missions est atteint. Réessayez en mode simple."
                                        if reply_lang() == "fr" else
                                        "Today's agent limit has been reached. Try again in simple mode.")
                                hand({"type": "error", "code": "quota_reached", "message": text})
                                cancel.set()
                                raise Cancelled
                            if cancel.is_set():
                                accounts.adjust(member, 0, -1, q_now)
                                raise Cancelled
                            auto_state = counters
            if not cancel.is_set():
                hand(event)

        if bird_turn:
            def refresh_offer():
                if member is None:
                    return None
                return cloud_pricing.account_offer(stats_rpc(), member.id)

            backend = selector.with_recovery(backend, model_key, monthly, refresh_offer, emit, cancel,
                                             pinned=bool(states))
        elif mode == "server" and not managed and model_key != models_web.DEFAULT and not explicit:
            backend = selector.for_turn(model_key, emit)
        if model_notice:
            emit(models_web.notice(model_notice, body.model or models_web.DEFAULT, model_key))

        def sign(payload: dict) -> str:
            link = meter.signed_fields() if meter is not None else {}
            return tokens.sign({**payload, **link, "conv": conv, "bind": binding}, s.signing_secret, s.confirm_ttl)

        ctx = RunContext(
            emit,
            cancel,
            sign,
            s.chat_deadline(admitted, time.monotonic()),
            s.max_inline_file_bytes,
            sign_image=lambda u: tokens.sign_image_url(u, s.signing_secret, s.image_ttl),
            secret=s.signing_secret,
            geo={
                "on": s.geo,
                "layer": s.tile_layer,
                "holiday_url": s.holiday_url if s.geo else None,
                "holiday_zone": s.holiday_zone,
            },
        )

        def reply_lang() -> str:
            """The language the person writes in (this turn's), not the interface's: for the error sentences."""
            try:
                return turn_lang(chat_request, backend_conv_lang(chat_request))
            except Exception:  # noqa: BLE001 - an error sentence must never fail
                return "en" if body.lang == "en" else "fr"

        last_user = next((m.content for m in reversed(body.messages) if m.role == "user"), "")
        wants_fresh = bool(body.fresh) or cachepolicy.asks_fresh(last_user if isinstance(last_user, str) else "")

        from birds.harness import imagegen as imagegen_mod

        image_who = app.state.image_caller(request, member, upload_present=bool(images), plan=plan)
        if tracking and hosted:
            image_who = await asyncio.to_thread(images_web.monthly_caller, image_who, member, plan, monthly, meter)
        if (images or made_in) and isinstance(last_user, str):
            image_who = images_web.for_turn(image_who, chat_request, last_user)

        def note_answering_model(value: str) -> None:
            if partner:
                # Dynamic providers have no shared health cache. Never assign their state to Bird.
                return
            # A turn can switch to a fallback before its first token. Only that
            # endpoint's status cache should learn the result of the last call.
            answered = getattr(getattr(backend, "llm", None), "answered_by", model_key)
            answered = answered if isinstance(answered, str) else model_key
            if (st := selector.status.get(answered)) is not None:
                st.note(value)
            else:
                ep.note_model_state(value)

        # who asks, for a usage-policy incident only (birds/web/policy_turn.py): the account's id, else the day's
        # fingerprint of the address (never the address itself); Bird local records nothing
        bird_local = getattr(app.state, "bird_local", None) is not None
        incident_who = policy_who(request, member or someone)

        def worker() -> None:
            from contextlib import ExitStack

            from birds.harness import guard
            from birds.harness.llm import EndpointError

            from . import project_runner

            finished = False
            memo_token = answer_cache.begin(memo_turn)  # this thread's turn, for the memo of the model's calls
            image_token = imagegen_mod.begin(image_who)  # who asks, for the day's pictures (docs/IMAGES.md)
            repeat_stats.observe_turn(observed)
            try:
                # fresh data asked (« Régénérer », or as a net words such as « aujourd'hui », « latest »): the caches
                # serve no entry their kind deems too old for it (birds/harness/cachepolicy.py)
                with cachepolicy.fresh(wants_fresh), ExitStack() as stack:
                    # The usage policy first (birds/web/policy_turn.py): a refused request runs nothing (no tool, no
                    # VM lease, no answer, no title); the incident is recorded where Bird records, the team told for
                    # the severe tier, and the page shows the refusal card. The turn is charged, not refunded.
                    from . import policy_turn

                    if policy_turn.try_block(chat_request, ctx, backend=backend, mode=mode, local=bird_local,
                                             who=incident_who, recorder=app.state.policy_recorder):
                        finished = not cancel.is_set()
                        return
                    # The simple KPI request needs only the local import and presentation tools.
                    # Keep normal chat admission, the cancellation signal and the final usage receipt.
                    from . import kpi_turn

                    if kpi_turn.try_run(chat_request, ctx):
                        finished = not cancel.is_set()
                        return
                    ctx.code_owner = chat_request.code_owner
                    grant = workspace_access.from_quota(member, q_state) if mode == "server" else None
                    if hosted and not chat_request.studio:
                        ctx.project_runner = project_runner.bind(request, s, grant, route_key, stack, chat=chat_request)
                    # Single-file canvases don't enter project_runner. Give their browser a lazy
                    # lease for eligible plans, even if the plan doesn't force isolation globally.
                    if grant and (grant.required or (hosted and not chat_request.studio)):
                        from . import chat_runner

                        chat_runner.attach(ctx, request, s, grant, chat_request, stack, preview_only=not grant.required)
                    backend.run(chat_request, ctx)
                finished = not cancel.is_set()
                touch = getattr(app.state, "workspace_touch", None)
                if finished and used_notes and touch is not None and someone is not None:
                    threading.Thread(target=touch, args=(someone, used_notes), daemon=True).start()  # off the path
                if mode == "server":
                    note_answering_model("ready")
            except Cancelled:
                pass
            except EndpointError as exc:  # the model endpoint, not the user: say it calmly, with a stable code
                # Only a confirmed endpoint failure or pause sets « down ». A model starting stays « waking ».
                if mode == "server" and exc.kind in ("waking", "endpoint_down"):
                    note_answering_model("waking" if exc.kind == "waking" else "paused" if exc.paused else "down")
                # The hosted chat gets a short message. Personal endpoints keep administrator guidance.
                said = "maintenance" if mode == "server" and exc.kind == "endpoint_down" else exc.kind
                emit({"type": "error", "code": exc.kind, "message": ep.explain(said, reply_lang())})
            except Exception as exc:  # noqa: BLE001 - reported to the user as an error event
                # a plain sentence for the user; as a technical detail only the kind of error and a reference: the
                # exception's text (internal paths, an operator's hosts) stays in the server log (audit P3)
                ref = secrets.token_hex(4)
                print(json.dumps({"event": "chat_internal_error", "ref": ref, "kind": exc.__class__.__name__,
                                  "detail": guard.redact(str(exc))[:400]}), flush=True)  # fmt: skip
                emit({"type": "error", "code": "internal", "message": INTERNAL_ERROR[reply_lang()],
                      "detail": f"{exc.__class__.__name__} · ref {ref}", "ref": ref})  # fmt: skip
            finally:
                answer_cache.end(memo_token)
                imagegen_mod.end(image_token)
                release(finished)
                try:
                    # Send the answer as it arrives, but only close the stream
                    # after the receipt so the next turn sees the updated balance.
                    if meter is not None:
                        meter.finish(stats_rpc(), finished)
                finally:
                    chat_streams.release(client_ip(request), slot)
                    hand(None)

        def member_quota(counters) -> Event | None:
            """Never synthesize a debit or refund, nor show yesterday's counters as today's."""
            if counters is None:
                return None
            now = app.state.quota_clock()
            if not counters.monthly and counters.d != quota_mod.day_of(now, qp.tz):
                counters = accounts.usage(member, qp, now, fresh=True)
            if counters is not None:
                return {"type": "quota", "quota": quota_mod.public(qp, counters, now)}
            return None

        def quota_event(m: int, a: int, c: int = 0) -> Event | None:
            """An adjustment once the headers are gone: applied to the counter (and to the store) here, and handed
            to the page as a signed ticket for the cookie (POST /api/quota). ``c``: micro-credits of a visitor (the
            hold given back, or the measured cost minus the hold)."""
            now = app.state.quota_clock()
            if member is not None:  # a member's day is in the database: adjusted there, nothing for the page to post
                return member_quota(accounts.adjust(member, m, a, q_now))
            if not (m or a or c):  # a hold kept as the turn's cost: nothing to sign, the page reads the balance
                return {"type": "quota", "quota": quota_mod.public(qp, q_view(), now)}
            ticket_ = quota_mod.make_ticket(q_state, quota_key, m, a, now, c)
            if app.state.quota_shared is not None:
                if q_hold[1]:
                    app.state.quota_shared.adjust(q_state, client_ip(request), m, a, now, qp.tz, c)
                elif m > 0 or a > 0 or c > 0:
                    # the store missed this turn's admission: only what adds to it is written, never a refund or
                    # a settlement of a hold it does not hold (its counters would go below zero)
                    app.state.quota_shared.adjust(q_state, client_ip(request), max(0, m), max(0, a), now, qp.tz, max(0, c))
            q_state.m, q_state.a, q_state.c = max(0, q_state.m + m), max(0, q_state.a + a), max(0, q_state.c + c)
            return {"type": "quota", "ticket": ticket_, "quota": quota_mod.public(qp, q_view(), now)}

        def settle(back: tuple | None) -> tuple[int, int, int] | None:
            """What a finished turn adjusts: (messages, missions, micro-credits). A visitor's credits: the hold is
            given back with a refunded turn; else the turn costs what its receipt measured (tokens at the hosted
            model's rate), and the hold itself when nothing was measured."""
            m_back, a_back, *hold_back = back or (0, 0)
            c, pending = 0, bool(q_hold[0])
            if q_c and (m_back or hold_back):
                c = -q_c
            elif q_c and guest_meter is not None and not guest_meter.failed:
                c = quota_mod.settlement(q_c, quota_mod.turn_micros(guest_meter.counts, guest_rates(guest_meter.model)))
            q_hold[0] = 0  # settled: the balance the page reads is the real one from here
            return (-m_back, -a_back, c) if m_back or a_back or c or pending else None

        # the turn runs in a task of its own and its frames are kept a short time, so a page whose connection dropped
        # (or that was reloaded) reads on from where it was (live_turns.py); never for a temporary chat
        live = None if body.temp or body.temporary is True else live_turns.open(cancel)

        receipt = None
        if live and someone:
            live.account = "user:" + someone.id
        sync_turn = bool(live and someone and mode == "server" and body.sync_history and body.history_id)

        async def stream():
            thread = threading.Thread(target=worker, name="bird-chat", daemon=True)
            thread.start()
            charged_a, failed, answered, started, refunded = q_a, False, False, False, False
            checkpoint = None
            # « Lien de partage »: each answer and its receipt signed for the words this page sent (share.py)
            sig_ring = getattr(getattr(app.state, "share", None), "ring", None)
            asked = next((m.content for m in reversed(body.messages) if m.role == "user"), "")

            def handed_off() -> bool:
                # Only check the signature on overrun. A manual checkpoint can precede more work.
                if checkpoint is None or failed or answered:
                    return False
                expected, token = checkpoint
                try:
                    state = tokens.verify(token, s.signing_secret)
                except tokens.TokenError:
                    return False
                return state.get("k") == expected and state.get("conv") == conv and state.get("bind") == binding

            def refund() -> tuple[int, int] | None:
                """What this turn gives back: a turn that failed on the server costs nothing; a mission is counted
                only when a team started (« on » with nothing to deliver, or a plan card to approve first)."""
                # The guest reservation protects admission until we know the exact route.
                # Only a completed local table operation releases it. General agent
                # requests keep their reservation even if the provider omits usage.
                local_table = member is None and ctx.local_kpi_only and answered and not started
                restore = (failed and not answered) or local_table
                m_back, a_back = (q_m if restore else 0), (charged_a if restore or not started else 0)
                if not (m_back or a_back) and restore and q_c:
                    return (0, 0, True)  # the next part of a turn that failed: only its hold comes back
                return (m_back, a_back) if m_back or a_back else None

            try:
                yield ": bird\n\n"  # first bytes at once, so proxies open the stream
                if qp is not None:  # what is left today, for the page's discreet line
                    view = q_view() if member is None else q_state
                    yield _sse({"type": "quota", "quota": quota_mod.public(qp, view, app.state.quota_clock())})
                cutoff = ctx.deadline + s.chat_overrun_seconds
                while True:
                    if (live is not None and not live.saved and live.abandoned() and not cancel.is_set()
                            and not (receipt and receipt.started)):
                        cancel.set()  # nobody has read this turn for a while (the page is gone): it stops here
                    remaining = cutoff - time.monotonic()
                    if remaining <= 0:
                        print(json.dumps({"event": "chat_overrun", "seconds": s.max_seconds}), flush=True)
                        if handed_off():
                            # The next slice is free. Keep this debit and retire the incoming
                            # claim before cancelling the worker that stalled during cleanup.
                            release(True)
                            cancel.set()
                            break
                        failed = True
                        cancel.set()
                        yield _sse({"type": "error", "code": "timeout", "message": CHAT_TIMEOUT[reply_lang()]})
                        break
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=min(remaining, s.heartbeat_seconds))
                    except TimeoutError:
                        if time.monotonic() < cutoff:
                            yield ": keep-alive\n\n"  # keep idle proxies from closing the connection
                        continue
                    if event is None:
                        break
                    kind = event.get("type")
                    if kind == "final" and receipt and receipt.pending:
                        event = {**event, "atelier_pending": True, "pending": []}
                    if kind == "final" and qp is not None and not refunded:
                        # the page stops its main read at « final » (late events only after it): the refund
                        # goes before it, or a visitor's cookie keeps a mission given back (audit, P1)
                        refunded = True
                        back = refund()
                        if due := await asyncio.to_thread(settle, back):
                            if update := await asyncio.to_thread(quota_event, *due):
                                yield _sse(update)
                        if (not back and not managed and not explicit and not event.get("policy")
                                and sum(1 for m in body.messages if m.role == "user") == 1):
                            # an admitted first turn: one title call with the hosted model (POST /api/title); never
                            # for a request refused under the usage policy (policy_turn: no model call buys a title)
                            event = {**event, "title_ticket": title_ticket()}
                    if kind == "usage" and route_key in model_energy.BIRD35 and mode == "server" and not selector.local:
                        event = model_energy.carbon(event, s.grid_intensity)
                    else:
                        event = apply_carbon(event, s.grid_intensity)
                    yield _sse(share_mod.signed_event(sig_ring, event, asked))
                    failed, answered = failed or kind == "error", answered or kind == "answer"
                    if kind == "work_continue":
                        checkpoint = ("work", event.get("token"))
                    elif kind == "agent_slice":
                        checkpoint = ("crew_slice", event.get("token")) if event.get("auto") is True else None
                    elif kind in ("agent_done", "confirm"):
                        checkpoint = None
                    if kind == "agent_start" and not started and qp is not None and not charged_a and not q_next:
                        if member is not None:
                            charged_a = int(auto_state is not None)
                            if update := await asyncio.to_thread(member_quota, auto_state):
                                yield _sse(update)
                        elif qp.agent:
                            charged_a = 1  # a visitor's cookie still needs a signed ticket
                            yield _sse(await asyncio.to_thread(quota_event, 0, 1))
                    started = started or kind == "agent_start"
                if qp is not None and not refunded:
                    due = await asyncio.to_thread(settle, refund())
                    if due and (update := await asyncio.to_thread(quota_event, *due)):
                        yield _sse(update)
                yield _sse({"type": "done"})
            finally:
                if not cancel.is_set():  # the client left first: its state is free at once for « Reprendre »
                    release(False)
                cancel.set()  # client gone or run finished: unblock sleeps

        headers = {"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no", **q_headers,
                   # the deployed front-end version: a page loaded before a deployment reloads (update.js)
                   "X-Bird-Version": assets.version()}  # fmt: skip
        if live is None:
            return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)

        async def record(done):
            # Run storage admission alongside generation. The browser needs the
            # turn header immediately so its first account PUT can survive close.
            replay = await asyncio.to_thread(history_replay.for_request, request, live.id, start=body.history_id)
            if replay:
                live.history_id = body.history_id
                if live.stopped:
                    await asyncio.to_thread(replay.forget)
                else:
                    await replay.watch(live, done, receipt)

        async def pump() -> None:
            nonlocal receipt
            done, journal = asyncio.Event(), None
            try:
                if chat_request.atelier_turn and someone and mode == "server":
                    receipt = ctx.atelier_receipt = await asyncio.to_thread(atelier_resume.for_request, request, live.id)
                if sync_turn:
                    journal = asyncio.create_task(record(done))
                async for frame in stream():
                    if not frame.startswith(":"):  # comments are each response's own (follow sends them)
                        live.add(frame)
            except Exception as exc:  # noqa: BLE001 - the turn's end is written below whatever happened
                print(json.dumps({"event": "live_turn_error", "kind": exc.__class__.__name__}), flush=True)
            finally:
                live.finish()
                done.set()
                if journal:
                    await journal

        live.task = asyncio.create_task(pump())
        if sync_turn:
            return history_replay.AccountStream(follow_turn(live, 0), live.task, media_type="text/event-stream",
                                                headers={**headers, "X-Bird-Turn": live.id})
        return StreamingResponse(follow_turn(live, 0), media_type="text/event-stream",
                                 headers={**headers, "X-Bird-Turn": live.id})  # fmt: skip

    async def follow_turn(live, after: int):
        yield ": bird\n\n"  # first bytes at once, so proxies open the stream
        try:
            async for frame in live.follow(after, s.heartbeat_seconds):
                yield frame
        except Gone:  # frames let go meanwhile (a very long turn): the page shows « Réessayer »
            yield _sse({"type": "error", "code": "turn_gone", "message": "this answer can no longer be resumed"})

    async def follows_owner(live, request):
        if not live.account:
            return True
        member = await asyncio.to_thread(app.state.account_of, request)
        return bool(member and "user:" + member.id == live.account)

    @app.get("/api/chat/resume")
    async def chat_resume(request: Request, turn: str = "", after: int = 0, project: bool = False,
                          wait: bool = False) -> StreamingResponse:
        """Read on a turn of this instance from frame ``after`` (the page counted the frames it had): the answer
        that was being written when the connection dropped, or the page was reloaded (docs/RESUME.md)."""
        guard_request(request)
        live = live_turns.get(turn)
        if live and not await follows_owner(live, request):
            raise ApiError(404, "turn_gone", "turn unavailable")
        if live and live.history_id and not project:
            if live.stopped or not await asyncio.to_thread(history_replay.still_attached, request, live):
                raise ApiError(404, "turn_gone", "turn unavailable")
        if after >= 0 and (live is None or (project and live.account)):
            receipt = await asyncio.to_thread(atelier_resume.for_request, request, turn)
            if receipt and (not live or receipt.user == live.account):
                # An explicit project check bypasses the completed stream's old "pending" answer.
                row = (await asyncio.to_thread(receipt.resume, s, codegit_web.STORE) if project
                       else await asyncio.to_thread(receipt.read))
                if row and (not project or row.get("job")):
                    return StreamingResponse(recover_project(receipt, row, once=project and not wait, pending=project), media_type="text/event-stream",
                                             headers={"Cache-Control": "no-store, no-transform",
                                                      "X-Accel-Buffering": "no", "X-Bird-Version": assets.version()})
        if not project and live is None and after >= 0:
            stream = await asyncio.to_thread(history_replay.recover, request, turn, after)
            if stream is not None:
                return StreamingResponse(stream, media_type="text/event-stream",
                                         headers={"Cache-Control": "no-store, no-transform",
                                                  "X-Accel-Buffering": "no", "X-Bird-Turn": turn,
                                                  "X-Bird-Replay": "account",
                                                  "X-Bird-Version": assets.version()})
        if project or live is None or after < live.base or after < 0 or after > live.total:
            raise ApiError(404, "turn_gone", "this answer is no longer kept here: send the message again")
        return StreamingResponse(
            follow_turn(live, after),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no", "X-Bird-Turn": live.id,
                     "X-Bird-Replay": "memory",
                     "X-Bird-Version": assets.version()},
        )  # fmt: skip

    async def recover_project(receipt, row, *, once=False, pending=False):
        if not once:
            # Follow an existing job only. An expired wait is not a failed save.
            until = time.monotonic() + min(s.max_seconds, 180 if pending else 250)
            while row and not row.get("end") and time.monotonic() < until:
                yield ": keep-alive\n\n"
                await asyncio.sleep(3)
                row = await asyncio.to_thread(receipt.resume, s, codegit_web.STORE)
        if pending and row and not row.get("end"):
            yield _sse({"type": "answer", "content": atelier_resume.pending_message(row["lang"]), "stop_reason": "answer"})
            yield _sse({"type": "final", "atelier_pending": True})
            yield _sse({"type": "done"})
            return
        # A stopped worker may have left a finished task on its VM. Collect that exact
        # snapshot once. Never rerun Qwen, model tools or the user's command.
        events = await asyncio.to_thread(receipt.events, row, codegit_web.STORE) if row and row.get("end") else []
        if not events:
            events = [{"type": "error", "code": "turn_gone", "message": "No recoverable project version."},
                      {"type": "done"}]
        for event in events:
            yield _sse(event)

    @app.post("/api/chat/cancel")
    async def chat_cancel(body: CancelBody, request: Request) -> JSONResponse:
        """« Arrêter »: the turn stops on the server too (a dropped connection alone no longer stops it)."""
        guard_request(request)
        live = live_turns.get(body.turn)
        if live and not await follows_owner(live, request):
            return JSONResponse({"stopped": False})
        if live is None or (live.done and live.account):
            receipt = await asyncio.to_thread(atelier_resume.for_request, request, body.turn)
            if receipt and await asyncio.to_thread(receipt.stop):
                return JSONResponse({"stopped": True})
            replay = await asyncio.to_thread(history_replay.for_request, request, body.turn)
            return JSONResponse({"stopped": bool(replay and await asyncio.to_thread(replay.stop))})
        stopped = live_turns.cancel(body.turn)
        if stopped and live.history_id:
            replay = await asyncio.to_thread(history_replay.for_request, request, body.turn)
            if replay:
                await asyncio.to_thread(replay.forget)
        return JSONResponse({"stopped": stopped})

    # ------------------------------------------------------------------ frontend

    # GET and HEAD: uptime monitors, CDNs and link checkers ask with HEAD (audit 4)
    @app.api_route("/", methods=["GET", "HEAD"])
    def index(request: Request) -> HTMLResponse:
        # versioned URLs + modulepreload (birds.web.assets); the first frame already in the page's language (an
        # English visitor never sees the French shell switch over: chat audit 4, CLS)
        lang = assets.page_lang(request.headers.get("accept-language"))
        html = assets.index_html(lang=lang)
        if accounts.enabled:
            # This must precede theme.js, even before /api/health or /api/auth/me.
            html = html.replace("<html ", "<html data-account-history ", 1)
        return HTMLResponse(html, headers={"Vary": "Accept-Language"})

    # Vercel serves this one versioned asset directly from public/, outside the function.
    # Serve exactly the same file with byte-range support in local checkouts.
    film_path = SITE_DIR.parent / "public" / FILM_URL.lstrip("/")
    if film_path.is_file():
        @app.api_route(FILM_URL, methods=["GET", "HEAD"], include_in_schema=False)
        def local_film():
            return FileResponse(film_path, media_type="video/mp4", headers={"Cache-Control": assets.IMMUTABLE})

    @app.api_route("/films/petits-robots-hd-v1.mp4", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/static/media/petits-robots.mp4", methods=["GET", "HEAD"], include_in_schema=False)
    def previous_film():
        return RedirectResponse(FILM_URL, status_code=307)

    @app.api_route("/static/media/petits-robots.jpg", methods=["GET", "HEAD"], include_in_schema=False)
    def previous_poster():
        return RedirectResponse("/static/media/une-journee-avec-bird.jpg", status_code=307)

    @app.api_route("/static/v/{ver}/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def static_versioned(ver: str, path: str):
        if path == "media/petits-robots.mp4":
            return previous_film()
        if path == "media/petits-robots.jpg":
            return previous_poster()
        if path == assets.BUNDLE:  # the first screen's style sheets, as one file
            cache = assets.IMMUTABLE if assets.served(ver) else "no-cache"
            return PlainTextResponse(assets.bundle_css(), media_type="text/css", headers={"Cache-Control": cache})
        root = STATIC_DIR.resolve()
        target = (root / path).resolve()
        if root not in target.parents or not target.is_file():
            raise HTTPException(404)
        # a page of an older deployment asks for its version: today's file, but never cached as if it were that one
        cache = assets.IMMUTABLE if assets.served(ver) else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest() -> FileResponse:
        return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")

    # /install.sh and /install.ps1: birds/web/local_beta.py (served as is, or behind the closed beta's ticket)

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(STATIC_DIR / "brand" / "favicon.svg", media_type="image/svg+xml")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": "http_error", "message": str(exc.detail)}
        return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def invalid_body(request: Request, exc: RequestValidationError) -> JSONResponse:
        """FastAPI's 422, without echoing the input back: a value such as Infinity (valid for Python's json)
        cannot be written as JSON, and a body is not to be repeated in an error anyway."""
        errs = [{"loc": list(e.get("loc") or ()), "msg": str(e.get("msg") or "")[:200], "type": str(e.get("type") or "")}
                for e in exc.errors()][:20]  # fmt: skip
        return JSONResponse({"detail": errs}, status_code=422)

    @app.exception_handler(404)
    async def not_found(request: Request, exc: Exception) -> JSONResponse:
        detail = getattr(exc, "detail", None)
        # « sync_off », « memory_off », « share_off », « expired », « turn_gone »: the page says which
        if request.url.path.startswith(("/api/workspace", "/api/share", "/api/s/", "/api/chat/resume")) and isinstance(detail, dict):
            return JSONResponse({"detail": detail}, status_code=404)
        return JSONResponse({"detail": {"code": "not_found", "message": "not found"}}, status_code=404)

    from . import mapimg, office_edit

    def _geo_cfg():
        from birds.harness import Config

        return Config(workspace=Path(tempfile.gettempdir()), audit_file=None, **harness_config(s))

    app.include_router(mapimg.make_router(s, _geo_cfg))
    app.include_router(office_edit.make_router(s, guard_request, check_access))  # the deck/document editor
    from . import canvas_web

    app.include_router(canvas_web.make_router(s, guard_request, check_access, resolve_mode, image_client))
    # code projects with real versioning, import and GitHub publishing (birds/web/codegit_web.py, docs/CODE_PROJECTS.md)
    from . import codegit_web

    codegit_web.register(app, s, guard_request=guard_request, check_access=check_access,
                         rate_allow=lambda request: limiter.allow(client_ip(request)), backend=side or demo,
                         egress_cfg=_geo_cfg(), http_factory=getattr(app.state, "code_http", None),
                         store=getattr(app.state, "code_store", None), client_ip=client_ip)  # fmt: skip
    # « Publier » an app on the person's own Vercel account (birds/web/publish_web.py, docs/PUBLISH.md): every
    # route answers 404 until BIRD_VERCEL_CLIENT_ID and BIRD_VERCEL_CLIENT_SECRET are set
    from . import publish_web

    publish_web.register(app, s, guard_request=guard_request, check_access=check_access,
                         rate_allow=lambda request: limiter.allow(client_ip(request)), store=codegit_web.STORE,
                         who=codegit_web.WHO, egress_cfg=_geo_cfg(),
                         http_factory=lambda: getattr(app.state, "publish_http", lambda: None)(),
                         github_http=lambda: getattr(app.state, "publish_github_http", lambda: None)())  # fmt: skip
    # the Session panel's snapshot (birds/web/session_web.py, docs/ENVIRONMENTS.md): 404 with BIRD_SESSION_PANEL=0
    session_web.register(app, s, guard_request=guard_request, check_access=check_access, client_ip=client_ip)
    # moteur (engine-everywhere): Bird's tools for the engine over MCP (birds/web/engine_web.py, birds/engine/):
    # 404 while BIRD_ENGINE_MODES is empty; the turn's model gives the chat's configuration of its tools; the person's
    # connectors and a Studio agent's MCP servers are proxied here (birds/engine/extras.py: tokens stay on this server)
    from birds.engine import extras as engine_extras

    from . import engine_web

    engine_web.register(app, s, backend_of=lambda key: (selector.backend(key) if key else None) or side or server,
                        store=getattr(app.state, "engine_store", None), client_ip=client_ip,
                        extras_of=engine_extras.Resolver(connectors_cfg, studio_cfg,
                                                         http_factory=getattr(app.state, "engine_mcp_http", None)))  # fmt: skip

    def upload_admission(request: Request) -> None:
        """Before a document travels for a new message: refuse now what /api/chat would refuse for the day's
        messages. Read-only (the cookie, or the account's last count checked again before a refusal): nothing is
        charged, and /api/chat remains the real admission."""
        mode = (request.headers.get("x-bird-mode") or "").strip().lower() or default_mode()
        if not quota_applies(mode):
            return
        member = member_of(request)
        policy = quota_policy(mode, member)
        if policy is None:
            return
        now = app.state.quota_clock()
        m, a = quota_mod.cost()
        if member is None:
            state = quota_state(request, policy, now)
        else:
            if tracking and hosted_cache:
                return  # a monthly allowance: decided by /api/chat with the model and its rate
            state = accounts.usage(member, policy, now)
            if state is not None and quota_mod.refusal(policy, state, m, 0) is not None:
                state = accounts.usage(member, policy, now, fresh=True)  # never refuse on an old count
            if state is None:
                return
        # a visitor's day is in credits: the same hold /api/chat would take decides here too
        scope = quota_mod.refusal(policy, state, m, 0, quota_mod.hold(policy, state))
        if scope is not None:
            raise quota_refuse(policy, state, scope, now)

    app.state.upload_admission = upload_admission
    chat_upload.register(app, s, same_origin=same_origin, check_access=check_access, client_ip=client_ip,
                         api_error=ApiError)
    # moteur (Atelier): the engine's model relay, machine tokens only, the model's key stays here (docs/ENGINE.md):
    # 404 while the engine's « atelier » mode is off
    from . import engine_relay_web

    engine_relay_web.register(app, s, relay=getattr(app.state, "engine_relay_obj", None))
    from . import academy

    academy.register(app, s, same_origin=same_origin, client_ip=client_ip, api_error=ApiError, limiter=RateLimiter(30))
    ms365.register(app)
    from . import ms365_api

    ms365_api.register(app, s, accounts=accounts, guard=guard_request, ip=client_ip,
                       mode=resolve_mode, selector=selector, streams=chat_streams, error=ApiError,
                       account_admission=account_admission,
                       usage_rpc=stats_rpc if tracking and hosted_cache and quota_applies("server") else None)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    if SITE_DIR.is_dir():
        import mimetypes
        import re as _re

        from fastapi.responses import Response

        site_root = SITE_DIR.resolve()
        # the site is written for its own domain (links like "/demarche", "/assets/site.css"): under /a-propos/
        # those root-relative links are rewritten on the fly, and clean URLs map to their .html file
        root_link = _re.compile(r'((?:href|src|srcset|action|content|poster)=")/(?!/)')
        # only what a page needs: README.md, COPY.md, vercel.json and other internal files stay private
        # .pdf and .zip: the press kit's downloads (site/assets/presse/), 404 before 02/12/2026
        # .json and .txt, under assets/ only: the API's OpenAPI spec (linked from Bird Documents) and the fonts' licences
        # (linked from the Terms page)
        site_types = {".html", ".css", ".js", ".json", ".txt", ".webp", ".png", ".svg", ".ico", ".woff2", ".mp4", ".webm",
                      ".pdf", ".zip"}

        def site_file(path: str) -> Path | None:
            target = (site_root / path).resolve()
            if site_root not in target.parents and target != site_root:
                return None
            for cand in (target, target.with_suffix(".html") if not target.suffix else None, target / "index.html"):
                if cand is not None and cand.is_file():
                    if cand.suffix.lower() in (".json", ".txt") and site_root / "assets" not in cand.parents:
                        return None  # vercel.json and any other config file stay private
                    return cand if cand.suffix.lower() in site_types else None
            return None

        @app.get("/a-propos", include_in_schema=False)
        def about_site() -> RedirectResponse:
            return RedirectResponse("/a-propos/", status_code=308)

        site_versioned = _re.compile(r'((?:href|src)="/a-propos/((?:assets/[\w./-]+\.(?:css|js))|config\.js))(")')
        site_versions: dict = {}

        def site_version(rel: str) -> str:
            f = site_root / rel
            try:
                st = f.stat()
            except OSError:
                return "0"
            key = (rel, st.st_size, st.st_mtime_ns)
            if key not in site_versions:
                site_versions[key] = hashlib.sha256(f.read_bytes()).hexdigest()[:10]
            return site_versions[key]

        @app.api_route("/a-propos/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        def about_page(request: Request, path: str = ""):
            f = site_file(path.strip("/"))
            if f is None:
                raise HTTPException(status_code=404)
            if f.suffix == ".html":
                html = root_link.sub(r"\1/a-propos/", f.read_text(encoding="utf-8"))
                # the stylesheet and scripts carry a version of their content: a deployment is seen at once, never
                # new HTML over a cached old site.css (seen on 02/12/2026: an unstyled theme button on the old palette)
                html = site_versioned.sub(lambda m: f"{m.group(1)}?v={site_version(m.group(2))}{m.group(3)}", html)
                return Response(html, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})
            kind = {".webm": "video/webm", ".mp4": "video/mp4", ".pdf": "application/pdf", ".json": "application/json",
                    ".txt": "text/plain; charset=utf-8",
                    ".zip": "application/zip"}.get(f.suffix) or mimetypes.guess_type(f.name)[0]  # fmt: skip
            kind = kind or "application/octet-stream"
            # a versioned asset (?v=…) never changes under its URL; an unversioned one is revalidated
            cache = "public, max-age=31536000, immutable" if request.query_params.get("v") else "no-cache"
            return FileResponse(f, media_type=kind, headers={"Cache-Control": cache})

    return app


IMAGE_MIN_PIXELS = 200_000  # below this, the live model hallucinated on a real test (400 x 220): refuse
IMAGE_MIN_SIDE = 300
IMAGE_MAX_SIDE = 2048  # the browser downsizes to 1568 px; anything larger did not come from our UI


def keep_tail(messages: list, most: int, chars: int) -> list:
    """The latest messages of a conversation within ``most`` messages and ``chars`` characters, starting on a user
    message (the oldest go first; the last message is always kept, its own size is checked apart)."""
    out = list(messages[-max(1, most):])
    while len(out) > 1 and sum(len(m.content) for m in out) > chars:
        out.pop(0)
    while len(out) > 1 and out[0].role != "user":
        out.pop(0)
    return out


def user_sent_extra(s: Settings) -> int:
    """Largest growth of a user message between what the user typed and what the model received (3.3.1)."""
    from birds.harness import guard

    from .backends import _ATTACH_NOTE, _CANVAS_NOTE, _EARLIER_NOTE, _IMAGE_NOTE, ATTACH_DIR, IMAGE_TEXT_CHARS

    note = 2 + max(map(len, _IMAGE_NOTE.values())) + 4 + 160 + 1 + max(map(len, guard.UNTRUSTED_NOTE.values())) + 1
    attach = 1 + max(map(len, [*_ATTACH_NOTE.values(), *_EARLIER_NOTE.values()])) + 4 + len(ATTACH_DIR) + 1 + 160 + 1
    canvas = 4 * (2 + max(map(len, _CANVAS_NOTE.values())) + 4 + 80)  # at most 4 files of the deliverable
    return 3 * (IMAGE_TEXT_CHARS + note) + s.max_attachments * attach + canvas


def check_image(url: str) -> str:
    """Validate an image data URL: PNG, JPEG or WebP, decodable, within size bounds. Never stored."""
    import base64
    import io

    m = re.match(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)$", url)
    if not m:
        raise ApiError(415, "image_type", "images must be PNG, JPEG or WebP data URLs")
    try:
        raw = base64.b64decode(m.group(2), validate=True)
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as im:
            fmt, (w, h) = (im.format or "").lower(), im.size
    except Exception:
        raise ApiError(415, "image_invalid", "this image cannot be read") from None
    if fmt not in ("png", "jpeg", "webp"):
        raise ApiError(415, "image_type", "images must be PNG, JPEG or WebP")
    if w * h < IMAGE_MIN_PIXELS or min(w, h) < IMAGE_MIN_SIDE:
        raise ApiError(422, "image_too_small", f"image too small to be read reliably ({w}x{h})")
    if max(w, h) > IMAGE_MAX_SIDE:
        raise ApiError(413, "image_too_large", f"image too large ({w}x{h})")
    return url


def _sse(event: Event) -> str:
    return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
