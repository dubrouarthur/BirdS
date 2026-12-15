"""Personal recall (« Retrouver dans mes échanges », docs/PERSONALIZATION.md § Rappel): the search behind the catalogue
tools ``recall``, ``open_deliverable``, ``memory_lookup`` and ``memory_forget`` (birds/harness/tools/recall.py).

What it searches: the signed-in person's OWN synced conversations (their messages, Bird's answers), the deliverables
those conversations made (decks, documents, pages, sheets, mails, files: titles and text), the past tool results kept
in them (cards: weather, places, companies, statistics…) and the memory's notes. Nothing else, nobody else's.

How, at P0 scale, without ever indexing plain text in the database:
- the rows stay sealed at rest (``crypto``); this module opens them on the server, for THIS request only, in memory;
- the most recent ``MAX_CONVS`` conversations (and any older one whose title matches) are opened, ``MAX_BYTES`` of
  JSON at most, within ``DEADLINE_S``: past that, the search says how much it covered (``scanned`` / ``total``);
- a plain BM25 over folded words (accents, case), French and English stop words dropped; snippets cut around the
  matched words. Nothing is cached between requests, nothing is logged but counts.

What comes back is DATA: the harness wraps it with the untrusted-data note (``guard.EXTERNAL_TOOLS``), an instruction
written in an old conversation is never followed. Pure functions + ``Recaller`` (the I/O, bound to one person).
"""

from __future__ import annotations

import math
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

MAX_CONVS = 60  # most recent conversations opened per request (plus older ones whose title matches)
MAX_TITLE_EXTRA = 10
MAX_BYTES = 8_000_000  # decrypted JSON opened per request
DEADLINE_S = 4.0
WORKERS = 6
MAX_DOC_CHARS = 20_000  # one searchable piece (a long answer, a deck's text)
SNIPPET = 220
MAX_HITS = 8
KINDS = ("conversation", "deliverable", "result", "note")
OWN_CARDS = frozenset({"recall", "memory_notes"})  # the cards of birds/harness/tools/recall.py

_STOP = frozenset("""
le la les l un une des de du d et ou en au aux a à ce cet cette ces ma mon mes ta ton tes sa son ses notre nos votre
vos leur leurs je tu il elle on nous vous ils elles me te se y que qui quoi dont où ne pas plus pour par sur avec dans
est sont été être avoir ai as avait fait faire faut comme mais donc car si tout tous toute toutes très bien aussi
the an and or of to in on at for with by from is are was were be been it its this that these those my your our their
i you he she we they me him her us them what which who whom how when where why do does did not no yes can could
retrouve retrouver trouve cherche chercher montre conversation conversations echange echanges parle parlé avait
find search show remember talked chat chats about last fois dernière derniere
""".split())


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").replace("’", "'")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t)


def words(text: str) -> list[str]:
    """Folded content words (2 letters at least, stop words dropped), with a light plural cut (« ventes » = « vente »)."""
    out = []
    for w in fold(text).split():
        if len(w) < 2 or w in _STOP:
            continue
        if len(w) > 4 and w.endswith(("s", "x")):
            w = w[:-1]
        out.append(w)
    return out


@dataclass
class Doc:
    kind: str  # conversation | deliverable | result | note
    text: str
    title: str = ""
    conv: str = ""
    aid: str = ""  # a canvas deliverable
    turn: str = ""  # the turn it was said or shown in
    date: int = 0  # ms
    label: str = ""  # deck, document, mail, weather card…
    terms: list[str] = field(default_factory=list)


def _flat(obj, limit: int = MAX_DOC_CHARS) -> str:
    """Every string inside a JSON value (a deck's or a document's text), in order, up to ``limit`` characters."""
    out: list[str] = []
    total = 0
    stack = [obj]
    while stack and total < limit:
        x = stack.pop()
        if isinstance(x, str):
            s = " ".join(x.split())
            if s and not s.startswith(("data:", "http://", "https://")) and len(s) < 4000:
                out.append(s)
                total += len(s) + 1
        elif isinstance(x, dict):
            stack.extend(reversed([v for k, v in x.items() if k not in ("data", "b64", "jpeg", "thumb", "img", "url", "src")]))
        elif isinstance(x, list):
            stack.extend(reversed(x))
    return " ".join(out)[:limit]


