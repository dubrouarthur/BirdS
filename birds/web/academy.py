"""Bird Academy: pages and API (docs/ACADEMY.md § 3, § 6).

Pages (``/academie/…`` in French, ``/en/academy/…`` in English) all return the one shell ``static/academy/shell.html``
with the language set by the address, the page's title and a readable ``<noscript>`` copy of its text; the shell's
modules draw the rest. The server grades each course quiz and signs its pass receipt. A public certificate covers
either one passed course or all eight. Earlier certificates retain the score of the retired final exam. The progress API can
save lesson marks and pass receipts for an account, never the answers or the learner's name.
"""

from __future__ import annotations

import hmac
import html
import json
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import academy_cert as cert
from . import accounts, assets, quota
from .academy_content import ID, QUIZ_PASS, QUIZ_SIZE, Content, content

SHELL = assets.STATIC_DIR / "academy" / "shell.html"
MAX_BODY = 16 * 1024
TOKEN_PATH = re.compile(r"^[A-Za-z0-9_-]{8,4000}\.[A-Za-z0-9_-]{8,64}$")
PLEDGES = ("verifier", "sources", "donnees", "juste-taille", "sobriete", "humain", "transparence", "inclusion",
           "apprendre", "partager")  # fmt: skip
WORDS = {
    "fr": {"home": "/academie", "exam": "examen", "cert": "certificat", "glossary": "glossaire",
           "title": "Bird Academy", "tagline": "Comprendre l'IA, bien l'utiliser, savoir ce qu'elle consomme.",
           "noscript": "Les exercices, les quiz et le certificat demandent JavaScript ; le texte des leçons reste lisible ici.",
           "exam_t": "Bilan des parcours", "cert_t": "Certificat", "glossary_t": "Glossaire", "soon": "bientôt",
           "goal": "Objectif", "takeaways": "Points clés"},
    "en": {"home": "/en/academy", "exam": "exam", "cert": "certificate", "glossary": "glossary",
           "title": "Bird Academy", "tagline": "Understand AI, use it well, know what it consumes.",
           "noscript": "Exercises, quizzes and the certificate need JavaScript; the lessons' text stays readable here.",
           "exam_t": "Course review", "cert_t": "Certificate", "glossary_t": "Glossary", "soon": "coming soon",
           "goal": "Goal", "takeaways": "Key takeaways"},
}  # fmt: skip


class _Seen:
    """Bounded, process-local replay guard. Keep a keyed digest and the original receipt, never the answers."""

    def __init__(self, size: int = 20000):
        self.size, self._d, self._lock = size, OrderedDict(), threading.Lock()

    def record(self, nonce: str, digest: bytes | None, issue: Callable[[], str | None]) -> tuple[bool, str | None]:
        """Allow only exact retries. A legacy unkeyed replay gets no receipt, as before."""
        with self._lock:
            if nonce in self._d:
                previous, receipt = self._d[nonce]
                if previous is None and digest is None:
                    return True, None
                if previous is None or digest is None or not hmac.compare_digest(previous, digest):
                    return False, None
                return True, receipt
            receipt = issue()
            self._d[nonce] = (digest, receipt if digest else None)
            while len(self._d) > self.size:
                self._d.popitem(last=False)
            return True, receipt


def _question_stamp(picked: list[dict], nonce: str, key: bytes) -> str:
    """A changed choice order can silently change a mark even if IDs and lengths still match."""
    content = [(q["id"], q["q"], q["choices"], q["answer"]) for q in picked]
    message = json.dumps([nonce, content], sort_keys=True, ensure_ascii=False).encode()
    return hmac.digest(key, b"quiz-bank:" + message, "sha256").hex()[:32]


