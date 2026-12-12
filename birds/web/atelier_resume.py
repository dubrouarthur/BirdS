"""Recover a private Atelier commit after a reload on a different web instance.

Only a short-lived pointer goes into the existing sealed engine store. Never store
the transcript, prompt, stdout, answer or credentials in the recovery record.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import time

from birds.engine.session import owner_key

TTL = 900


class Receipt:
    def __init__(self, store, secret, uid, turn):
        self.store = store
        self.owner = owner_key(secret, uid)
        self.user = "user:" + uid
        digest = hmac.new(secret, f"atelier-resume:{uid}:{turn}".encode(), hashlib.sha256).digest()[:16]
        self.id = base64.b32encode(digest).decode().lower().rstrip("=")
        self.started = False

    def begin(self, token, lang):
        try:
            self.store.create_session({"tid": self.id, "owner": self.owner, "kind": "atelier_resume",
                                       "exp": int(time.time()) + TTL, "project": token, "lang": lang})
            self.started = True
        except Exception:  # noqa: BLE001 - optional recovery must not prevent a turn
            pass

    def end(self, head, aid, version, failed):
        if self.started:
            try:
                self.store.update_session(self.id, lambda row: {**row, "end": True, "head": head,
                                                                "aid": aid, "base": version, "failed": failed})
            except Exception:  # noqa: BLE001 - the Git save already stands
                pass

    def read(self):
        try:
            row, _, revoked = self.store.load_session(self.id)
            if (row.get("kind") == "atelier_resume" and row["owner"] == self.owner
                    and row["exp"] > time.time() and not revoked):
                return row
        except Exception:  # noqa: BLE001 - missing or unreadable
            pass
        return None

    def stop(self):
        row = self.read()
        if not row or row.get("end"):
            return False
        try:
            self.store.revoke(self.id)
            return True
        except Exception:  # noqa: BLE001
            return False

    def stopped(self):
        try:
            return self.started and self.store.load_session(self.id)[2]
        except Exception:  # noqa: BLE001 - rely on the local cancel flag and deadline
            return False

    def events(self, row, projects):
        from . import canvas_web, canvas_work

        # A newer version, deleted project or changed ownership must never be shown
        # as this turn's result. The normal project/history controls remain available.
        token, head, lang = row["project"], row.get("head"), row["lang"]
        fr = lang != "en"
        if not head:
            return []
        try:
            repo = projects.open(token)
            if projects.owner(token) != self.user or repo.ref() != head:
                return []
            files = canvas_work._tree_text(repo)
            doc = canvas_work.page_doc(files, lang=lang) or canvas_work.files_doc(files, lang)
            if repo.ref() != head:
                return []
            project = {"id": token, "head": head, "branch": repo.head_branch(),
                       "name": projects.meta(token).get("name") or "Projet"}
        except Exception:  # noqa: BLE001
            return []
        events = [{"type": "project", "id": token, "head": head}]
        if doc and row.get("aid"):
            events.append({"type": "canvas", "phase": "final", "kind": "code", "aid": row["aid"],
                           "base": row.get("base"), "doc": canvas_web.public(doc), "project": project})
        text = ("Version enregistrée récupérée depuis le projet." if fr else
                "Recovered the saved version from your project.")
        if row.get("failed"):
            text += " La tâche a été interrompue." if fr else " The task was interrupted."
        return [*events, {"type": "answer", "content": text, "stop_reason": "answer"},
                {"type": "final"}, {"type": "done"}]


def for_request(request, turn):
    from . import accounts

    if not re.fullmatch(r"[a-zA-Z0-9_-]{22}", turn or ""):
        return None
    state = request.app.state
    user = accounts.current_user(request)
    store = state.engine["store"]
    if user and store and getattr(store, "ring", None):
        return Receipt(store, state.settings.signing_secret, user.id, turn)
    return None
