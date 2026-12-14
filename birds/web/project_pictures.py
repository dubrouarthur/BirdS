"""Public picture requests on a Git-backed page, including edits made through the Atelier.

The page and the VM stay offline. Only Bird's licence-aware picture search receives subjects.
Commit the bytes and the edited source together, then announce the version to the browser.
"""
from __future__ import annotations

import base64
import dataclasses
import re
import time

from birds.canvas import code, codemedia, gitrepo
from birds.harness import guard

from . import codegit_web

# A narrowly defined, standalone photo request needs neither a shell nor a rewrite of the site.
# Keep layout changes and compound requests in the normal code loop.
_ONLY = re.compile(
    r"(?i)\s*(?:(?:please|peux-tu|tu peux|merci de|can you|could you)\s+)?"
    r"(?:(?:ajout\w*|rajout\w*|ins[èe]r\w*|mets?|mettre|int[èe]gr\w*|remplace|change|retire|supprime|"
    r"enl[èe]ve|sans|add|insert|include|replace|remove|change|without)\s+)?"
    r"(?:(?:des|les|une?|la|de|vraies?|belles?|quelques|autres?|the|real|some|new|a|top|free|royalty[- ]free|"
    r"free[- ]licen[cs]e[d]?|open[- ]licen[cs]e[d]?)\s+|l['’])*"
    r"(?:images?|photos?|photographies?|pictures?|illustrations?|visuels?)"
    r"(?:\s+(?:libres?(?: de droits?)?|sous licence libre|du haut|d['’]en haut|en haut|pour chaque (?:château|lieu|section)|"
    r"(?:[àa]|dans|sur|de|pour) (?:la page|le site|ce site|cette page)|au site|"
    r"(?:to|on|from|of|for) (?:the|this|my) (?:site|page|website)|please|stp))*[.?! ]*"
)


def save(token, head, branch, before, doc, found, message, *, new_sources=False):
    """Update only changed UTF-8 files and *new* image blobs. Never overwrite an existing photograph.

    No text-only reconstruction of the tree: preserve modes, existing binaries, links and submodules.
    Compare with the exact branch and commit that supplied the page before the network work started.
    """
    sources = {f["name"]: f["text"] for f in before}
    changes = {f["name"]: f["text"] for f in code.files_of(doc) if sources.get(f["name"]) != f["text"]}
    shown = {m["file"] for m in codemedia.used(code.files_of(doc), doc)}
    assets = {name: base64.b64decode(e["data"], validate=True) for name, e in found
              if name in shown and name == e.get("file")}
    if not changes and not assets:
        return head
    store = codegit_web.STORE
    with getattr(store, "recovery_lock", store.lock)(token):
        repo = store.open(token)
        if not head or repo.ref() != head or repo.head_branch() != branch:
            raise gitrepo.GitError("conflict")
        tree = repo.read_tree(repo.commit_of(head).tree)
        changed = {}
        for path, text in changes.items():
            mode, oid = tree.get(path, (None, None))
            if new_sources and path not in sources and path not in tree and code.safe_name(path) == path:
                # The web-page organiser extracted this local source. It may never replace an existing path.
                changed[path] = (gitrepo.MODE_FILE, text.encode())
                continue
            if (path not in sources or mode not in (gitrepo.MODE_FILE, gitrepo.MODE_EXEC)
                    or repo.get(oid)[1] != sources[path].encode()):
                raise gitrepo.GitError("conflict")
            changed[path] = (mode, text.encode())
        for path, data in assets.items():
            if path in tree:
                mode, oid = tree[path]
                if mode != gitrepo.MODE_FILE or repo.get(oid)[1] != data:
                    raise gitrepo.GitError("conflict")
            changed[path] = (gitrepo.MODE_FILE, data)
        gitrepo.check_files({**{p: repo.get(oid)[1] for p, (mode, oid) in tree.items()
                                if mode != gitrepo.MODE_GITLINK}, **changed})
        tree.update({p: (mode, repo.put("blob", data)) for p, (mode, data) in changed.items()})
        new_tree = repo.write_tree(tree)
        if new_tree == repo.commit_of(head).tree:
            return head
        sha = repo._commit_tree(new_tree, [head], message, ("Bird", "bird@askbird.io"), branch, head)
        meta = store.meta(token)
        meta.setdefault("sources", {})[sha] = "model"
        store.write_meta(token, meta)
        return sha