_WIDGET_TEXT = ("title", "name", "place", "query", "description", "summary", "label", "commune", "about", "symbol")


def docs_of(cid: str, conv: dict, title: str, updated: int = 0) -> list[Doc]:
    """The searchable pieces of one conversation: each message, each deliverable, each card it showed."""
    docs: list[Doc] = []
    turns = conv.get("turns") if isinstance(conv.get("turns"), list) else []
    for i, t in enumerate(turns):
        if not isinstance(t, dict):
            continue
        ts = int(t.get("ts") or updated or 0)
        tid = str(t.get("id") or i)
        if t.get("role") == "user":
            text = str(t.get("content") or "")
        else:
            answer = t.get("answer") if isinstance(t.get("answer"), dict) else {}
            text = str(answer.get("content") or "")
            mail = answer.get("draft_email") if isinstance(answer.get("draft_email"), dict) else None
            if mail and mail.get("subject"):
                docs.append(Doc("deliverable", _flat(mail, 4000), str(mail.get("subject"))[:200], cid, "", tid, ts,
                                "mail"))
            for f in t.get("files") or []:
                if isinstance(f, dict) and isinstance(f.get("name"), str):
                    prev = f.get("preview") if isinstance(f.get("preview"), dict) else {}
                    docs.append(Doc("deliverable", _flat(prev, 6000) or f["name"], str(prev.get("title") or f["name"]),
                                    cid, "", tid, ts, "file"))
            for w in [*(answer.get("widgets") or []), *(t.get("widgets") or [])]:
                # the recall's own cards are never searched again: they hold copies (past snippets, the memory's
                # notes), and a note forgotten since must not come back through an old « Ce que Bird retient »
                if isinstance(w, dict) and w.get("type") and w.get("type") not in OWN_CARDS:
                    bits = [str(w.get(k)) for k in _WIDGET_TEXT if isinstance(w.get(k), str | int | float)]
                    body = " · ".join(bits) or _flat(w, 1200)
                    docs.append(Doc("result", body[:2000], bits[0][:120] if bits else str(w["type"]), cid, "", tid, ts,
                                    str(w["type"])[:30]))
        text = " ".join(text.split())
        if text:
            docs.append(Doc("conversation", text[:MAX_DOC_CHARS], title, cid, "", tid, ts,
                            "you" if t.get("role") == "user" else "bird"))
    canvas = conv.get("canvas") if isinstance(conv.get("canvas"), dict) else {}
    for a in (canvas.get("list") or {}).values() if isinstance(canvas.get("list"), dict) else []:
        if not isinstance(a, dict) or not isinstance(a.get("versions"), list) or not a["versions"]:
            continue
        last = a["versions"][-1] if isinstance(a["versions"][-1], dict) else {}
        doc = last.get("doc") if isinstance(last.get("doc"), dict) else {}
        name = str(doc.get("title") or a.get("kind") or "")[:200]
        docs.append(Doc("deliverable", _flat(doc), name, cid, str(a.get("aid") or "")[:64], "",
                        int(last.get("at") or updated or 0), str(a.get("kind") or "deliverable")[:20]))
    for d in docs:
        d.terms = words(d.title + " " + d.text)
    return docs


