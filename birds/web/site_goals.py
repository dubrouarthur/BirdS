"""Verify the displayed files after the last automatic picture/credit edit, in an isolated browser.

The checker sees only web files from this canvas and its registered pictures, never a project archive.
Its output contains no paths or document text. The user sees aggregate counts and the affected pages.
"""
from __future__ import annotations

import base64
import json
import re
import secrets
from pathlib import Path

from birds.canvas import code, codemedia, gitrepo, pagecheck
from birds.harness import runner

from . import site_review

PROBE = Path(__file__).with_name("site_probe.cjs")
LIMIT = 6
_FIELDS = {"colour", "image", "caption", "overflow"}
_NAMES = {
    "colour": ("couleur de fond", "background colour"),
    "image": ("photo visible", "visible photo"),
    "caption": ("légende associée", "attached caption"),
}
_CHECK = "exec /usr/bin/node site_probe.cjs input.json --consume"


def request(extra):
    """Plain data derived from a user's request, independent of any document or tool output."""
    visual = bool(extra.get("visual_edit"))
    pictures = bool(extra.get("picture_edit") or extra.get("requested_photos"))
    words = str(extra.get("words") or "")
    if extra.get("new") and re.search(r"\b(?:sites?|websites?|mini-sites?|pages? web|webpages?)\b", words, re.I):
        visual = True
    if not visual and not pictures:
        return None
    return site_review.objectives(words, restyle=visual, pictures=pictures)


def _rows(raw, size):
    """Each measurement is a full set of boolean observations, once, at an expected width."""
    if not isinstance(raw, dict) or set(raw) != {"rows"}:
        return {}
    rows = raw["rows"]
    if not isinstance(rows, list) or len(rows) > size * len(pagecheck.WIDTHS):
        return {}
    out = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != _FIELDS | {"index", "width"}:
            return {}
        i, w = row["index"], row["width"]
        if (type(i) is not int or not 0 <= i < size or type(w) is not int or w not in pagecheck.WIDTHS
                or (i, w) in out or not all(type(row[k]) is bool for k in _FIELDS)
                or (row["caption"] and not row["image"])):
            return {}
        out[i, w] = row
    return out


def _assets(repo, tree, doc):
    data = {}
    left = 4_000_000
    for name in codemedia.assets(doc):
        mode, digest = tree.get(name, (None, None))
        if mode not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC):
            continue
        blob = repo.get(digest)[1]
        if len(blob) > left:
            continue
        if name.endswith(".png") and blob.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif name.endswith(".jpg") and blob.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        else:
            continue
        left -= len(blob)
        data[name] = f"data:{mime};base64," + base64.b64encode(blob).decode()
    return data


def _can_run(ctx):
    return (ctx is not None and not ctx.cancel.is_set() and ctx.seconds_left() >= 40
            and not (getattr(ctx, "atelier_receipt", None) and ctx.atelier_receipt.stopped()))


def _probe(target, client, ctx, spec):
    # A fresh session, even on a dedicated machine. No shell inputs from the model or the project.
    if not runner.configured(target) or not _can_run(ctx):
        return {}
    session = secrets.token_hex(20)
    payload = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).encode()
    for name, data in (("site_probe.cjs", PROBE.read_bytes()), ("input.json", payload)):
        if not _can_run(ctx):
            return {}
        runner.put_file(target, session, name, data, client=client, optional_check=True)
    if not _can_run(ctx):
        return {}
    result = runner.execute(target, _CHECK, kind="shell", timeout=20, session=session, client=client, optional_check=True)
    if (type(result.get("exit_code")) is not int or result["exit_code"] != 0
            or result.get("timed_out") is not False or result.get("truncated") is not False
            or not isinstance(result.get("stdout"), str) or len(result["stdout"]) > 8192):
        return {}
    return _rows(json.loads(result["stdout"]), len(spec["pages"]))


def _page_name(name, i):
    # The names come from the user's visible canvas, never from browser output.
    if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}\.html?", name) and not re.search(
            "token|passw|secret|private|api[_-]?key|credential", name, re.I):
        return name
    return "page " + str(i + 1)


