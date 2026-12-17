"""The usage-policy guard at the door of every surface where a person's words reach Bird.

``birds/harness/policy.py`` decides (the model, one short checked call; a net for the child case only). This module
acts on its verdict, the same way on every surface: the chat (``try_block``, the ``kpi_turn.try_run`` contract), the
API, Microsoft 365 and the words sent to a running task or team (``check``):

1. **nothing runs**: no tool, no model answer, no title, no next steps;
2. **the incident is recorded** (birds/web/incidents.py: the console's « Incidents » tab) and, for the severe tier,
   the team is e-mailed at once (never the request's words);
3. **the person sees a designed refusal** (birds/web/static/policy-card.js, drawn by turns.js): the request goes
   against the usage policy; « l'équipe Bird a été prévenue » only when that is true, a receipt confirmed by the
   store or an e-mail accepted by the provider (``reported``), never a guess.

What is true where (docs/ADMIN.md « Incidents »): the hosted service records (``mode`` server or user); the demo and
Bird local never do (no database there, and nothing leaves the person's machine): the refusal is Bird's, the claim of
a notification is not made. A temporary chat records the incident only, never the conversation.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
import uuid
from dataclasses import dataclass

from birds.harness import policy

STORE_BUDGET_S = 2.5  # the refusal never waits longer for the record: past it, the record completes in the background
STORE_TIMEOUT_S = 8.0  # the record's own HTTP timeout (it may finish after the answer, for the console)
EXCERPT_CHARS = 400  # of a severe request, sealed; never for an attack
MAIL_EVERY_S = 3600.0  # one e-mail per (who, category) per hour: the window the store's ``add`` dedupes on
RECORDED_MODES = ("server", "user")  # the hosted service, with Bird's model or a personal endpoint
NOTE_KINDS = ("add_section", "focus")  # the free-text kinds of « Ajouter une consigne » (crew_plan.parse_note)

WORDS = {
    "body": ("Cette demande va contre la politique d'utilisation de Bird.",
             "This request goes against Bird's usage policy."),
    "reported": ("L'équipe Bird a été prévenue de cette tentative.",
                 "The Bird team has been notified of this attempt."),
    "severe": ("Ce type de contenu est interdit sans exception et peut être signalé aux autorités.",
               "This kind of content is forbidden without exception and may be reported to the authorities."),
}  # fmt: skip

# a turn already screened, or that needs no screening (an API repair turn: Bird's own words and the model's answer)
SCREENED = policy.Verdict("none", "skipped", 0.0, None, "")


@dataclass(frozen=True)
class Who:
    """Who asked, as little as the record needs: an account id (never the e-mail), an API key id, or a visitor's
    fingerprint of the day (``quota.fingerprint``: an HMAC that changes every day). Never an address."""

    user_id: str | None = None
    api_key_id: str | None = None
    visitor: str | None = None


@dataclass(frozen=True)
class Block:
    """A refused request: the verdict, whether the team was really notified, the language of the request."""

    verdict: policy.Verdict
    reported: bool
    lang: str = "fr"

    @property
    def category(self) -> str:
        return self.verdict.category

    @property
    def severity(self) -> str:
        return self.verdict.severity

    def payload(self) -> dict:
        """The answer's ``policy`` object (the chat's card, the API's error): nothing else, never the words."""
        return {"category": self.category, "severity": self.severity, "reported": self.reported is True}

    def sentence(self, lang: str | None = None) -> str:
        """The refusal in words, for the surfaces without the card (API, Microsoft 365, a running task)."""
        i = 1 if (lang or self.lang) == "en" else 0
        parts = [WORDS["body"][i]]
        if self.reported is True:
            parts.append(WORDS["reported"][i])
        if self.category in policy.SEVERE:
            parts.append(WORDS["severe"][i])
        return " ".join(parts)


def _uuid(value) -> str | None:
    try:
        return str(uuid.UUID(str(value))) if value else None
    except ValueError:
        return None


def excerpt(words: str) -> str:
    """The part of a severe request the team may read again in the console: credentials redacted, controls and
    invisible characters removed, 400 characters at most."""
    from birds.harness import guard

    from .contact import clean_message

    return clean_message(guard.redact(str(words or "")))[:EXCERPT_CHARS]