def _snippet(text: str, terms: set[str]) -> str:
    """About ``SNIPPET`` characters around the first matched word (whole words, « … » at the cuts)."""
    s = " ".join(str(text or "").split())
    if len(s) <= SNIPPET:
        return s
    folded = fold(s)
    pos = min((m.start() for t in terms for m in [re.search(r"\b" + re.escape(t), folded)] if m), default=0)
    start = max(0, pos - SNIPPET // 3)
    start = s.rfind(" ", 0, start) + 1 if start else 0
    end = min(len(s), start + SNIPPET)
    cut = s[start:end]
    if end < len(s):
        cut = cut[: cut.rfind(" ")] if " " in cut else cut
    return ("… " if start else "") + cut.strip() + (" …" if end < len(s) else "")


def search(docs: list[Doc], query: str, kinds: tuple[str, ...] = KINDS, limit: int = 5) -> list[dict]:
    """BM25 over the pieces (k1 1.2, b 0.75), a bonus when the title matches, one hit per (conversation, deliverable)
    and kind. Every hit: kind, title, date, snippet, where it opens (conversation id, deliverable id, turn)."""
    q = list(dict.fromkeys(words(query)))
    pool = [d for d in docs if d.kind in kinds]
    if not q or not pool:
        return []
    n = len(pool)
    avg = sum(len(d.terms) for d in pool) / n or 1.0
    df = {t: sum(1 for d in pool if t in set(d.terms) or any(w.startswith(t) for w in d.terms if len(t) >= 4))
          for t in q}  # fmt: skip
    scored = []
    for d in pool:
        tf: dict[str, int] = {}
        for w in d.terms:
            for t in q:
                if w == t or (len(t) >= 4 and w.startswith(t)):
                    tf[t] = tf.get(t, 0) + 1
        if not tf:
            continue
        score = 0.0
        for t, f in tf.items():
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            score += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * len(d.terms) / avg))
        title_terms = set(words(d.title))
        score *= 1.0 + 0.5 * len(title_terms & set(q)) + 0.3 * (len(tf) == len(q))
        scored.append((score, d))
    scored.sort(key=lambda x: (-x[0], -x[1].date))
    out, seen = [], set()
    for score, d in scored:
        key = (d.kind, d.conv, d.aid, d.label if d.kind == "result" else "")
        if key in seen:
            continue
        seen.add(key)
        out.append({"kind": d.kind, "label": d.label, "title": d.title, "date": d.date, "conv": d.conv, "aid": d.aid,
                    "turn": d.turn, "snippet": _snippet(d.text, set(q)), "score": round(score, 3)})  # fmt: skip
        if len(out) >= max(1, min(MAX_HITS, limit)):
            break
    return out


