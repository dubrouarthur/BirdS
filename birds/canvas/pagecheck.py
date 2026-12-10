"""The automatic page check of the code canvas: a page the model wrote, run in a real browser on Bird Runner.

The harness executes and verifies (CLAUDE.md): after a new version of a page, Bird sends its files to its remote
computer (deploy/runner/runner.py, ``POST /v1/check-page``), which runs them in headless Chromium the way the preview
runs them (the same bundler, canvas-code.js; the same frame and CSP, canvas_web.FRAME_HTML / FRAME_CSP; Bird's own
three.js; no network) and reports what the browser saw: whether the page draws something, its JavaScript errors with
file and line, what the CSP refused, horizontal overflow at 360 and 1280 px, errors thrown by one click on each
button. ``PageCheck`` is that report, typed; ``problems()`` its factual lines for a fix round; ``card()`` the
« Vérifiée » card under the answer. Nothing comes from the model's text.

Never raises: a runner that is not configured, asleep, too old (no ``"browser"`` in /healthz), busy or out of
computing time gives a check with ``status="unavailable"`` and the reason, and the card says « non vérifiée ».
docs/RUNNER.md « Vérifier une page », docs/CANVAS.md.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from birds.harness import runner

_LOG = logging.getLogger("birds.pagecheck")
STATIC = Path(__file__).resolve().parents[1] / "web" / "static"
BUNDLER = {"canvas-code.js": "canvas-code.js", "canvas-vendor.js": "canvas-vendor.js",
           "manifest.js": "vendor/three/manifest.js"}  # fmt: skip
WIDTHS = (360, 1280)
CHECK_S = 15.0  # the runner's own ceiling for one check (browser start, two widths, the clicks)
MAX_PROBLEMS = 5  # factual lines sent back to the model in a fix round
HEALTH_TTL_S = 60.0
WEB_LANGS = ("html", "svg", "js", "css")
_HEALTH: dict[str, tuple[float, dict | None]] = {}


@dataclass(frozen=True)
class PageError:
    text: str
    file: str | None = None
    line: int | None = None
    width: int | None = None
    phase: str = "load"  # load | click


@dataclass(frozen=True)
class PageCheck:
    """What the browser reported. ``status``: « checked » (the page ran), « unavailable » (no check: ``reason``)."""

    status: str
    reason: str = ""  # runner_off | runner_down | no_browser | busy | quota | failed | time
    rendered: bool | None = None
    errors: tuple[PageError, ...] = ()
    errors_total: int = 0
    csp_blocked: tuple[str, ...] = ()
    overflow: dict = field(default_factory=dict)  # width -> px wider than the screen (0: fits)
    painted: dict = field(default_factory=dict)  # width -> share of pixels away from the main colour
    blank: tuple[int, ...] = ()  # widths at which nothing shows
    clicks_tried: int = 0
    click_errors: int = 0
    timed_out: bool = False
    external: tuple[str, ...] = ()
    vendor_missing: tuple[str, ...] = ()
    shot: str | None = None  # a small PNG (base64) of the page at ``shot_width``
    shot_width: int | None = None
    seconds: float = 0.0

    @property
    def checked(self) -> bool:
        return self.status == "checked"

    @property
    def fits_360(self) -> bool | None:
        px = self.overflow.get(360)
        return None if px is None else px <= 1

    @property
    def ok(self) -> bool:
        """« Vérifiée »: the page draws at every width, no JavaScript error (on load or on a click), fits 360 px."""
        return (self.checked and bool(self.rendered) and not self.errors_total and self.fits_360 is not False
                and not self.timed_out)  # fmt: skip

    def problems(self, limit: int = MAX_PROBLEMS) -> list[str]:
        """The facts a fix round tells the model (English, the language of its instructions): what the browser
        measured, never a guess. The page's own messages are quoted as data, cut short."""
        if not self.checked:
            return []
        out: list[str] = []
        if self.timed_out and not self.rendered:
            out.append(f"the page kept the browser busy for {int(CHECK_S)} s and never finished loading (an endless "
                       "loop or a very long computation when the page starts)")  # fmt: skip
        for w in self.blank:
            out.append(f"at {w} px wide the page shows nothing (no text, almost no pixel drawn)")
        for e in self.errors:
            where = f"{e.file} line {e.line}" if e.file and e.line else e.file or "the page"
            when = "after a click on a button" if e.phase == "click" else "while the page loads"
            out.append(f"JavaScript error in {where}, {when}: « {_quote(e.text)} »")
        px = self.overflow.get(360)
        if px and px > 1:
            out.append(f"at 360 px wide the page is {px} px wider than the screen (it scrolls sideways): an element "
                       "has a fixed width or does not wrap")  # fmt: skip
        return out[:limit]

    def card(self, lang: str = "fr", rounds: int = 0, fixed: int = 0) -> dict:
        """The « Vérifiée » card (modules.js ``pagecheck``): built from this report only. ``rounds``: automatic fix
        rounds made this turn; ``fixed``: problems the first check found that the last one no longer shows."""
        w = {"type": "pagecheck", "v": 1, "lang": "en" if str(lang).startswith("en") else "fr",
             "status": "verified" if self.ok else "issues" if self.checked else "unverified"}  # fmt: skip
        if not self.checked:
            w["reason"] = self.reason or "runner_down"
            return w
        w.update(rendered=bool(self.rendered), errors=self.errors_total, fits_360=self.fits_360,
                 overflow_360=int(self.overflow.get(360) or 0), csp=len(self.csp_blocked),
                 clicks=self.clicks_tried, click_errors=self.click_errors, timed_out=self.timed_out,
                 widths=sorted(int(x) for x in self.overflow), rounds=rounds, fixed=fixed,
                 seconds=round(self.seconds, 1),
                 items=[{"text": _quote(e.text, 160), "file": e.file, "line": e.line} for e in self.errors[:3]])  # fmt: skip
        return w