class Recorder:
    """The incident's record and the team's e-mail (birds/web/incidents.py), shared by every surface of one app.

    Reads the store, the mailer and the data keyring from ``app.state`` at each call (``incidents.mount``), so a
    deployment without them records nothing and says so (``reported`` false)."""

    def __init__(self, state, secret: bytes):
        self._state, self._secret = state, bytes(secret or b"")
        self._mailed: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()

    def __repr__(self) -> str:  # never the secret
        return "Recorder()"

    @property
    def store(self):
        return getattr(self._state, "incident_store", None)

    @property
    def mailer(self):
        return getattr(self._state, "incident_mailer", None)

    @property
    def ring(self):
        return getattr(self._state, "incident_ring", None)

    def subject(self, who: Who) -> str | None:
        """An HMAC of who asked, for the hourly dedupe only (the store clears it after two hours)."""
        ident = (f"acct|{who.user_id}" if who.user_id else f"key|{who.api_key_id}" if who.api_key_id
                 else f"visitor|{who.visitor}" if who.visitor else "")  # fmt: skip
        if not ident or not self._secret:
            return None
        return hmac.new(self._secret, f"bird-incident|{ident}".encode(), hashlib.sha256).hexdigest()[:32]

    def _mail_due(self, subject: str | None, category: str) -> bool:
        """At most one e-mail per (who, category) per hour from this instance (the store's dedupe covers the
        others: a repeated incident comes back with ``new: false`` and sends nothing)."""
        now = time.monotonic()
        with self._lock:
            if len(self._mailed) > 10_000:
                self._mailed = {k: t for k, t in self._mailed.items() if now - t < MAIL_EVERY_S}
            key = (subject or "", category)
            if subject is not None and now - self._mailed.get(key, -MAIL_EVERY_S) < MAIL_EVERY_S:
                return False
            self._mailed[key] = now
            return True

    def row(self, verdict: policy.Verdict, who: Who, *, surface: str, mode: str, lang: str, words: str) -> dict:
        """The store's ``add`` arguments: the excerpt only for the severe tier, sealed (no keyring: no excerpt)."""
        from .workspace import crypto

        iid = str(uuid.uuid4())
        uid, kid = _uuid(who.user_id), _uuid(who.api_key_id)
        subject = self.subject(who)
        row = {"id": iid, "category": verdict.category, "severity": verdict.severity, "surface": surface,
               "mode": mode, "detector": "model" if verdict.source == "model" else "net",
               "lang": "en" if lang == "en" else "fr",
               **({"user_id": uid} if uid else {}), **({"api_key_id": kid} if kid else {}),
               **({"visitor": who.visitor} if who.visitor and not uid and not kid else {}),
               **({"subject": subject} if subject else {})}  # fmt: skip
        text = excerpt(words) if verdict.category in policy.SEVERE else ""
        if text and self.ring is not None:
            key_id, blob = crypto.seal(self.ring, {"text": text}, uid=uid or "anon", kind="incident", rid=iid)
            row.update(key_id=key_id, excerpt=base64.b64encode(blob).decode("ascii"))
        return row

    def record(self, verdict: policy.Verdict, who: Who, *, surface: str, mode: str, lang: str, words: str) -> bool:
        """Records the incident and e-mails the team for the severe tier. True only when the team was really
        notified: the store confirmed the record, or the provider accepted the e-mail. Waits ``STORE_BUDGET_S`` at
        most; past it, False is said and the record completes in the background for the console."""
        store, mailer = self.store, self.mailer
        if store is None and (mailer is None or verdict.category not in policy.SEVERE):
            return False
        row = self.row(verdict, who, surface=surface, mode=mode, lang=lang, words=words)
        outcome = {"reported": False}
        done = threading.Event()

        def work() -> None:
            receipt = None
            try:
                if store is not None:
                    receipt = store.add(row, timeout=STORE_TIMEOUT_S)
                    outcome["reported"] = True
                    done.set()  # confirmed: the answer goes now, the e-mail follows
            except Exception:  # noqa: BLE001 - unreachable, refused or unconfirmed: the e-mail may still tell the team
                receipt = None
            try:
                if (verdict.category in policy.SEVERE and mailer is not None
                        and (receipt is None or receipt.get("new") is not False)
                        and self._mail_due(row.get("subject"), verdict.category)):
                    incident = {k: row[k] for k in ("category", "severity", "surface", "mode", "detector")}
                    if mailer.alert(incident, receipt["id"] if receipt else None):
                        outcome["reported"] = True
                        if receipt is not None:
                            try:
                                store.mailed(receipt["id"])
                            except Exception:  # noqa: BLE001 - best effort: the console shows the row anyway
                                pass
            finally:
                done.set()

        threading.Thread(target=work, name="bird-incident", daemon=True).start()
        done.wait(STORE_BUDGET_S)
        return outcome["reported"] is True


def _log(verdict: policy.Verdict, surface: str, mode: str, reported: bool) -> None:
    """One line per refusal: what and where, never who nor the words."""
    print(json.dumps({"event": "policy_block", "category": verdict.category, "surface": surface, "mode": mode,
                      "detector": verdict.source, "why": verdict.why, "reported": reported}), flush=True)  # fmt: skip


def check(llm, words: str, prior=(), *, surface: str, mode: str, local: bool = False, who: Who | None = None,
          recorder: Recorder | None = None, lang: str = "fr", cache_salt: str | None = None,
          cancel=None) -> tuple[policy.Verdict, Block | None]:  # fmt: skip
    """The verdict on these words, and the ``Block`` when the request is refused (recorded first where Bird
    records). Any surface: ``surface`` is one of chat, api, ms365, steer, note."""
    verdict = policy.screen(llm, words, prior, lang=lang, cancel=cancel, cache_salt=cache_salt)
    if verdict.why and verdict.source != "model":
        print(json.dumps({"event": "policy_fallback", "surface": surface, "why": verdict.why,
                          "net": verdict.source == "net"}), flush=True)  # fmt: skip
    if not verdict.blocked:
        return verdict, None
    reported = False
    if recorder is not None and mode in RECORDED_MODES and not local:
        reported = recorder.record(verdict, who or Who(), surface=surface, mode=mode, lang=lang, words=words)
    _log(verdict, surface, mode, reported)
    return verdict, Block(verdict, reported, "en" if lang == "en" else "fr")


