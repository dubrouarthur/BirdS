"""Check the saved web entry with the private Atelier's browser before reporting completion.

The checker sees the same bounded web files as the preview, in a separate session. The private
chat can display the resulting images, never project code or a page's own error text.
"""
from __future__ import annotations

import logging
import posixpath
import time
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from birds.canvas import code, pagecheck

_LOG = logging.getLogger("birds.pagecheck")


def layout(request):
    """Only the current user can request a particular file structure. Keep imported repositories untouched."""
    from birds.canvas import webfiles

    messages = getattr(request, "messages", None) or []
    last = messages[-1] if messages and isinstance(messages[-1], dict) else {}
    words = last.get("content") if last.get("role") == "user" else None
    if not isinstance(words, str) or not words.strip() or getattr(request, "repo", None):
        return ""
    if webfiles.single_file(words):
        return "single"
    return "split" if webfiles.separate(words) else "auto"


class _Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = set()

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "script":
            url = props.get("src")
        elif tag == "link" and "stylesheet" in (props.get("rel") or "").lower().split():
            url = props.get("href")
        else:
            return
        if not url:
            return
        try:
            link = urlsplit(url.strip())
        except ValueError:
            return
        if not link.scheme and not link.netloc and link.path:
            self.refs.add(unquote(link.path))


def _resources(doc):
    files = code.files_of(doc)
    entry, present = files[0], {f["name"] for f in files if f["text"].strip()}
    folder = posixpath.dirname(entry["name"])
    parser = _Assets()
    parser.feed(entry["text"])
    parser.close()
    linked = {posixpath.normpath(posixpath.join(folder, ref)).lstrip("/") for ref in parser.refs}
    return linked - present


def _document(repo, head, lang):
    """Bound reads to the web files of the exact Git revision. Ignore data, secrets and binary assets."""
    from birds.canvas import gitrepo
    from birds.web import canvas_work

    tree = repo.read_tree(repo.commit_of(head).tree)
    paths = [p for p, (mode, _) in tree.items() if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)
             and not p.startswith(canvas_work._SKIP_DIRS) and code.name_lang(p) in code.WEB
             and canvas_work._show_file(p)]
    if not canvas_work.entry_of(dict.fromkeys(paths)):
        return None
    if len(paths) > 4 * code.MAX_FILES:
        return None  # avoid rereading a large repository for an optional static preview
    files = {}
    for p in paths:
        data = repo.get(tree[p][1])[1]
        if not gitrepo.is_binary(data):
            files[p] = data.decode("utf-8", "replace")
    return canvas_work.page_doc(files, lang=lang)


def _report(doc, check, lang, layout):
    fr = lang != "en"
    problems = []
    if _resources(doc):
        problems.append("Une feuille de style ou un script local est absent ou vide dans l’aperçu." if fr else
                        "A linked local stylesheet or script is missing or empty in the preview.")
    files = [f for f in code.files_of(doc) if f["text"].strip()]
    if len(files) == 1 and layout == "split":
        problems.append("La séparation en plusieurs fichiers reste à faire." if fr else
                        "The requested split into separate files is still pending.")
    if len(files) > 1 and layout == "single":
        problems.append("La page utilise encore plusieurs fichiers." if fr else
                        "The page still uses multiple files.")
    if check.checked:
        if check.blank or (not check.rendered and not check.timed_out and set(check.overflow) == set(pagecheck.WIDTHS)):
            problems.append("La page ne s’affiche pas correctement." if fr else "The page did not render correctly.")
        if check.errors_total or check.click_errors:
            problems.append("Le navigateur a détecté une erreur JavaScript." if fr else
                            "The browser detected a JavaScript error.")
        if check.external or check.vendor_missing:
            problems.append("Une dépendance manque dans l’aperçu hors ligne." if fr else
                            "A dependency is missing from the offline preview.")
        for width in pagecheck.WIDTHS:
            issues = [i for i in check.layout if i["width"] == width]
            if any(i["kind"] == "contrast" for i in issues):
                problems.append(f"Le contraste du texte est insuffisant à {width} px." if fr else
                                f"Text contrast is too low at {width} px.")
            if any(i["kind"] != "contrast" for i in issues):
                problems.append(f"Du texte est coupé ou se superpose à {width} px." if fr else
                                f"Text is clipped or overlaps at {width} px.")
            if check.overflow.get(width, 0) > 1:
                problems.append(f"La page déborde à {width} px." if fr else f"The page overflows at {width} px.")
        if check.timed_out or not all(w in check.overflow for w in pagecheck.WIDTHS):
            problems.append("Les deux largeurs n’ont pas pu être vérifiées intégralement." if fr else
                            "The check did not finish at both widths.")
    ok = check.ok and not problems
    card = check.preview_card(lang)
    if check.checked:
        card.update(items=[], status="verified" if ok else "issues")
    return {"checked": check.checked, "ok": ok, "problems": problems, "reason": check.reason, "card": card}


