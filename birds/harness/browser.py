"""Client of Bird Browser, the guarded Chromium that reads one web page per request (deploy/browser, docs/BROWSER.md).

read_page fetches a page's HTML itself (``guard.fetch``) and reads it without running anything: a page drawn by
JavaScript, a page behind a cookie banner, a site that turns away non-browsers (403) or a script that asks too often
(429) gives nothing. With a browser configured (``BIRD_BROWSER_URL`` + ``BIRD_BROWSER_TOKEN``), read_page asks it for
the page as a person's browser shows it: as a fallback when the plain read gave nothing usable, or at once when the
model asks for the rendered view (``render: true``, the model decides; birds/harness/tools/web.py).

The service is separate from Bird Runner (which runs untrusted code without network) and has its own guard against
SSRF (deploy/browser/netguard.cjs: public addresses only, ports 80/443, every subrequest and redirect). Before a URL
is sent, Bird's own egress rules apply to it here as they do to a plain fetch (``guard.check_url``: the operator's
allow and deny lists, private addresses), and again to the page's final address. The address is the operator's own
setting, never a value from the model or from a page; the token goes in a header, never in a log, never to the model.
Without the two settings nothing changes: read_page behaves exactly as before.
"""

from __future__ import annotations

import base64
import binascii
import time

import httpx

CONNECT_S = 5.0
WAIT_S = 45.0  # the service's own budget is 25 s per page (+ its slack); a sleeping service may need its start too
MAX_ANSWER = 6_000_000  # bytes of the service's JSON answer (the rendered HTML is capped at 2 MB there)
SHOT_MAX = 260_000  # bytes of the model's screenshot, decoded
THUMB_MAX = 60_000  # bytes of the person's thumbnail, decoded
WAKE_WAITS = (2.0, 5.0)  # a service started on demand answers 502/503/504 from the host's gateway while it starts
_sleep = time.sleep
_CLIENT: list = []


