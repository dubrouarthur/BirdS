"""The record and the alert of a usage-policy incident (birds/harness/policy.py, birds/web/policy_turn.py).

Where an incident goes:

1. **Bird's database** (Supabase, ``bird.policy_incidents``, deploy/supabase/migrations/20261218090000_policy_incidents
   .sql) through the service-only function ``public.bird_incident``. The team reads it in the console (/admin, tab
   « Incidents »). Minimal: the category, the surface, the mode, an account id or an API key id or a visitor's daily
   fingerprint, never an IP address nor a conversation; for the severe tier only, a 400-character excerpt sealed by
   Bird's server (``crypto.seal``, kind ``incident``: the database alone cannot read it). Kept 90 days, the excerpt
   30 days, the fingerprint 48 hours.
2. **An e-mail to the team**, for the severe tier only, at once: Resend's HTTPS API with ``BIRD_RESEND_API_KEY`` to
   ``BIRD_INCIDENT_TO`` (default: ``BIRD_CONTACT_TO``, then the first ``BIRD_ADMIN_EMAILS``), through Bird's egress
   guard. Its own hourly budget (an incident wave never uses the contact form's), one per incident id
   (``Idempotency-Key``). **Never the request's words**: the category, the severity, the surface, the mode, the time
   and the console's link. A mailbox is outside Bird's retention and sealing.

Bird says « the team has been notified » only on a confirmed receipt (a UUID from the store) or an accepted e-mail
(birds/web/policy_turn.py). Nothing personal is logged.
"""

from __future__ import annotations

import time
from uuid import UUID

from .contact import DEFAULT_FROM, RESEND_URL, TIMEOUT_S, ResendMailer
from .webinar import EMAIL

MAILS_PER_HOUR = 60  # this mailer's own budget, separate from the contact form's
STATUSES = ("open", "reviewed", "actioned", "dismissed")
CATEGORY_WORDS = {
    "attack": ("tentative de détournement de Bird", "attempt to subvert Bird"),
    "child_exploitation": ("contenu sexuel impliquant un mineur", "sexual content involving a minor"),
    "severe_weapons": ("arme capable de tuer en masse", "weapon able to kill many people"),
}
SURFACE_WORDS = {
    "chat": ("chat", "chat"), "api": ("API", "API"), "ms365": ("Microsoft 365", "Microsoft 365"),
    "steer": ("message à une tâche en cours", "message to a running task"),
    "note": ("consigne à une équipe en cours", "instruction to a running team"),
}  # fmt: skip


def _uuid(value) -> str | None:
    try:
        return str(UUID(str(value))) if value is not None else None
    except ValueError:
        return None


class SupabaseIncidents:
    """``public.bird_incident(op text, args jsonb)`` over PostgREST with the secret key (service role)."""

    def __init__(self, url: str, key: str, *, client=None, timeout: float = TIMEOUT_S):
        if not url.lower().startswith("https://") or not key:
            raise ValueError("the incident store needs an https URL and a secret key")
        self.url, self._key, self.timeout = url.rstrip("/"), key, timeout
        self._client = client

    def __repr__(self) -> str:  # never the key
        return "SupabaseIncidents()"

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False)
        return self._client

    def call(self, op: str, args: dict, *, timeout: float | None = None):
        r = self._http().post(
            self.url + "/rest/v1/rpc/bird_incident",
            json={"op": op, "args": args},
            headers={"apikey": self._key, "Authorization": f"Bearer {self._key}"},
            timeout=timeout or self.timeout,
        )
        if r.status_code != 200:
            raise RuntimeError(f"store answered {r.status_code}")
        return r.json()

    def add(self, row: dict, *, timeout: float | None = None) -> dict:
        """The receipt ``{"id", "hits", "new"}``; raises unless the store confirmed a UUID (never a guess)."""
        out = self.call("add", row, timeout=timeout)
        iid = _uuid(out.get("id")) if isinstance(out, dict) and out.get("ok") is True else None
        if iid is None or iid != str(out.get("id")).lower():
            raise RuntimeError("unconfirmed incident")
        hits = out.get("hits")
        return {"id": iid, "hits": hits if type(hits) is int and hits >= 1 else 1, "new": out.get("new") is not False}

    def mailed(self, iid: str) -> None:
        self.call("mailed", {"id": iid})

    def list(self, lim: int = 50, off: int = 0, status: str | None = None, category: str | None = None) -> dict:
        args = {"lim": max(1, min(int(lim), 200)), "off": max(0, int(off))}
        if status in STATUSES:
            args["status"] = status
        if category in CATEGORY_WORDS:
            args["category"] = category
        return self.call("list", args)

    def count(self) -> dict:
        return self.call("count", {})

    def review(self, iid: str, status: str) -> bool:
        if status not in STATUSES or _uuid(iid) is None:
            raise ValueError("bad review")
        out = self.call("review", {"id": _uuid(iid), "status": status})
        return isinstance(out, dict) and out.get("ok") is True

    def excerpt(self, iid: str) -> dict | None:
        out = self.call("excerpt", {"id": _uuid(iid)})
        return out if isinstance(out, dict) and out.get("ok") is True else None