class Recaller:
    """One person's recall for one request: opens what it needs from the workspace store, searches, forgets."""

    def __init__(self, cfg, member, *, open_meta, open_item, sync_ok: bool, mem_ok: bool, clock=time.monotonic):
        self.cfg, self.member, self.uid = cfg, member, member.id
        self._open_meta, self._open_item = open_meta, open_item
        self.sync_ok, self.mem_ok, self.clock = sync_ok, mem_ok, clock
        self._docs: list[Doc] | None = None
        self._version: tuple | None = None
        self.stats = {"scanned": 0, "total": 0, "bytes": 0, "truncated": False}

    # ---- the conversations
    def _index(self) -> list[dict]:
        rows, since = [], 0
        for _ in range(30):  # 30 pages of 200: the largest quota (5 000 conversations)
            got = self.cfg.store.call("changes", self.uid, {"since": since, "limit": 200})
            if got.get("reset"):
                break
            for r in got.get("items") or []:
                if not r.get("deleted"):
                    rows.append(r)
            since = int(got.get("cursor") or since)
            if not got.get("more"):
                break
        return rows

    def _open_conv(self, row: dict) -> tuple[dict, str, int] | None:
        from . import crypto

        got = self.cfg.store.call("get", self.uid, {"id": row["id"]})
        try:
            conv = crypto.open_(self.cfg.ring, got["key_id"], crypto.unb64(got["body"]), uid=self.uid, kind="conv",
                                rid=row["id"])  # fmt: skip
        except crypto.SealError:
            return None
        return (conv if isinstance(conv, dict) else {}), self._open_meta(self.uid, row).get("title", ""), len(got["body"])

    def docs(self, query: str = "") -> list[Doc]:
        # Multiple calls within a long turn may span a remote pause, deletion
        # or downgrade. Only an explicit sync choice grants conversation recall.
        st = self.cfg.store.call("state", self.uid, {})
        sync = self.sync_ok and st.get("sync_on") is True
        memory = self.mem_ok and st.get("memory_on") is True and st.get("memory_paused") is False
        version = (sync, memory, st.get("ws_epoch"), st.get("cursor"), st.get("mem_rev"))
        if self._docs is not None and self._version == version:
            return self._docs
        docs: list[Doc] = []
        self.stats.update(scanned=0, total=0, bytes=0, truncated=False, sync_on=sync)
        if sync:
            t0 = self.clock()
            rows = self._index()
            self.stats["total"] = len(rows)
            rows.sort(key=lambda r: -int(r.get("updated") or 0))
            chosen = rows[:MAX_CONVS]
            q = set(words(query))
            if q:  # an older conversation whose title names the subject is opened too
                titles = [(r, set(words(self._open_meta(self.uid, r).get("title", "")))) for r in rows[MAX_CONVS:]]
                chosen += [r for r, tw in titles if tw & q][:MAX_TITLE_EXTRA]
            with ThreadPoolExecutor(max_workers=WORKERS) as pool:
                futures = {pool.submit(self._open_conv, r): r for r in chosen}
                for fut in as_completed(futures):
                    if self.clock() - t0 > DEADLINE_S or self.stats["bytes"] > MAX_BYTES:
                        self.stats["truncated"] = True
                        continue
                    try:
                        got = fut.result()
                    except Exception:  # noqa: BLE001 - one unreadable conversation never fails the search
                        continue
                    if got is None:
                        continue
                    conv, title, size = got
                    r = futures[fut]
                    self.stats["bytes"] += size
                    self.stats["scanned"] += 1
                    docs += docs_of(r["id"], conv, title, int(r.get("updated") or 0))
            self.stats["truncated"] = self.stats["truncated"] or len(chosen) < len(rows)
        if memory:
            for n in self._active_notes():
                d = Doc("note", n["text"], n["kind"], n.get("origin") or "", "", "", 0, n["kind"])
                d.terms = words(n["text"])
                docs.append(d)
        self._version = version
        self._docs = docs
        return docs

    def search(self, query: str, kinds: tuple[str, ...] = ("conversation", "deliverable", "result"),
               limit: int = 5) -> dict:  # fmt: skip
        hits = search(self.docs(query), query, kinds, limit)
        return {"hits": hits, **self.stats}

    # ---- the memory's notes
    def notes(self) -> list[dict]:
        if not self.mem_ok:
            return []
        st = self.cfg.store.call("state", self.uid, {})
        if st.get("memory_on") is not True or st.get("memory_paused") is not False:
            return []
        return self._active_notes()

    def _active_notes(self) -> list[dict]:
        got = self.cfg.store.call("mem_get", self.uid, {})
        if got.get("paused"):
            return []
        return [i for r in got.get("items") or []
                if (i := self._open_item(self.uid, r)) and i.get("status") == "on"]

    def note_matches(self, query: str, limit: int = 5) -> list[dict]:
        """The notes a « oublie que … » or « qu'est-ce que tu sais de … » is about: every word-overlapping note,
        best first; all of them when the query is empty or names the whole memory."""
        items = self.notes()
        q = set(words(query))
        if not q:
            return items[:limit]
        scored = []
        for i in items:
            mine = set(words(i["text"]))
            hit = len(mine & q) + sum(1 for t in q for w in mine if len(t) >= 4 and w != t and w.startswith(t))
            if hit:
                scored.append((hit / (len(q) or 1), i))
        scored.sort(key=lambda x: -x[0])
        return [i for _, i in scored[:limit]]