def match(subject, found):
    """A previous guessed URL often has a longer alt, e.g. 'Vue du château de Blois'."""
    from birds.canvas.codekit import fold

    def terms(text):
        return {word for word in re.findall("[a-z0-9]+", fold(text)) if len(word) > 2
                and word not in {"vue", "photo", "image", "les", "the", "des", "view", "from"}}

    words = terms(subject)
    if not words:
        return None
    hits = [name for name, entry in found if (key := terms(entry.get("query") or "")) and key <= words]
    return hits[0] if len(hits) == 1 else None


def _safe(text):
    if not isinstance(text, str):
        return False
    return not (guard.redact(text) != text or guard.scan_injection(text) or
                re.search(r"(?i)https?://|www\.|@|[\\/`{}<>]|[a-z0-9_-]{26}|\d{7}", text))


def named_landmarks(files):
    """Keep explicit, unambiguous monument headings intact, including their first and last names.

    A town alone often brings back a town square. Do not abbreviate a series of 'Château de …' headings.
    """
    landmarks = []
    for item in codemedia.by_rule(files, limit=16):
        if re.match(r"(?i)^(?:ch[âa]teau|abbaye|cath[ée]drale|basilique|palais|mus[ée]e)\s+(?:d[eua]?\s+|d['’])\S",
                    item["subject"]):
            landmarks.append(item)
    return landmarks[:codemedia.MAX_GUARDED] if len(landmarks) > 1 else None


def receipt(doc, pics, lang):
    """Report only the pictures in this commit. Full attribution stays with the page and the download."""
    used = {m["file"] for m in codemedia.used(code.files_of(doc), doc)}
    included = [e for name, e in pics.found if name in used]
    n = len(included)
    if not n:
        return ("I could not include any new freely licensed photos." if lang == "en" else
                "Aucune nouvelle photo sous licence libre n’a pu être intégrée.")
    licences = ", ".join(dict.fromkeys(str(e["licence"]) for e in included if e.get("licence")))
    licences = f" ({licences})" if licences else ""
    if lang == "en":
        return (f"I added {n} freely licensed {'photo' if n == 1 else 'photos'}{licences}. "
                "The ZIP includes the images. Credits are at the bottom of the page.")
    return (f"J’ai intégré {n} image{'s' if n > 1 else ''} sous licence libre{licences}. "
            "Les photos sont incluses dans le ZIP et les crédits figurent en bas de page.")