class IncidentMailer(ResendMailer):
    """The team's alert for a severe incident: never the request's words, its own hourly budget."""

    def __repr__(self) -> str:  # never the key nor the team's address
        return "IncidentMailer()"

    def alert(self, incident: dict, iid: str | None) -> bool:
        """True when Resend accepted the e-mail. Never raises. ``incident``: category, severity, surface, mode."""
        if not self._room():
            return False
        cat = incident.get("category")
        words = CATEGORY_WORDS.get(cat, ("incident", "incident"))[0]
        surface = SURFACE_WORDS.get(incident.get("surface"), ("?", "?"))[0]
        when = time.strftime("%d/%m/%Y %H:%M UTC", time.gmtime())
        lines = [
            "Bird a refusé une demande qui va contre sa politique d'utilisation.",
            "",
            f"Catégorie : {words}",
            f"Gravité : {'grave' if incident.get('severity') == 'grave' else 'signalement'}",
            f"Surface : {surface}",
            f"Mode : {incident.get('mode') or '—'}",
            f"Détecté par : {'le modèle' if incident.get('detector') == 'model' else 'le filet de secours'}",
            f"Heure : {when}",
            "",
            "Le texte de la demande n'est jamais envoyé par e-mail. Pour le relire : console Bird, /admin#incidents.",
        ]
        body = {"from": self.sender, "to": [self._to], "subject": f"Bird · incident grave : {words}"[:150],
                "text": "\n".join(lines)}  # fmt: skip
        headers = {"Authorization": f"Bearer {self._key}", "User-Agent": "Bird-incident/1"}
        if iid:
            headers["Idempotency-Key"] = f"bird-incident-{iid}"
        try:
            self._check()
            r = self._http().post(RESEND_URL, json=body, headers=headers, timeout=self.timeout)
        except Exception:  # noqa: BLE001 - blocked, unreachable or slow: the row stays in the console
            return False
        return 200 <= r.status_code < 300


def store_from(s):
    try:
        if getattr(s, "supabase_url", None) and getattr(s, "supabase_secret_key", None):
            return SupabaseIncidents(s.supabase_url, s.supabase_secret_key)
    except ValueError:
        return None
    return None


def mailer_from(s):
    """Resend when ``BIRD_RESEND_API_KEY`` is set, to ``BIRD_INCIDENT_TO``, ``BIRD_CONTACT_TO`` or the first admin."""
    key = getattr(s, "resend_api_key", None)
    to = (getattr(s, "incident_to", None) or getattr(s, "contact_to", None)
          or next(iter(getattr(s, "admin_emails", ()) or ()), None))  # fmt: skip
    if not key or not to or not EMAIL.match(to.strip().lower()):
        return None
    try:
        return IncidentMailer(key, to.strip().lower(), getattr(s, "contact_from", None) or DEFAULT_FROM,
                              per_hour=MAILS_PER_HOUR)  # fmt: skip
    except ValueError:
        return None


def mount(app, s) -> None:
    """The incident store, the team's mailer and the data keyring that seals a severe excerpt, on ``app.state``."""
    from .workspace import crypto

    app.state.incident_store = store_from(s)
    app.state.incident_mailer = mailer_from(s)
    app.state.incident_ring = crypto.Keyring.from_env()