def _quote(text: str, cap: int = 200) -> str:
    s = re.sub(r"[\x00-\x1f\x7f  ]+", " ", str(text or "")).strip()
    return s if len(s) <= cap else s[: cap - 1] + "…"


def unavailable(reason: str) -> PageCheck:
    return PageCheck(status="unavailable", reason=reason)


def previewable(doc: dict | None) -> bool:
    """A page the preview runs: an HTML, SVG, JS or CSS file (a Python script or a diagram has nothing to check)."""
    files = ((doc or {}).get("code") or {}).get("files") or []
    if not files and ((doc or {}).get("code") or {}).get("lang") in WEB_LANGS:
        return True
    return any(str(f.get("name", "")).lower().rsplit(".", 1)[-1] in ("html", "htm", "svg") for f in files)


def health(cfg, client=None) -> dict | None:
    """The runner's /healthz, kept a minute (one call per turn at most, never one per check)."""
    url = str(getattr(cfg, "runner_url", "") or "")
    now = time.monotonic()
    hit = _HEALTH.get(url)
    if hit is not None and now - hit[0] < HEALTH_TTL_S:
        return hit[1]
    got = runner.health(cfg, client)
    _HEALTH[url] = (now, got)
    return got


def available(cfg, client=None) -> tuple[bool, str]:
    """(the page check can run, the reason when it cannot)."""
    if not runner.configured(cfg):
        return False, "runner_off"
    h = health(cfg, client)
    if h is None:
        return False, "runner_down"
    if h.get("browser") is not True:
        return False, "no_browser"  # a runner from before v6, or one whose image has no browser
    return True, ""


_BUNDLER_CACHE: dict[str, str] = {}


def bundler() -> dict[str, str]:
    """Bird's own bundler and three.js manifest, as served to the preview (sent with each check: the runner builds the
    page with exactly the code the browser of the person runs)."""
    if not _BUNDLER_CACHE:
        for key, rel in BUNDLER.items():
            _BUNDLER_CACHE[key] = (STATIC / rel).read_text(encoding="utf-8")
    return dict(_BUNDLER_CACHE)


def request_body(doc: dict, frame: tuple[str, str], session: str, shot: int = 1280, timeout: float = CHECK_S) -> dict:
    files = [{"name": str(f.get("name", "")), "text": str(f.get("text", ""))}
             for f in ((doc.get("code") or {}).get("files") or [])]  # fmt: skip
    if not files:  # an older one-file document
        from birds.canvas import code as codefiles

        files = [{"name": f["name"], "text": f["text"]} for f in codefiles.files_of(doc)]
    return {"session": session, "doc": {"kind": "code", "code": {"files": files}}, "bundler": bundler(),
            "frame": {"html": frame[0], "csp": frame[1]}, "widths": list(WIDTHS), "shot": shot,
            "timeout": min(CHECK_S, max(3.0, timeout))}  # fmt: skip


