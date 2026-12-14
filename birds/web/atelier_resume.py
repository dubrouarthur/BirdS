"""Recover a private Atelier commit or an interrupted plan after a reload on a different web instance.

Only short-lived pointers and checklist counts go into the existing sealed engine store. Never store
the transcript, prompt, stdout, answer or credentials in the recovery record.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import time

from birds.canvas.gitrepo import GitError
from birds.engine.session import owner_key
from birds.web import atelier_plan

TTL = 900
LEASE = 36  # the worker renews while polling; leave time for a slow runner read
COLLECT_LEASE = 100  # bounded snapshot and upload window, including a replacement worker


class _Busy(Exception):
    pass


def pending_message(lang):
    return ("La connexion à l’Atelier a été coupée. La sauvegarde reste à confirmer. "
            "« Reprendre » vérifie le projet sans relancer les commandes." if lang != "en" else
            "The workspace connection dropped. The save is still unconfirmed. "
            "“Resume” checks the project without running the commands again.")


class Receipt:
    def __init__(self, store, secret, uid, turn):
        self.store = store
        self.owner = owner_key(secret, uid)
        self.user = "user:" + uid
        digest = hmac.new(secret, f"atelier-resume:{uid}:{turn}".encode(), hashlib.sha256).digest()[:16]
        self.id = base64.b32encode(digest).decode().lower().rstrip("=")
        self.started = False
        self.tracked = False
        self.candidate = ""
        self.pending = False
        self.canvas = (None, None)
        self.progress = None

    def begin(self, token, lang):
        try:
            self.store.create_session({"tid": self.id, "owner": self.owner, "kind": "atelier_resume",
                                       "exp": int(time.time()) + TTL, "project": token, "lang": lang})
            self.started = True
        except Exception:  # noqa: BLE001 - optional recovery must not prevent a turn
            pass

    def track(self, ws, engine, task):
        """Keep only pointers. The runner session and credentials are derived again by the server."""
        try:
            from birds.workshop.relay import machine_key

            sync = ws.st["sync"]
            job = {"engine": engine, "task": task, "machine": machine_key(sync["machine"]),
                   "mark": sync["mark"], "head": sync["commit"] or "", "branch": sync["branch"]}
            if ws.st.get("page_layout") in ("auto", "split"):
                job["page_layout"] = ws.st["page_layout"]
            if ws.st.get("max_result") is True:
                job["max_result"] = True
            if ws.st.get("packages") is False:
                job["packages"] = False
            aid, version = self.canvas
            self.store.update_session(self.id, lambda row: {**row, "job": job, "aid": aid, "base": version,
                                                             "recover_after": time.time() + LEASE})
            self.tracked = True
            ws.before_publish = self._candidate
        except Exception:  # noqa: BLE001 - never fail an already launched task for a missing checkpoint
            pass

    def _candidate(self, sha):
        # The worker can die *after* pushing Git but *before* writing the end receipt.
        # This is only a candidate until the remote project's exact head confirms it.
        self.candidate = sha
        try:
            self.store.update_session(self.id, lambda row: {**row, "candidate": sha})
        except Exception:  # noqa: BLE001 - preserve the Git save
            pass

    def _renew(self, seconds):
        def renew(row):
            if row.get("end") or row.get("collecting"):
                raise _Busy
            # Piggyback on lease renewal (including the pre-save renewal). A replacement
            # worker without a live plan must leave the previous checkpoint intact.
            if self.progress is not None:
                row = {**row, "plan": self.progress.snapshot()}
            return {**row, "recover_after": time.time() + seconds}

        try:
            self.store.update_session(self.id, renew)
        except _Busy:
            return False  # another worker already owns the completed snapshot
        except Exception:  # noqa: BLE001 - normal Git saves must survive a receipt store outage
            pass
        return True

    def saving(self):
        if not self._renew(COLLECT_LEASE):
            self.started = False  # do not end another worker's collection
            return False
        return True

    def recover_lost(self, settings, projects, seconds_left) -> tuple[str | None, bool]:
        """A lost output stream cannot attest to a clean run. Give up the live worker's lease
        and use the same guarded collection as a reconnect, now if time allows, later otherwise.
        Return only the recovered head and whether collection is still pending.
        """
        if not self.started or not self.tracked:
            return None, False
        try:
            collect = self._renew(0) and seconds_left >= COLLECT_LEASE
            row = self.resume(settings, projects) if collect else self.read()
            if row and row.get("end"):
                return row.get("head"), False
            self.pending = bool(row)
            return None, self.pending
        finally:
            # Only _resume's successful collector may close this receipt.
            self.started = False

    def _published(self, row, projects):
        """A write may have succeeded even when its reply was lost. Only read Git, never try the write again."""
        token, candidate, job = row.get("project"), row.get("candidate"), row.get("job")
        if (not token or not candidate or not isinstance(job, dict) or not job.get("branch")
                or not isinstance(job.get("head"), str) or candidate == job["head"]):
            return None
        try:
            if hasattr(projects, "published_ref"):
                ref = projects.published_ref(token)
            else:
                repo = projects.open(token)
                ref = projects.owner(token), repo.head_branch(), repo.ref() or ""
        except GitError as exc:
            if exc.code != "store_error":
                return None
            ref = None
        except Exception:  # noqa: BLE001 - an offline archive cannot prove publication
            ref = None
        # A normal end receipt can arrive while we wait for Git. Accept it only for this exact job.
        current = self.read()
        if not current or any(current.get(k) != row.get(k) for k in ("project", "job", "candidate")):
            return None
        row = current
        if ref is None:
            return {**row, "end": False, "head": None}
        owner, branch, head = ref
        if owner != self.user or branch != job["branch"]:
            return None
        if head == candidate:
            if row.get("head"):
                return row if row.get("end") and row["head"] == candidate else None
            return {**row, "end": True, "head": head, "interrupted": True}
        if not row.get("end") and head == job["head"]:
            return row  # the write may still be in flight
        return None

    def recover_publication(self, projects):
        row = self.read()
        if not row or not self.candidate or row.get("candidate") != self.candidate:
            return None, False
        saved = self._published(row, projects)
        self.pending = bool(saved and not saved.get("end"))
        if self.pending:
            self.started = False  # a late Git commit must remain checkable after the live answer ends
        return (saved or {}).get("head"), self.pending

    def resume(self, settings, projects):
        """A reloaded chat may be on another instance. Never start, stop or replace a machine here."""
        row = self.read()
        if row and row.get("candidate") and not row.get("head"):
            return self._published(row, projects)
        if not row or row.get("end") or not row.get("job"):
            return row
        if row.get("recover_after", 0) > time.time():
            return row
        try:
            return self._resume(row, settings, projects)
        except Exception:  # noqa: BLE001 - an unavailable VM or storage can be retried until the receipt expires
            return self.read()

    def _resume(self, row, settings, projects):
        from birds.envs import route
        from birds.workshop import relay, relay_gate
        from birds.workshop.workspace import Target

        from . import atelier_turn

        token, job = row["project"], row["job"]
        if not job["head"] and hasattr(projects, "open_reserved"):
            repo = projects.open_reserved(token, self.user)
        else:
            repo = projects.open(token)
        if projects.owner(token) != self.user:
            return None
        head = repo.ref() or ""
        if repo.head_branch() != job["branch"] or head != job["head"]:
            return None  # never substitute or overwrite someone else's edit
        if row.get("recover_after", 0) > time.time():
            return row
        # A receipt recovers only the VM originally used, even after a project setting changes.
        key = atelier_turn.project_key(settings.signing_secret, token, packages=job.get("packages", True))
        manager = atelier_turn.manager_for(settings)
        # A sealed receipt can collect a specific result after a downgrade, never start another Max job.
        if not manager:
            return None
        target = manager.peek(self.user, key, max_result=True) if job.get("max_result") is True else manager.peek(self.user, key)
        if not target or not target.ready or relay.machine_key(target.url) != job["machine"]:
            return None
        machine = Target(target.url, target.token, machine=target.url)
        health = atelier_turn.runner.health(machine)
        if not health:
            return row
        if (not health.get("ready") or health.get("network") != "isolated"
                or health.get("sessions") != "separated" or health.get("bird_relay") != relay_gate.VERSION):
            return None
        state = {"sync": {"machine": target.url, "mark": job["mark"], "commit": job["head"],
                          "branch": job["branch"]}, "recover_owner": self.user, "page_layout": job.get("page_layout", ""),
                 "tasks": {job["task"]: {"status": "running", "read": 0}}}
        ws = atelier_turn.Workspace(lambda: machine, session=route.session_for(
            settings.signing_secret, self.user, key + job["engine"]),
            store=projects, token=token, state=state, lang=row["lang"])
        # No output is replayed. A live process must always be allowed to finish first.
        info = ws.read(job["task"], offset=0, limit=1)
        if info.get("status") not in {"done", "timed_out", "stopped"}:
            return row

        def claim(current):
            if (current.get("end") or current["exp"] <= time.time() or current["owner"] != self.owner
                    or current.get("job") != job or current.get("project") != token
                    or current.get("candidate") != row.get("candidate")
                    or current.get("recover_after", 0) > time.time()):
                raise _Busy
            return {**current, "collecting": True, "recover_after": time.time() + COLLECT_LEASE}

        # Acquire the right to collect with a compare-and-swap against the owner and competing reloads.
        self.store.update_session(self.id, claim)
        ws.before_publish = self._candidate
        result = ws.harvest("Bird Atelier")
        head = result.sha if result else None
        self.started = True
        self.end(head, row.get("aid"), row.get("base"), True)
        return self.read()

    def end(self, head, aid, version, failed, *, incomplete=False):
        if self.started:
            try:
                # Polling can fail after a plan update and before the next lease renewal.
                latest = {"plan": self.progress.snapshot()} if self.progress is not None else {}
                self.store.update_session(self.id, lambda row: {**row, **latest, "end": True, "head": head,
                                                                "aid": aid, "base": version, "failed": failed,
                                                                "incomplete": incomplete})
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
            if not self.started:
                return False
            row, _, revoked = self.store.load_session(self.id)
            if not revoked and row.get("job") and row.get("recover_after", 0) < time.time() + LEASE / 2:
                self._renew(LEASE)
            return revoked
        except Exception:  # noqa: BLE001 - rely on the local cancel flag and deadline
            return False

    def events(self, row, projects):
        from . import canvas_web, canvas_work

        # A newer version, deleted project or changed ownership must never be shown
        # as this turn's result. The normal project/history controls remain available.
        token, head, lang = row["project"], row.get("head"), row["lang"]
        fr = lang != "en"
        if not head and row.get("candidate") and row.get("end"):
            # A normal chat reload can come directly from read(), without an explicit project check.
            row = self._published(row, projects)
            if not row or not row.get("head"):
                return []
            head = row["head"]
        if not head:
            return self._plan_only(row, projects)
        try:
            repo = projects.open(token)
            if projects.owner(token) != self.user or repo.ref() != head:
                return []
            branch = repo.head_branch()
            if row.get("job") and row["job"]["branch"] != branch:
                return []
            files = canvas_work._tree_text(repo)
            doc = canvas_work.page_doc(files, lang=lang) or canvas_work.files_doc(files, lang)
            # Stop and expiry can race a slow file read, including an explicit recovery check.
            current = self.read()
            if (not current or current.get("project") != token or current.get("job") != row.get("job")
                    or (current.get("head") or current.get("candidate")) != head
                    or projects.owner(token) != self.user or repo.ref() != head or repo.head_branch() != branch):
                return []
            project = {"id": token, "head": head, "branch": branch,
                       "name": projects.meta(token).get("name") or "Projet"}
        except Exception:  # noqa: BLE001
            return []
        events = [{"type": "project", "id": token, "head": head}]
        if doc and row.get("aid"):
            events.append({"type": "canvas", "phase": "final", "kind": "code", "aid": row["aid"],
                           "base": row.get("base"), "doc": canvas_web.public(doc), "project": project})
        text = ("Version enregistrée récupérée depuis le projet." if fr else
                "Recovered the saved version from your project.")
        if row.get("collecting") or row.get("interrupted"):
            text += (" La fin de la tâche n’a pas pu être confirmée. Vérifiez le résultat." if fr else
                     " Task completion could not be confirmed. Please check the result.")
        elif row.get("failed"):
            text += " La tâche a été interrompue." if fr else " The task was interrupted."
        elif row.get("incomplete"):
            text += (" Au moins une étape n’a pas abouti. Vérifiez le résultat." if fr else
                     " At least one step did not complete successfully. Check the result.")
        partial = any(row.get(k) for k in ("collecting", "interrupted", "failed", "incomplete"))
        return events + _answer(text, lang, atelier_plan.Progress.restore(row), partial)

    def _plan_only(self, row, projects):
        """No publication. Offer a manual follow-up on an existing, unchanged project only."""
        job = row.get("job")
        plan = atelier_plan.Progress.restore(row)
        if (row.get("end") is not True or row.get("candidate") or not plan or not plan.open
                or not any(row.get(k) is True for k in ("failed", "incomplete", "interrupted"))
                or not isinstance(job, dict) or not job.get("head") or not job.get("branch")):
            return []
        token, lang = row["project"], row["lang"]
        try:
            repo = projects.open(token)
            # Recheck the sealed receipt after a potentially slow fetch. An expired or revoked plan
            # cannot authorize a suggestion, even if the branch still points to the original commit.
            if (self.read() != row or projects.owner(token) != self.user
                    or repo.head_branch() != job["branch"] or repo.ref() != job["head"]):
                return []
        except Exception:  # noqa: BLE001 - a missing project or an uncertain base cannot be resumed
            return []
        text = ("The task stopped. The saved project is unchanged. No commands were run again." if lang == "en" else
                "La tâche s’est interrompue. La version enregistrée du projet est inchangée. "
                "Aucune commande n’a été relancée.")
        return _answer(text, lang, plan, True)


def _answer(text, lang, plan, partial):
    final = {"type": "final"}
    events = []
    if plan and plan.open:
        text += " " + plan.notice(lang)
        partial = True
        # The browser only reads events after final when they are announced as pending.
        final["pending"] = ["suggestions"]
        events.append({"type": "suggestions", "items": [atelier_plan.resume_chip(lang)], "source": "harness"})
    return [{"type": "answer", "content": text, "stop_reason": "interrupted" if partial else "answer"},
            final, *events, {"type": "done"}]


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