def _reserve(store: quota.UpstashStore, key: bytes, identity: bytes, digest: bytes | None) -> tuple[bool, int | None]:
    """Only the first submission can set the issue time. Never send choices, account IDs or names to Redis.

    One atomic SET NX with expiry, then read the winning claim. A lost acknowledgement can be
    retried on any instance. Verify the claim independently of the transport before issuing a receipt.
    """
    name = "academy:v1:" + hmac.digest(key, b"claim:" + identity, "sha256").hex()
    fingerprint = digest.hex() if digest else ""
    now = int(time.time())
    ttl = cert.TICKET_TTL + cert.CLOCK_SKEW + 1
    value = cert.sign({"k": "retry", "id": name, "d": fingerprint, "iat": now}, key)
    created, winner = store.pipeline([["SET", name, value, "EX", ttl, "NX"], ["GET", name]])
    if created is not None and (created != "OK" or winner != value):
        raise ValueError("invalid acknowledgement")
    row = cert.verify(winner, key, kind="retry", ttl=ttl, now=now)
    if row.get("id") != name or not isinstance(row.get("d"), str):
        raise ValueError("invalid claim")
    if not hmac.compare_digest(row["d"], fingerprint):
        return False, None
    # Before submission IDs, a replay could review the correction but never obtain a second receipt.
    return True, row["iat"] if created or digest else None


def _shell(
    lang: str, title: str, desc: str, body: str, *, noindex: bool, alt: str, cert_on: bool, preload: str = ""
) -> HTMLResponse:
    page = SHELL.read_text(encoding="utf-8")
    base = f"/static/v/{assets.version()}/academy/"
    other = "en" if lang == "fr" else "fr"
    link = (
        f'<link rel="preload" as="fetch" href="{html.escape(base + preload, quote=True)}" crossorigin>'
        if preload
        else ""
    )
    page = (page.replace("__LANG__", lang).replace("__BASE__", base).replace("__STATIC__", base[: -len("academy/")])
            .replace("__PAGE_PRELOAD__", link)
            .replace("__TITLE__", html.escape(title)).replace("__DESC__", html.escape(desc, quote=True))
            .replace("__ROBOTS__", "noindex, nofollow" if noindex else "index, follow")
            .replace("__ALT__", html.escape(alt, quote=True)).replace("__OTHER__", other)
            .replace("__CERT__", "on" if cert_on else "off").replace("__NOSCRIPT__", body))  # fmt: skip
    return HTMLResponse(page, headers={"Cache-Control": "no-cache", "Content-Language": lang})


def _e(text: str) -> str:
    return html.escape(text, quote=False)


def _noscript_home(c: Content, lang: str) -> str:
    w = WORDS[lang]
    rows = []
    for row in c.catalog()["courses"]:
        name = _e(row["title"][lang])
        rows.append(f'<li><a href="{w["home"]}/{row["id"]}">{name}</a></li>' if row["published"]
                    else f"<li>{name} ({w['soon']})</li>")  # fmt: skip
    return f"<h1>{w['title']}</h1><p>{_e(w['tagline'])}</p><ol>{''.join(rows)}</ol><p>{_e(w['noscript'])}</p>"


def _noscript_course(c: Content, cid: str, lang: str) -> str:
    w = WORDS[lang]
    entry = next(e for e in c.plan["courses"] if e["id"] == cid)
    course = c.courses.get(cid)
    items = "".join(f'<li><a href="{w["home"]}/{cid}/{les["id"]}">{_e(les["title"][lang])}</a></li>'
                    for les in (course or {}).get("lessons", []))  # fmt: skip
    return (f"<h1>{_e(entry['title'][lang])}</h1><p>{_e(entry['lead'][lang])}</p>"
            f"{f'<ol>{items}</ol>' if items else '<p>' + w['soon'] + '</p>'}"
            f"<p>{_e(w['noscript'])}</p>")  # fmt: skip


def _noscript_lesson(les: dict, lang: str) -> str:
    w = WORDS[lang]
    out = [f"<h1>{_e(les['title'][lang])}</h1>", f"<p><strong>{w['goal']}</strong> : {_e(les['goal'][lang])}</p>"
           if lang == "fr" else f"<p><strong>{w['goal']}</strong>: {_e(les['goal'][lang])}</p>"]  # fmt: skip
    for sec in les["sections"]:
        out.append(f"<h2>{_e(sec['title'][lang])}</h2>")
        for b in sec["blocks"]:
            if b["kind"] in ("p", "tip", "unesco", "quote"):
                out.append(f"<p>{_e(b['text'][lang])}</p>")
            elif b["kind"] == "list":
                out.append("<ul>" + "".join(f"<li>{_e(x[lang])}</li>" for x in b["items"]) + "</ul>")
            elif b["kind"] == "figure":
                out.append(f"<p><strong>{_e(b['value'][lang])}</strong> {_e(b['caption'][lang])}</p>")
    out.append(
        f"<h2>{w['takeaways']}</h2><ul>" + "".join(f"<li>{_e(x[lang])}</li>" for x in les["takeaways"]) + "</ul>"
    )
    out.append(f"<p>{_e(w['noscript'])}</p>")
    return "".join(out)