def parse(got: dict, seconds: float = 0.0) -> PageCheck:
    """The runner's answer as a PageCheck (every field checked: a malformed answer is « failed »)."""
    if not isinstance(got, dict) or not got.get("ok"):
        return unavailable("failed")
    widths = got.get("widths") if isinstance(got.get("widths"), dict) else {}
    overflow, painted, blank = {}, {}, []
    for k, row in widths.items():
        try:
            w = int(k)
        except (TypeError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        if isinstance(row.get("overflow_px"), int | float):
            overflow[w] = max(0, int(row["overflow_px"]))
        if isinstance(row.get("painted"), int | float):
            painted[w] = float(row["painted"])
        if row.get("rendered") is False:
            blank.append(w)
    errors = []
    for e in (got.get("errors") or [])[:MAX_PROBLEMS]:
        if not isinstance(e, dict) or not str(e.get("text") or "").strip():
            continue
        line = e.get("line")
        errors.append(PageError(text=_quote(e.get("text"), 300), file=_quote(e.get("file"), 80) or None,
                                line=int(line) if isinstance(line, int | float) and line > 0 else None,
                                width=e.get("width") if isinstance(e.get("width"), int) else None,
                                phase="click" if e.get("phase") == "click" else "load"))  # fmt: skip
    clicks = got.get("clicks") if isinstance(got.get("clicks"), dict) else {}
    shot = got.get("shot") if isinstance(got.get("shot"), dict) else None
    png = shot.get("png") if shot and isinstance(shot.get("png"), str) and re.fullmatch(r"[A-Za-z0-9+/=]{16,}",
                                                                                         shot["png"]) else None  # fmt: skip
    timed_out = bool(got.get("timed_out"))
    rendered = bool(got.get("rendered")) if "rendered" in got else (bool(widths) and not blank)
    return PageCheck(
        status="checked", rendered=rendered and not (timed_out and not widths), errors=tuple(errors),
        errors_total=max(len(errors), int(got.get("errors_total") or 0)),
        csp_blocked=tuple(_quote(x, 200) for x in (got.get("csp_blocked") or [])[:5] if isinstance(x, str)),
        overflow=overflow, painted=painted, blank=tuple(sorted(blank)),
        clicks_tried=int(clicks.get("tried") or 0), click_errors=int(clicks.get("errors") or 0),
        timed_out=timed_out,
        external=tuple(_quote(x, 80) for x in (got.get("external") or [])[:8] if isinstance(x, str)),
        vendor_missing=tuple(_quote(x, 80) for x in (got.get("vendor_missing") or [])[:8] if isinstance(x, str)),
        shot=png, shot_width=int(shot["width"]) if png and isinstance(shot.get("width"), int) else None,
        seconds=float(got.get("duration_ms") or 0) / 1000 or seconds,
    )  # fmt: skip


def check(cfg, doc: dict, frame: tuple[str, str], *, session: str = "", shot: int = 1280, timeout: float = CHECK_S,
          client=None) -> PageCheck:  # fmt: skip
    """Run ``doc`` (a code canvas document) on Bird Runner's browser. Never raises."""
    ok, why = available(cfg, client)
    if not ok:
        return unavailable(why)
    if not previewable(doc):
        return unavailable("not_page")
    t0 = time.monotonic()
    try:
        body = request_body(doc, frame, session or runner.session_of(cfg), shot, timeout)
    except OSError:
        return unavailable("failed")  # Bird's own bundler is missing from this install
    url = str(cfg.runner_url).rstrip("/") + "/v1/check-page"
    headers = {"Authorization": f"Bearer {cfg.runner_token}"}
    post = client.post if client is not None else httpx.post
    kw = {} if client is not None else {"follow_redirects": False}
    try:
        r = post(url, json=body, headers=headers, timeout=httpx.Timeout(CHECK_S + 10.0, connect=runner.CONNECT_S), **kw)
    except httpx.HTTPError as e:
        _LOG.info("page check: runner unreachable (%s)", type(e).__name__)
        _HEALTH.pop(str(cfg.runner_url or ""), None)
        return unavailable("runner_down")
    try:
        got = r.json()
    except ValueError:
        got = None
    if r.status_code != 200 or not isinstance(got, dict) or not got.get("ok"):
        code = (got or {}).get("error") if isinstance(got, dict) else ""
        reason = {"no_browser": "no_browser", "busy": "busy", "session_quota": "quota", "not_isolated": "runner_down"
                  }.get(code or "", "runner_down" if r.status_code in (502, 503, 504) else "failed")  # fmt: skip
        _LOG.info("page check refused: HTTP %s %s", r.status_code, code)
        return unavailable(reason)
    out = parse(got, time.monotonic() - t0)
    _LOG.info("page check: rendered=%s errors=%d fits_360=%s csp=%d clicks=%d/%d %.1fs", out.rendered,
              out.errors_total, out.fits_360, len(out.csp_blocked), out.click_errors, out.clicks_tried, out.seconds)
    return out


def worse(a: PageCheck, b: PageCheck) -> bool:
    """``b`` (after a fix round) is worse than ``a``: it broke what drew, or shows more problems."""
    if not b.checked:
        return True
    if a.rendered and not b.rendered:
        return True
    return len(b.problems(99)) > len(a.problems(99))