class BrowserError(Exception):
    """The browser could not read the page. ``code`` names why (the service's code, or ``down``, ``busy``, ``auth``,
    ``bad_answer``); the message is safe to show the model."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def configured(cfg) -> bool:
    return bool(getattr(cfg, "browser_url", None) and getattr(cfg, "browser_token", None))


def _client() -> httpx.Client:
    if not _CLIENT:
        _CLIENT.append(httpx.Client(follow_redirects=False, timeout=httpx.Timeout(WAIT_S, connect=CONNECT_S)))
    return _CLIENT[0]


def _jpeg(url, max_bytes: int) -> str:
    """A data URL of a JPEG (the only format the service sends) of at most ``max_bytes``, else ""."""
    from birds.harness.toolresult import is_data_image

    if not isinstance(url, str) or not url.startswith("data:image/jpeg;base64,"):
        return ""
    if not is_data_image(url, max_bytes):
        return ""
    try:
        base64.b64decode(url.split(",", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        return ""
    return url


def _gateway(r) -> bool:
    """A host's gateway answering while the service starts (never the service's own JSON refusal)."""
    if r.status_code not in (502, 503, 504):
        return False
    try:
        return not (isinstance(r.json(), dict) and "ok" in r.json())
    except ValueError:
        return True


def render(cfg, url: str, *, screenshot: bool = False, lang: str = "fr", client=None) -> dict:
    """The page at ``url`` read by Bird Browser: {final_url, status, title, lang, text, html, links, date, consent,
    screenshot (data URL or ""), thumb (data URL or ""), redirects, seconds}. Raises BrowserError."""
    if not configured(cfg):
        raise BrowserError("off", "no browser is configured on this deployment")
    endpoint = str(cfg.browser_url).rstrip("/") + "/v1/read"
    body = {"url": url, "screenshot": bool(screenshot), "lang": "en" if lang == "en" else "fr"}
    headers = {"Authorization": f"Bearer {cfg.browser_token}", "Content-Type": "application/json"}
    http = client or _client()
    t0 = time.monotonic()
    r = None
    for pause in (*WAKE_WAITS, None):
        try:
            r = http.post(endpoint, json=body, headers=headers,
                          timeout=httpx.Timeout(WAIT_S, connect=CONNECT_S))  # fmt: skip
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            if pause is None:
                raise BrowserError("down", f"the browser did not answer ({type(e).__name__})") from None
            _sleep(pause)
            continue
        except httpx.HTTPError as e:
            raise BrowserError("down", f"the browser did not answer ({type(e).__name__})") from None
        if pause is None or not _gateway(r):
            break
        _sleep(pause)
    if len(r.content) > MAX_ANSWER:
        raise BrowserError("bad_answer", "the browser's answer is too large")
    try:
        out = r.json()
    except ValueError:
        out = None
    if r.status_code == 401 or (r.status_code == 403 and not isinstance(out, dict)):
        raise BrowserError("auth", "the browser refused the connection (configuration)")
    if not isinstance(out, dict):
        raise BrowserError("bad_answer", f"the browser gave no usable answer (HTTP {r.status_code})")
    if r.status_code == 429 or out.get("error") == "busy":
        raise BrowserError("busy", "the browser is busy; try again in a moment")
    if not out.get("ok"):
        code = str(out.get("error") or "error")[:40]
        raise BrowserError(code, str(out.get("message") or code)[:200])
    final = str(out.get("final_url") or "")
    if not final.startswith(("http://", "https://")) or len(final) > 4000:
        raise BrowserError("bad_answer", "the browser gave no page address")
    links = []
    for item in out.get("links") or []:
        if isinstance(item, dict) and str(item.get("url") or "").startswith(("http://", "https://")):
            links.append({"url": str(item["url"])[:500], "text": " ".join(str(item.get("text") or "").split())[:120]})
        if len(links) >= 60:
            break
    status = out.get("status")
    return {
        "final_url": final,
        "status": status if isinstance(status, int) else 0,
        "title": " ".join(str(out.get("title") or "").split())[:300],
        "lang": str(out.get("lang") or "")[:20],
        "text": str(out.get("text") or "")[:200_000],
        "html": str(out.get("html") or "")[:2_000_000],
        "links": links,
        "date": str(out.get("date") or "")[:40],
        "consent": "refused" if out.get("consent") == "refused" else "",
        "redirects": int(out.get("redirects") or 0) if isinstance(out.get("redirects"), int) else 0,
        "screenshot": _jpeg(out.get("screenshot"), SHOT_MAX) if screenshot else "",
        "thumb": _jpeg(out.get("thumb"), THUMB_MAX),
        "seconds": round(time.monotonic() - t0, 2),
    }


# ---------------------------------------------------------------- the model's own choice (« render »)

RENDER_PARAM = {
    "type": "boolean",
    "description": "Open the page in Bird's browser (JavaScript run, cookie banner refused) and also return a "
    "screenshot of it. Use it when the page's text came back empty, partial or about cookies or JavaScript, or when "
    "how the page looks matters. Default false: the page is read without a browser first.",
}


def offered(cfg) -> bool:
    """The model is told about ``render``: a browser is configured and the model's profile asks for it
    (``Autonomy.browser_arg``, Bird 35B). Bird S 4B's prompt stays byte-identical; its read_page still falls back to
    the browser on its own (tools/web.py)."""
    return configured(cfg) and bool(getattr(cfg, "browser_arg", False))


def tools_for(cfg, tools: list[dict]) -> list[dict]:
    """``tools`` with read_page's schema given the ``render`` parameter when ``offered``: same order, same names;
    neither the list given nor any schema in it is mutated."""
    if not offered(cfg):
        return tools
    import copy

    out = []
    for t in tools:
        if t["function"]["name"] == "read_page":
            t = copy.deepcopy(t)
            t["function"]["parameters"]["properties"]["render"] = dict(RENDER_PARAM)
        out.append(t)
    return out