def _qr(text: str) -> dict | None:
    """The verification link as QR modules (one SVG path of runs, as the chat's QR card): printed on the certificate."""
    try:
        import segno

        from birds.harness.qrmake import matrix_path

        path, size = matrix_path(segno.make(text, error="m", micro=False))
        return {"path": path, "size": size}
    except Exception:  # noqa: BLE001 - no QR is better than no certificate
        return None


def register(app: FastAPI, s: Any, *, same_origin: Callable[[Request], None], client_ip: Callable[[Request], str],
             api_error: type[Exception], limiter: Any, store: Callable[[], Content] = content) -> None:  # fmt: skip
    """Pages and API of the Academy. ``limiter``: a ``RateLimiter(30)`` of its own; ``store``: the content (tests)."""
    seen = _Seen()
    # Viewing all nine certificates immediately after completing the eight
    # quizzes should not exhaust the budget for quiz requests and issuance.
    verification_budget = accounts.Window(30, 60)

    def key() -> bytes:
        return cert.derive_key(s.signing_secret)

    def submission_id(data: dict) -> str | None:
        if "submission_id" not in data:
            return None
        submission = data["submission_id"]
        if not isinstance(submission, str) or not re.fullmatch("[a-f0-9]{32}", submission):
            raise api_error(400, "bad_submission", "invalid submission ID")
        return submission

    @lru_cache(maxsize=4096)
    def certificate_time(digest: bytes) -> int:
        """Only a keyed digest and an issue time survive a retry. Never cache names or public tokens."""
        return int(time.time())

    def cert_on() -> bool:
        return getattr(s, "signing", "ephemeral") != "ephemeral"

    # Reuse only the active Redis REST client. The Supabase counters do not support SET NX.
    shared = getattr(getattr(app.state, "quota_shared", None), "store", None)
    if not cert_on() or not isinstance(shared, quota.UpstashStore):
        shared = None

    async def reserve(identity: bytes, digest: bytes | None) -> tuple[bool, int | None]:
        try:
            return await run_in_threadpool(_reserve, shared, key(), identity, digest)
        except Exception:
            # A timeout can happen after the write. A local fallback could produce a conflicting grade.
            raise api_error(502, "retry_unavailable", "the submission could not be confirmed, retry it") from None

    def page(request: Request, lang: str, kind: str, cid: str = "", lid: str = "", token: str = "") -> HTMLResponse:
        c = store()
        w = WORDS[lang]
        o = WORDS["en" if lang == "fr" else "fr"]
        title, desc, body, alt = w["title"], w["tagline"], "", o["home"]
        preload = ""
        if kind in ("course", "lesson") and cid in c.courses:
            preload = f"courses/{cid}.json"
        elif kind == "glossary":
            preload = f"glossary-{lang}.json"
        noindex = False
        if kind == "course":
            if cid not in c.plan_ids:
                raise api_error(404, "not_found", "unknown course")
            entry = next(e for e in c.plan["courses"] if e["id"] == cid)
            title, desc = f"{entry['title'][lang]} · {w['title']}", entry["lead"][lang]
            body, alt = _noscript_course(c, cid, lang), f"{o['home']}/{cid}"
        elif kind == "lesson":
            les = c.lesson(cid, lid)
            if les is None:
                raise api_error(404, "not_found", "unknown lesson")
            title, desc = f"{les['title'][lang]} · {w['title']}", les["goal"][lang]
            body, alt = _noscript_lesson(les, lang), f"{o['home']}/{cid}/{lid}"
        elif kind in ("exam", "cert", "glossary"):
            title = f"{w[kind + '_t']} · {w['title']}"
            alt = f"{o['home']}/{o[kind]}"
            noindex = kind == "cert"
        elif kind == "creator":
            title = ("Créez un parcours personnalisé" if lang == "fr" else "Create a custom learning path") + " · Bird Academy"
            desc = ("Choisissez vos cours d’IA et partagez un lien avec votre équipe, sans inscription."
                    if lang == "fr" else "Choose AI courses and share a link with your team, with no signup required.")
            alt = "/en/academy/companies" if lang == "fr" else "/academie/entreprises"
            body = f"<h1>{_e(title)}</h1><p>{_e(desc)}</p><p>{_e(w['noscript'])}</p>"
        elif kind in ("verify", "attestation"):
            if not TOKEN_PATH.match(token):
                # Older printed awards displayed a shortened URL with an ellipsis.
                # A fragment is never sufficient to identify or verify a person.
                if re.fullmatch(r"[A-Za-z0-9._…-]{1,4065}", token):
                    return RedirectResponse(f"{w['home']}/{w['cert']}?link=incomplete", status_code=303,
                                            headers={"Cache-Control": "no-store"})
                raise api_error(404, "not_found", "not a certificate")
            label, route = w["cert_t"], o["cert"]
            if kind == "attestation":
                label, route = ("Attestation partenaire" if lang == "fr" else "Partner attestation"), "attestation"
            title, alt, noindex = f"{label} · {w['title']}", f"{o['home']}/{route}/{token}", True
            body = f"<h1>{label}</h1><p>{_e(w['noscript'])}</p>"
        return _shell(
            lang,
            title,
            desc,
            body or _noscript_home(c, lang),
            noindex=noindex,
            alt=alt,
            cert_on=cert_on(),
            preload=preload,
        )

    def ok_id(value: str) -> str:
        if not ID.match(value or ""):
            raise api_error(404, "not_found", "unknown page")
        return value

    def bind(lang: str):
        def p_home(request: Request):
            return page(request, lang, "home")

        def p_exam(request: Request):
            return page(request, lang, "exam")

        def p_cert(request: Request):
            canonical = f"{WORDS[lang]['home']}/{WORDS[lang]['cert']}"
            if request.url.path.rstrip("/") != canonical:
                return RedirectResponse(canonical, status_code=308)
            return page(request, lang, "cert")

        def p_glossary(request: Request):
            return page(request, lang, "glossary")

        def p_creator(request: Request):
            return page(request, lang, "creator")

        def p_verify(request: Request, token: str):
            return page(request, lang, "verify", token=token)

        def p_attestation(request: Request, token: str):
            return page(request, lang, "attestation", token=token)

        def p_course(request: Request, course: str):
            return page(request, lang, "course", ok_id(course))

        def p_lesson(request: Request, course: str, lesson: str):
            return page(request, lang, "lesson", ok_id(course), ok_id(lesson))

        return p_home, p_exam, p_cert, p_glossary, p_verify, p_attestation, p_course, p_lesson, p_creator

    for lang, w in WORDS.items():
        home = w["home"]
        p_home, p_exam, p_cert, p_glossary, p_verify, p_attestation, p_course, p_lesson, p_creator = bind(lang)
        opts = {"methods": ["GET", "HEAD"], "include_in_schema": False, "response_class": HTMLResponse}
        app.add_api_route(home, p_home, **opts)
        app.add_api_route(home + "/", p_home, **opts)
        app.add_api_route(f"{home}/{w['exam']}", p_exam, **opts)
        app.add_api_route(f"{home}/{w['cert']}", p_cert, **opts)
        app.add_api_route(f"{home}/{w['cert']}s", p_cert, **opts)
        app.add_api_route(f"{home}/attestation", p_cert, **opts)
        app.add_api_route(f"{home}/{'entreprises' if lang == 'fr' else 'companies'}", p_creator, **opts)
        app.add_api_route(f"{home}/{w['glossary']}", p_glossary, **opts)
        app.add_api_route(f"{home}/{w['cert']}/{{token}}", p_verify, **opts)
        app.add_api_route(f"{home}/attestation/{{token}}", p_attestation, **opts)
        app.add_api_route(f"{home}/{{course}}", p_course, **opts)
        app.add_api_route(f"{home}/{{course}}/{{lesson}}", p_lesson, **opts)

    # ------------------------------------------------------------------ API

    def guard(request: Request) -> None:
        same_origin(request)
        if not limiter.allow(client_ip(request)):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")

    async def body_of(request: Request, limit: int = MAX_BODY) -> dict:
        declared = request.headers.get("content-length")
        if declared and declared.isdecimal() and (len(declared) > 10 or int(declared) > limit):
            raise api_error(413, "too_large", "request body too large")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > limit:
                raise api_error(413, "too_large", "request body too large")
            raw.extend(chunk)
        try:
            data = json.loads(raw or b"{}")
        except (ValueError, RecursionError) as exc:
            raise api_error(400, "bad_json", "the body is not JSON") from exc
        if not isinstance(data, dict):
            raise api_error(400, "bad_json", "the body is a JSON object")
        return data

    from . import academy_programs, academy_progress

    academy_progress.register(app, s, same_origin=same_origin, api_error=api_error, store=store, body_of=body_of)
    academy_programs.register(app, s, same_origin=same_origin, client_ip=client_ip, api_error=api_error,
                              store=store, body_of=body_of, qr=_qr)

    def serve(scope: str, picked: list[dict], member=None) -> dict:
        rnd = secrets.SystemRandom()
        perms = []
        out = []
        for q in picked:
            order = list(range(len(q["choices"])))
            rnd.shuffle(order)
            perms.append(order)
            out.append({"id": q["id"], "q": q["q"], "choices": [q["choices"][i] for i in order]})
        issued = int(time.time())
        payload = {"k": "ticket", "c": scope, "q": [q["id"] for q in picked], "o": perms,
                   "iat": issued, "x": secrets.token_urlsafe(9)}  # fmt: skip
        payload["bank"] = _question_stamp(picked, payload["x"], key())
        if member is not None:
            payload["u"] = academy_progress.account_tag(s.signing_secret, member.id)
        ticket = cert.sign(payload, key())
        return {"questions": out, "ticket": ticket, "expires": issued + cert.TICKET_TTL}

    def grade(c: Content, scope: str, data: dict) -> tuple[int, int, list[dict], dict]:
        try:
            t = cert.verify(str(data.get("ticket") or ""), key(), kind="ticket", ttl=cert.TICKET_TTL)
        except cert.BadToken as exc:
            raise api_error(400, "bad_ticket", f"this quiz cannot be graded ({exc.reason}): start it again") from exc
        if t.get("c") != scope:
            raise api_error(400, "bad_ticket", "this ticket belongs to another quiz")
        answers = data.get("answers")
        ids, perms = t.get("q") or [], t.get("o") or []
        if len(ids) != QUIZ_SIZE or len(perms) != QUIZ_SIZE or len(set(ids)) != QUIZ_SIZE:
            raise api_error(400, "bad_ticket", "this quiz changed since it was served: start it again")
        if not isinstance(answers, list) or len(answers) != len(ids):
            raise api_error(400, "bad_answers", "one answer per question")
        index = {q["id"]: q for q in c.banks[scope]}
        if "bank" in t:
            current = [index[qid] for qid in ids if qid in index]
            if t["bank"] != _question_stamp(current, t["x"], key()):
                raise api_error(409, "quiz_changed", "the questions changed, retry with the original version")
        score, details = 0, []
        for qid, perm, ans in zip(ids, perms, answers, strict=True):
            q = index.get(qid)
            if q is None or sorted(perm) != list(range(len(q["choices"]))):
                raise api_error(400, "bad_ticket", "this quiz changed since it was served: start it again")
            right = perm.index(q["answer"])
            chosen = ans if isinstance(ans, int) and not isinstance(ans, bool) and 0 <= ans < len(perm) else None
            ok = chosen == right
            score += ok
            details.append({"id": qid, "ok": ok, "chosen": chosen, "answer": right, "why": q["why"]})
        return score, len(ids), details, t

    @app.get("/api/academy/quiz/{course}", include_in_schema=False)
    def quiz_get(request: Request, course: str):
        guard(request)
        c = store()
        if not ID.match(course) or not c.quiz_open(course):
            raise api_error(404, "not_found", "no quiz for this course yet")
        # Cover the full course before drawing the remaining questions. Keep
        # the lesson order out of the quiz and never ask the same item twice.
        rnd = secrets.SystemRandom()
        groups = {lesson["id"]: [] for lesson in c.courses[course]["lessons"]}
        for question in c.banks[course]:
            if question["lesson"] in groups:
                groups[question["lesson"]].append(question)
        if not groups or len(groups) > QUIZ_SIZE or not all(groups.values()):
            raise api_error(503, "quiz_unavailable", "the course quiz is incomplete")
        picked = [rnd.choice(group) for group in groups.values()]
        chosen = {question["id"] for question in picked}
        rest = [q for group in groups.values() for q in group if q["id"] not in chosen]
        if len(rest) < QUIZ_SIZE - len(picked):
            raise api_error(503, "quiz_unavailable", "the course quiz is incomplete")
        picked += rnd.sample(rest, QUIZ_SIZE - len(picked))
        rnd.shuffle(picked)
        return {**serve(course, picked, accounts.current_user(request)), "pass": QUIZ_PASS}

    @app.post("/api/academy/quiz/{course}", include_in_schema=False)
    async def quiz_post(request: Request, course: str):
        guard(request)
        data = await body_of(request)
        c = store()
        if not ID.match(course) or not c.quiz_open(course):
            raise api_error(404, "not_found", "no quiz for this course yet")
        score, total, details, t = grade(c, course, data)
        passed = total > 0 and score / total >= QUIZ_PASS
        digest = account = None
        if submission := submission_id(data):
            if any(d["chosen"] is None for d in details):
                raise api_error(400, "bad_answers", "one choice per question")
            # The ticket also binds the account at start. Do not retain the ID or the answer vector.
            message = json.dumps([data["ticket"], submission, data["answers"]]).encode()
            digest = hmac.digest(key(), b"quiz-retry:" + message, "sha256")
        if digest or (passed and t.get("u")):
            member = await run_in_threadpool(accounts.current_user, request)
            if member:
                account = academy_progress.account_tag(s.signing_secret, member.id)
            if digest and account != t.get("u"):
                raise api_error(409, "account_changed", "resume with the account that started this quiz")

        def issue(issued: int | None = None) -> str | None:
            if not passed:
                return None
            receipt = {"k": "course", "c": course, "s": score, "n": total, "iat": issued or int(time.time())}
            if account and account == t.get("u"):
                receipt["u"] = account
            return cert.sign(receipt, key())

        nonce = str(t.get("x"))
        if shared is not None:
            allowed, issued = await reserve(b"quiz:" + nonce.encode(), digest)
            receipt = issue(issued) if issued is not None else None
        else:
            allowed, receipt = seen.record(nonce, digest, issue)
        if not allowed:
            raise api_error(409, "already_graded", "this quiz was submitted with different data")
        out = {"score": score, "total": total, "passed": bool(receipt), "explanations": details}
        if receipt:
            out["receipt"] = receipt
        elif passed:
            out["note"] = "already_graded"
        return out

    @app.post("/api/academy/certificate", include_in_schema=False)
    async def certificate_post(request: Request):
        guard(request)
        data = await body_of(request)
        if not cert_on():
            raise api_error(503, "certificate_unavailable", "certificates are not available on this instance")
        c = store()
        # Only an explicit, published course ID selects the single-course path.
        # Omitting it always means all eight quizzes, even if one receipt was supplied.
        course = data.get("course")
        if "course" in data:
            if not isinstance(course, str) or course not in c.plan_ids or not c.quiz_open(course):
                raise api_error(400, "bad_course", "choose a published course")
            scope, required = "course", [course]
        else:
            if not c.certificate_open or len(set(c.plan_ids)) != 8:
                raise api_error(409, "certificate_closed", "the full certificate requires all eight quizzes")
            scope, required = "final", c.plan_ids
        try:
            name = cert.normalize_name(data.get("name"))
        except ValueError as exc:
            raise api_error(400, str(exc), "a name of 2 to 60 letters, without control characters") from exc
        k = key()
        receipts = data.get("receipts")
        if not isinstance(receipts, list) or len(receipts) > len(required):
            raise api_error(400, "bad_receipts", "one receipt per course")
        scores = {}
        for receipt in receipts:
            try:
                passed = cert.verify(receipt, k, kind="course", ttl=cert.RECEIPT_TTL)
            except cert.BadToken as exc:
                raise api_error(400, "bad_receipt", f"a course receipt is not valid ({exc.reason})") from exc
            cid, score = passed.get("c"), passed.get("s")
            if cid in required and cert.valid_quiz_score(passed, QUIZ_SIZE, QUIZ_PASS):
                scores[cid] = score
        missing = [cid for cid in required if cid not in scores]
        if missing:
            raise api_error(400, "courses_missing", "pass each required course quiz", missing=missing)
        pledges = data.get("pledges") or []
        if (
            not isinstance(pledges, list)
            or len(pledges) > 3
            or any(p not in PLEDGES for p in pledges)
            or len(set(pledges)) != len(pledges)
        ):
            raise api_error(400, "bad_pledges", "up to three pledges of the list")
        lang = "en" if data.get("lang") == "en" else "fr"
        issued = int(time.time())
        if submission := submission_id(data):
            # Revalidate every receipt above, then deterministically sign the same claim with the same time.
            message = json.dumps([submission, name, lang, required, receipts, pledges]).encode()
            digest = hmac.digest(k, b"cert-retry:" + message, "sha256")
            if shared is not None:
                allowed, issued = await reserve(b"cert:" + digest, digest)
                if not allowed or issued is None:
                    raise api_error(502, "retry_unavailable", "the certificate could not be confirmed, retry it")
            else:
                issued = certificate_time(digest)
        # Sign only the public result. No receipt, subject tag or old exam field enters the token.
        token = cert.sign(
            {
                "k": "cert",
                "scope": scope,
                "n": name,
                "l": lang,
                "s": sum(scores.values()),
                "t": QUIZ_SIZE * len(required),
                "iat": issued,
                "c": required,
                "p": pledges,
            },
            k,
        )
        sid = cert.short_id(token, k)
        path = f"{WORDS[lang]['home']}/{WORDS[lang]['cert']}/{token}"
        return JSONResponse({"token": token, "id": sid, "url": path, "scope": scope, "course": course})

    @app.get("/api/academy/certificate/{token}", include_in_schema=False)
    def certificate_get(request: Request, token: str):
        same_origin(request)
        if not verification_budget.allow(quota.network(client_ip(request))):
            raise api_error(429, "rate_limited", "too many requests, wait a minute")
        if not cert_on():
            return JSONResponse({"valid": False, "reason": "unavailable"}, status_code=503)
        k = key()
        try:
            p = cert.verify(token, k, kind="cert")
        except cert.BadToken as exc:
            return {"valid": False, "reason": exc.reason}
        sid = cert.short_id(token, k)
        if sid in cert.revoked_ids(os.environ.get("BIRD_ACADEMY_REVOKED")):
            return {"valid": False, "reason": "revoked", "id": sid}
        c = store()
        titles = {e["id"]: e["title"] for e in c.plan["courses"]}
        lang = "en" if p.get("l") == "en" else "fr"
        url = cert.public_url(request.base_url, f"{WORDS[lang]['home']}/{WORDS[lang]['cert']}/{token}")
        # Version-one certificates had no scope and displayed the separate exam score.
        scope = p.get("scope", "final")
        return {"valid": True, "url": url, "qr": _qr(url), "id": sid, "name": p.get("n"), "lang": p.get("l"),
                "scope": scope, "course": p["c"][0] if scope == "course" else None, "legacy_exam": "scope" not in p,
                "date": time.strftime("%Y-%m-%d", time.gmtime(p["iat"])), "score": p.get("s"), "total": p.get("t"),
                "courses": [{"id": cid, "title": titles.get(cid, {"fr": cid, "en": cid})} for cid in p.get("c", [])],
                "pledges": [x for x in p.get("p", []) if x in PLEDGES]}  # fmt: skip