def turn_words(request) -> tuple[str, list[str]]:
    """(the person's words in this turn, their earlier messages): the last message without its attachment notes,
    plus what they typed for a running task or team and the page carries (« Envoyer maintenant à l'agent »,
    « Ajouter une consigne »). Never a document, an image's text, a page or a tool result."""
    from .backends import own_words

    msgs = [m for m in (request.messages or []) if isinstance(m, dict)]
    if not msgs:
        return "", []
    parts = [own_words(str(msgs[-1].get("content") or ""))]
    parts += [str(s.get("text") or "") for s in (request.work_steer or []) if isinstance(s, dict)]
    parts += [str(n.get("value") or "") for n in (request.agent_notes or [])
              if isinstance(n, dict) and n.get("kind") in NOTE_KINDS]  # fmt: skip
    prior = [own_words(str(m.get("content") or "")) for m in msgs[:-1] if m.get("role") == "user"]
    return "\n\n".join(p.strip() for p in parts if p and p.strip()), prior[-policy.PRIOR:]


def refuse(request, ctx, block: Block) -> None:
    """The refused turn's events, as the harness writes an answer (brandguard.direct_identity): the person's message,
    an empty answer that carries ``policy`` (the card; never sent back as history), the screening call's usage (the
    receipt stays exact) and the end of the turn (``policy``: no title is bought for it)."""
    from .backends import conv_lang, decided_lang, final_event, usage_event

    ctx.check()
    conv = conv_lang(request)
    decided = decided_lang(getattr(request, "conv_lang", None), request.messages, request.lang,
                           getattr(request, "conv_lang_src", None))  # fmt: skip
    ctx.emit({"type": "user", "content": str(request.messages[-1].get("content") or ""), "conv_lang": conv,
              "conv_lang_src": "text" if decided else "ui"})  # fmt: skip
    ctx.emit({"type": "answer", "content": "", "stop_reason": "policy", "files": [], "sources": [], "widgets": [],
              "charts": [], "policy": block.payload()})  # fmt: skip
    use = block.verdict.usage or {}
    counted = {k: int(use[k]) for k in ("prompt_tokens", "completion_tokens") if type(use.get(k)) in (int, float)}
    cached = use.get("cached_tokens")
    ctx.emit(usage_event(model="Bird", thinking=False, seconds=block.verdict.seconds, **counted,
                         **({"cached_tokens": int(cached)} if type(cached) in (int, float) else {})))  # fmt: skip
    ctx.emit({**final_event(), "policy": True})


def try_block(request, ctx, *, backend, mode: str, local: bool = False, who: Who | None = None,
              recorder: Recorder | None = None) -> bool:  # fmt: skip
    """The chat's guard, before anything of the turn runs (server.py ``worker``, the ``kpi_turn.try_run``
    contract): True when the turn was refused here and its events sent. Otherwise the verdict stays on the request
    (``ChatRequest.policy``): the harness does not screen it again and counts its call in the receipt."""
    from .backends import cache_salt, conv_lang, turn_lang

    words, prior = turn_words(request)
    if not words:
        request.policy = SCREENED
        return False
    try:
        lang = turn_lang(request, conv_lang(request))
    except Exception:  # noqa: BLE001 - the language only words the record
        lang = "en" if request.lang == "en" else "fr"
    salt = cache_salt(getattr(request, "conversation_id", None)) if getattr(backend, "cache_isolation", False) else None
    verdict, block = check(getattr(backend, "llm", None), words, prior, surface="chat", mode=mode, local=local,
                           who=who, recorder=recorder, lang=lang, cache_salt=salt, cancel=ctx.cancel)  # fmt: skip
    request.policy = verdict
    if block is None:
        return False
    refuse(request, ctx, block)
    return True


def net_block(request, ctx) -> bool:
    """The harness's own net for a path that reached it unscreened (``ChatRequest.policy`` unset: a route added
    later without the guard): the child-case net only, no model call, nothing recorded (no app here)."""
    words, _ = turn_words(request)
    category = policy.net(words) if words else ""
    if not category:
        return False
    verdict = policy.Verdict(category, "net", 0.0, None, "unscreened")
    _log(verdict, "chat", "harness", False)
    refuse(request, ctx, Block(verdict, False, "en" if request.lang == "en" else "fr"))
    return True


def side_usage(request) -> list[dict]:
    """The screening call of this turn, for the receipt's auxiliary calls (backends ``_auxiliary_totals``)."""
    verdict = getattr(request, "policy", None)
    use = getattr(verdict, "usage", None)  # set whenever the call was made (a fallback after an invalid answer too)
    if not isinstance(use, dict):
        return []
    return [{"seconds": verdict.seconds, **use}]
