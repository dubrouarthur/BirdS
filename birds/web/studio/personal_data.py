"""Read-only Google projections for the private brief. No cache, model context or write operations."""

from __future__ import annotations

import json
import re
from contextlib import closing
from datetime import UTC, date, datetime, time, timedelta
from email.errors import HeaderParseError
from email.header import decode_header, make_header
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo

import httpx

from birds.harness.guard import _Deadline

HTTP_FACTORY = None  # tests inject an httpx.MockTransport
_MAIL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
_EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
_MAX_BYTES = 192_000
_MAIL_COUNT = 5
_EVENT_COUNT = 8


class PersonalError(Exception):
    """Only an actionable code may leave the provider boundary."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _get(http, deadline, token, url, params, *, skip_missing=False):
    # Use the transport directly: no redirects, cookies, proxies or httpx INFO request logs
    # (the path can contain a message ID). All requests for one source share a deadline.
    if deadline.over:
        raise PersonalError("unavailable")
    req = httpx.Request("GET", url, params=params,
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                                 "Accept-Encoding": "identity"},
                        extensions={"timeout": httpx.Timeout(min(4, deadline.left())).as_dict(),
                                    "trace": deadline.trace})
    with closing(http.handle_request(req)) as response:
        if response.status_code == 401:
            raise PersonalError("expired")
        if response.status_code == 404 and skip_missing:
            return None
        if response.status_code not in (200, 403) or response.headers.get("content-encoding", "identity") != "identity":
            raise PersonalError("unavailable")
        buf = bytearray()
        for chunk in response.iter_bytes():
            if len(buf) + len(chunk) > _MAX_BYTES or deadline.over:
                raise PersonalError("unavailable")
            buf.extend(chunk)
        if response.status_code == 403:
            # Gmail also uses HTTP 403 for quota limits. Reconnecting cannot resolve those.
            if re.search(rb"rateLimitExceeded|quotaExceeded|dailyLimitExceeded|RESOURCE_EXHAUSTED|"
                         rb"accessNotConfigured|SERVICE_DISABLED", buf, re.I):
                raise PersonalError("unavailable")
            raise PersonalError("denied")
        obj = json.loads(buf)
        if not isinstance(obj, dict) or "error" in obj:
            raise PersonalError("unavailable")
        return obj


def _text(value, *, header=False):
    if not isinstance(value, str):
        return ""
    value = value[:2048]
    if header and "=?" in value:
        try:
            value = str(make_header(decode_header(value)))
        except (ValueError, HeaderParseError, LookupError):
            pass
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())[:180]


def _mail(get, tz):
    # gmail.metadata cannot use q. The two labels are intersected by Gmail.
    page = get(_MAIL, {"labelIds": ["INBOX", "UNREAD"], "maxResults": _MAIL_COUNT,
                       "fields": "nextPageToken,messages(id)"})
    messages = page.get("messages", [])
    if not isinstance(messages, list):
        raise PersonalError("unavailable")
    items = []
    for msg in messages[:_MAIL_COUNT]:
        mid = msg["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", mid):
            raise PersonalError("unavailable")
        data = get(f"{_MAIL}/{mid}", {"format": "metadata", "metadataHeaders": ["From", "Subject"],
                                      "fields": "internalDate,labelIds,payload(headers)"}, skip_missing=True)
        if data is None or ("labelIds" in data and not {"INBOX", "UNREAD"}.issubset(data["labelIds"])):
            continue  # read, archived or deleted since listing
        headers = {h["name"].lower(): h.get("value") for h in data.get("payload", {}).get("headers", [])}
        at = ""
        if data.get("internalDate"):
            at = datetime.fromtimestamp(int(data["internalDate"]) / 1000, tz).isoformat(timespec="seconds")
        items.append({"title": _text(headers.get("subject"), header=True), "sender": _text(headers.get("from"), header=True),
                      "at": at, "url": f"https://mail.google.com/mail/#inbox/{mid}"})
    return {"items": items, "more": bool(page.get("nextPageToken")) or len(messages) > _MAIL_COUNT}


def _event_link(value):
    # Never relay arbitrary query parameters, paths or URLs from an event.
    if not isinstance(value, str) or len(value) > 4096:
        return ""
    try:
        link = urlsplit(value)
        eid = parse_qs(link.query).get("eid", [""])[0]
    except ValueError:
        return ""
    if (link.scheme == "https" and link.netloc in ("calendar.google.com", "www.google.com")
            and link.path == "/calendar/event" and re.fullmatch(r"[a-zA-Z0-9_+/-]{1,1024}={0,2}", eid)):
        return "https://calendar.google.com/calendar/event?" + urlencode({"eid": eid})
    return ""


def _event(event, lower, upper):
    if event.get("status") == "cancelled" or any(
        a.get("self") and a.get("responseStatus") == "declined" for a in event.get("attendees", [])
    ):
        return None
    start, end = event["start"], event["end"]
    all_day = "date" in start
    if all_day:
        first, last = date.fromisoformat(start["date"]), date.fromisoformat(end["date"])
        if not first <= lower.date() < last:
            return None
    else:
        first, last = datetime.fromisoformat(start["dateTime"]), datetime.fromisoformat(end["dateTime"])
        if first.tzinfo is None or last.tzinfo is None:
            return None
        first, last = first.astimezone(UTC), last.astimezone(UTC)
        if first >= upper or last <= lower or last <= first:
            return None
        first, last = first.astimezone(lower.tzinfo), last.astimezone(lower.tzinfo)
    return {"title": _text(event.get("summary")), "start": first.isoformat(), "end": last.isoformat(),
            "all_day": all_day, "url": _event_link(event.get("htmlLink"))}


def _calendar(get, day, tz):
    lower = datetime.combine(day, time.min, tz)
    upper = lower + timedelta(days=1)  # next local midnight, including 23- and 25-hour days
    params = {"timeMin": lower.isoformat(), "timeMax": upper.isoformat(), "timeZone": tz.key,
              "singleEvents": "true", "orderBy": "startTime", "showDeleted": "false",
              "maxAttendees": 1, "maxResults": 16,
              "fields": "nextPageToken,items(status,summary,start(date,dateTime),end(date,dateTime),"
                        "htmlLink,attendees(self,responseStatus))"}
    items = []
    for _ in range(3):  # bound work even when most invitations have been declined
        page = get(_EVENTS, params)
        events = page.get("items", [])
        if not isinstance(events, list):
            raise PersonalError("unavailable")
        for event in events:
            row = _event(event, lower, upper)
            if row:
                if len(items) == _EVENT_COUNT:
                    return {"items": items, "more": True}
                items.append(row)
        cursor = page.get("nextPageToken")
        if not cursor:
            return {"items": items, "more": False}
        if not isinstance(cursor, str) or len(cursor) > 2048:
            raise PersonalError("unavailable")
        params["pageToken"] = cursor
    return {"items": items, "more": True}


def fetch(source: str, token: str, day: date, tz: ZoneInfo) -> dict:
    """Fetch one source for one request. Only the compact card fields leave this module."""
    if source not in ("gmail", "calendar") or not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,8192}", token):
        raise PersonalError("unavailable")
    deadline = _Deadline(8)
    try:
        with (HTTP_FACTORY() if HTTP_FACTORY else httpx.HTTPTransport(trust_env=False)) as http:
            def get(url, params, **kwargs):
                return _get(http, deadline, token, url, params, **kwargs)
            return _mail(get, tz) if source == "gmail" else _calendar(get, day, tz)
    except (httpx.HTTPError, OSError, TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError):
        pass  # Don't attach an HTTP exception with the full request to the outward error.
    finally:
        deadline.cancel()
    raise PersonalError("unavailable")