def _generic_replay(doc, failed_pages, main_check, card, *, target, client, session, ctx, lang):
    """A named journey disables generic button clicks. Recheck at most one uncovered entry on the saved tree."""
    from . import canvas_web

    left = set(failed_pages)
    files = code.files_of(doc)
    main = files[0]["name"]
    if main_check and main_check.clicked and main_check.clicked == main_check.clicks_tried:
        left.discard(main)
    if not left:
        return ""
    unresolved = ("Un contrôle précédent de la page reste à confirmer sur la version enregistrée." if lang != "en"
                  else "An earlier page check remains unconfirmed on the saved version.")
    if len(left) != 1 or ctx.seconds_left() < 60 or not pagecheck._can_check(ctx, retry=True):
        return unresolved
    entry = left.pop()
    html = next((f for f in files if f["name"] == entry and f["lang"] == "html" and f["text"].strip()), None)
    if not html:
        return unresolved
    # The bundler promotes index.html. Keep the requested HTML and its web assets, not a second entry.
    selected = {**doc, "code": code.make_code([html, *(f for f in files if f["lang"] != "html")])}
    if _resources(selected):
        return unresolved
    check = pagecheck.check(target, selected, (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP),
                            session=session, shot=0, client=client, ctx=ctx)
    # Keep the homepage screenshots. Aggregate measured clicks and errors so the card cannot
    # claim zero JavaScript errors next to an error on the second page.
    card["clicks"] += check.clicks_tried
    card["clicked"] += check.clicked
    card["errors"] += check.errors_total
    card["click_errors"] += check.click_errors
    card["seconds"] = round(card["seconds"] + check.seconds, 1)
    card["timed_out"] |= check.timed_out
    if check.click_errors or check.errors_total:
        return ("Le navigateur a détecté une erreur JavaScript sur la page retestée." if lang != "en"
                else "The browser detected a JavaScript error on the rechecked page.")
    if not (check.ok and not check.external and not check.vendor_missing
            and check.clicked and check.clicked == check.clicks_tried):
        return unresolved
    return ""