def prepare(agent, p, ctx, repo, extra, words, history, lang, mode, searches):
    """Return (completed Run, prompt supplement). Plain picture actions finish here, other edits keep the loop."""
    from birds.harness import meter
    from birds.harness.agent import Run

    from . import atelier_sources, canvas_web, canvas_work

    hint = codemedia.edit_hint(words)
    if (not hint or p.target or p.variants or not extra["base"] or not any(
            code.name_lang(path) == "html" for path in extra["names"])):
        return None, ""
    direct = bool(_ONLY.fullmatch(words))
    if (hint == "remove" and not direct) or re.search(
            r"(?i)https?://|\b(?:uploads?|uploaded|attached|jointes?|locales?|logo|icônes?|icons?|svg|canvas|unsplash|"
            r"placeholders?|emplacements?|fichiers?|api|base64|data:|galerie|gallery|slider|carrousel|carousel)\b", words):
        return None, ""
    before = canvas_work._files_at(repo, extra["base"], extra["names"])
    if not any(f["lang"] == "html" for f in before):
        return None, ""
    p = dataclasses.replace(p, base=canvas_work._patch_doc(extra, before))
    branch = repo.head_branch()
    start = time.monotonic()
    token = extra["token"]
    fr = lang != "en"
    label = "Photos et crédits" if fr else "Photos and credits"

    def record(doc, found):
        if getattr(ctx, "cancel", None) and ctx.cancel.is_set():
            raise gitrepo.GitError("cancelled")
        return save(token, extra["base"], branch, before, doc, found, label)

    have = codemedia.used(before, p.base)
    outline = codemedia.outline(before)
    web_allowed = atelier_sources.unscoped_lookup(token, words)
    can_search = web_allowed and all(
        _safe(t) for t in [words, *outline["heads"], outline["title"], canvas_web.page_subject(p.base)])
    if have and direct and hint in ("remove", "replace") and (hint == "remove" or (
            can_search and all(_safe(m.get("query") or m.get("alt") or "") for m in have))):
        edit = codemedia.settle_edit(codemedia.edit_by_rule(words, before, p.base), words)
        if edit["op"] in ("remove", "replace"):
            result = canvas_web.run_code_picture_edit(p, ctx, agent, words, lang, mode, edit, save=record,
                                                      project=canvas_work.project_ref(extra, repo) if
                                                      extra.get("seeded") and canvas_work.bound() else None)
            if result is not None:
                if getattr(result, "canvas", None):
                    canvas_work._project_event(ctx, extra, repo)
                return result, ""
    if hint == "remove" or codemedia.refused(words):
        return None, ""
    pics = canvas_web.CodePictures(asked=True)
    if can_search:
        pics = canvas_web.plan_code_pictures(ctx, p, agent, words, lang, mode, agent.hooks,
                                             subject=canvas_web.page_subject(p.base), safe_query=_safe,
                                             subjects=named_landmarks(before) if direct else None,
                                             reserved=set(repo.read_tree(repo.commit_of(extra["base"]).tree)))
    if not direct:
        searches.extend(pics.steps)
        extra["picture_edit"] = True
        extra["brief"] = canvas_work.Brief(media=pics.media, pics=pics.found).state()
        return None, pics.note or codemedia.NONE_FOUND[lang]
    run = Run(lang=lang, steps=pics.steps, stop_reason="answer")
    run.harness_answer = True
    run.report = meter.report([], wall_seconds=time.monotonic() - start, tool_calls=len(pics.steps),
                              bytes_fetched=0, measured_wh=None, **meter.energy_options(agent.cfg))
    run.answer = ("Je n’ai pu intégrer aucune photo sous licence libre. La page est inchangée. Vous pouvez joindre "
                  "des photos ou préciser les sujets à chercher." if fr else
                  "I could not include any freely licensed photos. The page is unchanged. Attach photos or specify "
                  "what to look for.")
    if not pics.found:
        if not web_allowed:
            run.answer = ("La recherche de photos est désactivée ou limitée pour cette demande. La page est "
                          "inchangée. Vous pouvez joindre vos images." if fr else
                          "Photo search is disabled or restricted for this request. The page is unchanged. "
                          "You can attach your own images.")
        return run, ""
    doc = canvas_work._patch_doc(extra, before)
    repairs = []
    canvas_web.guard_code_pictures(ctx, p, doc, run, words, history, lang, mode, agent, pics, repairs,
                                   project_paths=set(repo.read_tree(repo.commit_of(extra["base"]).tree)), previous=before)
    changes = code.diff(before, code.files_of(doc))
    used = {m["file"] for m in codemedia.used(code.files_of(doc), doc)}
    if not changes or not any(name in used for name, _ in pics.found):
        return run, ""
    record(doc, pics.found)
    ref = canvas_work.project_ref(extra, repo) if extra.get("seeded") and canvas_work.bound() else None
    canvas_web.emit_doc(ctx, p, doc, "final", lang, label=label, changes=changes, project=ref)
    canvas_work._project_event(ctx, extra, repo)
    run.canvas = {"aid": p.aid, "version": p.version + 1, "doc": doc, "repairs": repairs, "raw": ""}
    run.answer = receipt(doc, pics, lang)
    missed = [s.arguments["query"] for s in pics.steps if s.error]
    if missed:
        run.answer += ("\nSans photo vérifiée pour " if fr else "\nNo verified photo for ") + ", ".join(missed) + "."
    run.chips = [{"label": "Changer la première photo" if fr else "Change the first photo",
                  "prompt": "Change l’image du haut de la page." if fr else "Change the top picture of the page.",
                  "kind": "canvas"}]
    return run, ""