def findings(spec, names, rows, lang, *, omitted=False):
    """'Any' still requires evidence on the same page at both widths. An absence is not a diagnosis."""
    en = lang == "en"
    lines, incomplete = [], False
    for key, scope in spec["goals"].items():
        label = _NAMES[key][en]
        good, gaps = 0, []
        for i, name in enumerate(names):
            missing = [w for w in pagecheck.WIDTHS if not rows.get((i, w), {}).get(key)]
            if not missing:
                good += 1
            else:
                size = f" ({missing[0]} px)" if len(missing) == 1 else ""
                gaps.append(_page_name(name, i) + size)
        if good and (scope == "any" or (not gaps and not omitted)):
            count = f"{good}/{len(names)}" if not omitted else str(good)
            total = good if omitted else len(names)
            lines.append(f"{label.capitalize()} · {count} " + ("pages" if total > 1 else "page"))
        else:
            incomplete = True
            suffix = ", ".join(gaps[:3])
            if len(gaps) > 3 or omitted:
                suffix = (suffix + ", …").lstrip(", ")
            prefix = "Still to verify" if en else "À vérifier"
            lines.append(f"{prefix} · {label}" + (f" — {suffix}" if suffix else ""))
    overflow = [f"{_page_name(names[i], i)} ({w} px)" for (i, w), r in rows.items() if r["overflow"]]
    if overflow:
        incomplete = True
        lines.append(("Overflow" if en else "Débordement") + " — " + ", ".join(overflow[:3]))
    if omitted or len(rows) != len(names) * len(pagecheck.WIDTHS):
        incomplete = True
        lines.append("Some views remain unchecked." if en else "Certaines vues restent à contrôler.")
    lead = ("Browser checks at 360 and 1280 px" if en else "Contrôles du rendu à 360 et 1 280 px")
    return lead + "\n" + "\n".join("- " + s for s in lines), incomplete


class Audit:
    """Request-local capability. Never put the runner, its token or page data into the report."""

    def __init__(self, spec):
        self.spec = spec
        self.target = self.client = None

    def inspect(self, repo, head, doc, ctx, lang):
        from . import canvas_web, canvas_work

        web = [{"name": f["name"], "text": f["text"]} for f in code.files_of(doc)
               if code.name_lang(f["name"]) in code.WEB and canvas_work._show_file(f["name"])]
        names = [f["name"] for f in web if code.name_lang(f["name"]) == "html"]
        if not names:
            return None
        tree = repo.read_tree(repo.commit_of(head).tree)
        all_pages = {p for p, (mode, _) in tree.items() if mode in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)
                     and code.name_lang(p) == "html" and not p.startswith(canvas_work._SKIP_DIRS)
                     and canvas_work._show_file(p)}
        pages = names[:LIMIT]
        omitted = all_pages != set(pages) or len(names) != len(pages)
        rows = {}
        # A concurrent edit, truncated preview or stale canvas cannot prove what was saved.
        if (repo.ref() == head and len(web) == len({f["name"] for f in web})
                and all(f["name"] in tree and tree[f["name"]][0] in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)
                        and repo.get(tree[f["name"]][1])[1] == f["text"].encode() for f in web)):
            spec = {"doc": {"kind": "code", "code": {"files": web}}, "assets": _assets(repo, tree, doc),
                    "pages": pages, "hue": self.spec["hue"], "bundler": pagecheck.bundler(),
                    "frame": {"html": canvas_web.FRAME_HTML, "csp": canvas_web.FRAME_CSP}}
            rows = _probe(self.target, self.client, ctx, spec)
        return findings(self.spec, pages, rows, lang, omitted=omitted)

    def finish(self, run, loop, ctx, lang):
        from . import canvas_work, codegit_web

        project, extra = loop.project, loop.extra
        if (ctx is None or run.stop_reason != "answer" or run.report.get("engine_failure") or run.report.get("project_error")
                or run.report.get("atelier_recovery_pending") or not project.get("made")):
            return
        head = project["made"][-1]
        doc = (getattr(run, "canvas", None) or {}).get("doc")
        if not doc or doc.get("kind") != "code":
            return
        repo = None
        try:
            repo = codegit_web.STORE.open(extra["token"])
            outcome = self.inspect(repo, head, doc, ctx, lang)
            if outcome is None:
                return
            message, incomplete = outcome
            if codegit_web.STORE.open(extra["token"]).ref() != head:
                raise ValueError
        except Exception:  # noqa: BLE001 - optional evidence must never lose a saved version
            message = ("I couldn't verify the changes on the latest version." if lang == "en" else
                       "Je n’ai pas pu vérifier les modifications sur la dernière version.")
            incomplete = True
        if getattr(ctx, "cancel", None) and ctx.cancel.is_set():
            return
        if incomplete:
            run.report["atelier_incomplete"] = True
            for card in getattr(run, "widgets", None) or []:
                if card.get("type") == "pagecheck":
                    card["status"] = "issues"
            # Drop the model's optimistic closing line. Preserve storage and tool warnings and actual diffs.
            notice = run.report.get("atelier_notice", "")
            try:
                page = project.get("last_page")
                if page and page.get("head") == head:
                    page.update(ok=False, browser_ok=False)
                    page.setdefault("problems", []).append(message)
                summary = canvas_work.summary(repo, project, run, lang, True, True) if repo else ""
            except Exception:  # noqa: BLE001
                summary = ""
            run.answer = "\n\n".join(filter(None, (notice, project.get("picture_receipt"), message, summary)))
            if not run.report.get("atelier_plan_open"):
                from . import atelier_plan

                run.chips = [{**atelier_plan.resume_chip(lang), "kind": "fill"}, *(run.chips or [])[:2]]
        else:
            run.answer = (run.answer + "\n\n" + message).strip()