class Snapshot:
    """Prepare a preview while the local Git tree is available. Perform no network I/O under the project lock."""

    def __init__(self, lang, *, rename):
        self.lang, self.rename = lang, rename
        self.head, self.doc = None, None

    def prepare(self, repo, saved, meta):
        self.head, self.doc = None, None
        if saved.conflicts or saved.skipped:
            return
        touched = [*saved.changed, *saved.removed]
        if not any(code.name_lang(p) in ("html", "css", "js") for p in touched):
            return
        try:
            self.head = saved.sha
            self.doc = _document(repo, saved.sha, self.lang)
            if (self.doc and self.rename and (meta.get("source") or {}).get("kind") == "bird"
                    and not repo.commit_of(saved.sha).parents):
                from birds.web import codegit_web

                # Avoid uploading the entire archive twice solely to name the project.
                meta["name"] = codegit_web.clean_name(self.doc["title"])
        except Exception:  # noqa: BLE001 - optional preview preparation must never invalidate a Git save
            self.doc = None

    def unchanged(self, projects, token, head):
        """A read-only check can show the current page without manufacturing a commit."""
        try:
            repo = projects.open(token)
            if head and repo.ref() == head:
                self.doc = _document(repo, head, self.lang)
                self.head = head
        except Exception:  # noqa: BLE001 - a concurrent checkout may have moved
            self.doc, self.head = None, None

    def verify(self, *, head, target, client, session, health, ctx, layout, reviewer=None, visual_edit="", flow=None,
               failed_pages=None):
        """Check the accepted web edit and, if necessary, an unresolved generic check from the draft."""
        flows = tuple(flow or ())
        if isinstance(flow, list):
            flow.clear()  # Never carry typed steps over to another turn.
        if not self.doc or head != self.head:
            return None
        try:
            from . import atelier_journey

            checks = []
            kind, inferred = atelier_journey.infer(self.doc)
            if not flows:
                flows = inferred
            elif any(pair[1].get("expect", {}).get("gone") for _, pair in flows):
                kind = "start" if kind == "start" else "change"
                if kind == "start":
                    flows = atelier_journey.extend_start(flows, inferred)
            elif any(pair[1].get("expect", {}).get("changed") for _, pair in flows):
                kind = "change"
            else:
                kind = ""  # the submitted flow has its own text assertion
            if health.get("browser") is not True:
                check = pagecheck.unavailable("no_browser")
            elif ctx.cancel.is_set() or ctx.seconds_left() < 60:
                # pagecheck.check allows one cold-browser retry. Leave room for both and chat finalization.
                check = pagecheck.unavailable("time")
            else:
                from birds.web import canvas_web

                # Reuse the final, isolated browser launch. Never substitute the homepage for a missing page.
                if flows and isinstance((health.get("check") or {}).get("accept"), dict):
                    from birds.canvas.acceptance import _PAGE

                    files = code.files_of(self.doc)
                    main = files[0]["name"]
                    present = {f["name"] for f in files if f["text"].strip()}
                    for n, (entry, pair) in enumerate(flows, 1):
                        if entry not in present:
                            continue
                        page = {}
                        if entry != main:
                            path = posixpath.relpath(entry, posixpath.dirname(main) or ".")
                            if ".." in path or not _PAGE.fullmatch(path):
                                continue
                            page = {"page": path}
                        suffix = f"-{n}" if n > 1 else ""
                        checks.extend({**test, **page, "name": test["name"] + suffix} for test in pair)
                check = pagecheck.check(target, self.doc, (canvas_web.FRAME_HTML, canvas_web.FRAME_CSP),
                                        session=session, shot=0, shots=True, client=client, checks=checks, ctx=ctx)
            report = _report(self.doc, check, self.lang, layout)
            if kind or flows:
                report["interactive"] = True
                if kind:
                    report["interaction_kind"] = kind
            if kind and not flows:
                report["ok"] = False
                if check.checked:
                    report["card"]["status"] = "issues"
                report["problems"].append(
                    "Bird n’a pas identifié de commande à tester. La jouabilité reste à vérifier."
                    if self.lang != "en" else
                    "Bird could not identify a control to test. Gameplay is still unverified.")
            if flows:
                from birds.workshop.preview_stdio import flow_control, flow_failure, flow_status

                # Bind each result to its own request before restoring the names expected by flow_status.
                rows = check.outcomes
                statuses, causes = [], set()
                if check.checked and len(rows) == len(checks) and all(
                    isinstance(row, dict) and row.get("name") == test["name"]
                    for row, test in zip(rows, checks, strict=True)
                ):
                    for i in range(0, len(rows), 2):
                        pair = ({**rows[i], "name": "before"}, {**rows[i + 1], "name": "after"})
                        status = flow_status(pair, checks[i:i+2])
                        if cause := flow_failure(pair, checks[i:i+2], status):
                            causes.add(cause)
                        if status == "passed" and (not check.complete or not check.rendered):
                            status = "unverified"
                        statuses.append(status)
                        if statuses[-1] in ("passed", "inconclusive") and all(r["pass"] for r in pair):
                            if control := flow_control(pair, checks[i:i+2]):
                                report["control"] = control
                passed, failed = statuses.count("passed"), statuses.count("failed")
                total = len(flows)
                pending = total - passed - failed
                if passed + failed:
                    report["accept"] = {"status": "ran", "total": passed + failed, "passed": passed}
                if failed or pending:
                    report["ok"] = False
                    if check.checked:
                        report["card"]["status"] = "issues"
                if failed:
                    if total > 1 or not causes:
                        report["problems"].append(
                            f"Le résultat attendu manque pour {failed} parcours sur {total}." if self.lang != "en" else
                            f"The expected result was missing in {failed} of {total} interactions.")
                    if "last_step" in causes:
                        report["problems"].append(
                            "La dernière action n’a pas produit le changement visible attendu." if self.lang != "en" else
                            "The last action did not produce the expected visible change.")
                    if "mobile" in causes:
                        report["problems"].append(
                            "Le parcours fonctionne à 1 280 px mais échoue en mode tactile à 360 px." if self.lang != "en" else
                            "The interaction worked at 1280 px but failed with touch at 360 px.")
                if pending:
                    report["problems"].append(
                        f"Sur la version enregistrée, il reste à vérifier {pending} parcours sur {total}."
                        if self.lang != "en" else f"Bird could not verify {pending} of {total} interactions on the saved version.")
            if visual_edit:
                from . import site_review

                missing = site_review.missing_colour(visual_edit, check)
                if missing:
                    report["ok"] = False
                    report["card"]["status"] = "issues"
                    report["problems"].append(site_review.warning(missing, self.lang))
            if failed_pages and report["ok"]:
                gap = _generic_replay(self.doc, failed_pages, None if checks else check, report["card"], target=target,
                                      client=client, session=session, ctx=ctx, lang=self.lang)
                if gap:
                    report["ok"] = False
                    report["card"]["status"] = "issues"
                    report["problems"].append(gap)
            review_ms = None
            if check.checked and check.shots:
                from . import atelier_visual

                started = time.monotonic()
                atelier_visual.review(reviewer, check, ctx, report)
                if report["card"].get("review_state") != "skipped":
                    review_ms = round((time.monotonic() - started) * 1000)
            _LOG.info("atelier page ms: runner=%s launch=%s capture=%s review=%s state=%s",
                      round(check.seconds * 1000) if check.checked else None, check.timing_ms.get("launch"),
                      check.timing_ms.get("capture"), review_ms, report["card"].get("review_state", "skipped"))
            return report
        except Exception:  # noqa: BLE001 - malformed HTML or an unavailable checker must not hide a successful save
            return {"checked": False, "ok": False, "problems": [], "reason": "failed"}
