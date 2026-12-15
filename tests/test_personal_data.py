"""Fixed-origin, metadata-only Google reads. No network or credentials."""

import logging
from datetime import date
from zoneinfo import ZoneInfo

import httpx
import pytest

from birds.web.studio import personal_data as pd

DAY = date(2026, 3, 29)
PARIS = ZoneInfo("Europe/Paris")
MAIL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


@pytest.fixture
def serve(monkeypatch):
    def install(handler):
        def receive(request):
            assert request.method == "GET" and not request.content
            assert request.headers["authorization"] == "Bearer synthetic"
            assert request.headers["accept-encoding"] == "identity"
            assert all(0 < timeout <= 4 for timeout in request.extensions["timeout"].values())
            return handler(request)
        monkeypatch.setattr(pd, "HTTP_FACTORY", lambda: httpx.MockTransport(receive))

    monkeypatch.setattr(pd, "HTTP_FACTORY", lambda: pytest.fail("unexpected network call"))
    return install


def test_gmail_projection_no_body_no_other_headers_no_http_logs(serve, caplog):
    urls = []

    def answer(req):
        path = str(req.url).split("?")[0]
        urls.append(path)
        q = req.url.params
        if path == MAIL:
            assert q.get_list("labelIds") == ["INBOX", "UNREAD"]
            assert "q" not in q and q["maxResults"] == "5"
            assert q["fields"] == "nextPageToken,messages(id)"
            return httpx.Response(200, json={"messages": [{"id": f"msg{i}"} for i in range(5)], "nextPageToken": "opaque"})
        assert q["format"] == "metadata"
        assert q.get_list("metadataHeaders") == ["From", "Subject"]
        assert q["fields"] == "internalDate,labelIds,payload(headers)"
        if path.endswith("msg1"):
            return httpx.Response(404)
        if path.endswith("msg2"):
            return httpx.Response(200, json={"labelIds": ["INBOX"]})
        if path.endswith("msg3"):
            return httpx.Response(200, json={"labelIds": ["UNREAD"]})
        if path.endswith("msg4"):
            return httpx.Response(200, json={})
        headers = [{"name": "SUBJECT", "value": "=?utf-8?b?UsOpdW5pb24=?="},
                   {"name": "from", "value": "Alice\r\n \u202e Dupont <alice@example.test>"},
                   {"name": "cc", "value": "hidden@example.test"}]
        return httpx.Response(200, json={"internalDate": "1767225600000", "snippet": "hidden", "labelIds": ["INBOX", "UNREAD"],
                                         "payload": {"headers": headers, "body": "hidden"}})

    serve(answer)
    with caplog.at_level(logging.INFO):
        result = pd.fetch("gmail", "synthetic", DAY, PARIS)
    assert urls == [MAIL, *(f"{MAIL}/msg{i}" for i in range(5))]
    assert result == {"more": True, "items": [
        {"title": "Réunion", "sender": "Alice Dupont <alice@example.test>", "at": "2026-01-01T01:00:00+01:00",
         "url": "https://mail.google.com/mail/#inbox/msg0"},
        {"title": "", "sender": "", "at": "", "url": "https://mail.google.com/mail/#inbox/msg4"},
    ]}
    assert not any(word in caplog.text for word in ("msg0", "Alice", "synthetic", "opaque"))


@pytest.mark.parametrize("mid", ["../me", "https://other.invalid/", "evil#fragment", "ab?x=y", "x%2F"])
def test_gmail_ids_cannot_control_url(serve, mid):
    def answer(req):
        assert str(req.url).split("?")[0] == MAIL
        return httpx.Response(200, json={"messages": [{"id": mid}]})
    serve(answer)
    with pytest.raises(pd.PersonalError, match="unavailable"):
        pd.fetch("gmail", "synthetic", DAY, PARIS)


def test_primary_calendar_local_day_includes_overlaps_not_declines(serve):
    def answer(req):
        assert str(req.url).split("?")[0] == CALENDAR
        q = req.url.params
        assert q["timeMin"] == "2026-03-29T00:00:00+01:00"
        assert q["timeMax"] == "2026-03-30T00:00:00+02:00"
        assert q["timeZone"] == "Europe/Paris" and q["orderBy"] == "startTime"
        assert q["singleEvents"] == "true" and q["showDeleted"] == "false" and q["maxAttendees"] == "1"
        assert not any(key in q["fields"] for key in ("description", "email", "location", "conferenceData"))
        if "pageToken" not in q:
            return httpx.Response(200, json={"items": [
                {"status": "cancelled"}, {"attendees": [{"self": True, "responseStatus": "declined"}]},
                {"start": {"date": "2026-03-28"}, "end": {"date": "2026-03-29"}},
                {"start": {"date": "2026-03-28"}, "end": {"date": "2026-03-30"}, "summary": "Congés",
                 "htmlLink": "https://www.google.com/calendar/event?eid=ABC&continue=https://other.invalid/"},
            ], "nextPageToken": "page2"})
        assert q["pageToken"] == "page2"
        event = {"summary": "Réunion\nbudget", "description": "hidden", "organizer": {"email": "hidden"},
                 "start": {"dateTime": "2026-03-29T00:30:00Z"}, "end": {"dateTime": "2026-03-29T01:45:00Z"},
                 "attendees": [{"responseStatus": "declined"}], "htmlLink": "https://other.invalid/calendar/event?eid=X"}
        return httpx.Response(200, json={"items": [event, {
            "start": {"dateTime": "2026-03-29T22:00:00Z"}, "end": {"dateTime": "2026-03-29T23:00:00Z"}}]})

    serve(answer)
    assert pd.fetch("calendar", "synthetic", DAY, PARIS) == {"more": False, "items": [
        {"title": "Congés", "all_day": True, "start": "2026-03-28", "end": "2026-03-30",
         "url": "https://calendar.google.com/calendar/event?eid=ABC"},
        {"title": "Réunion budget", "all_day": False, "start": "2026-03-29T01:30:00+01:00",
         "end": "2026-03-29T03:45:00+02:00", "url": ""},
    ]}


def test_autumn_fold_and_calendar_limit(serve):
    def answer(req):
        assert req.url.params["timeMin"] == "2026-10-25T00:00:00+02:00"
        assert req.url.params["timeMax"] == "2026-10-26T00:00:00+01:00"
        return httpx.Response(200, json={"items": [
            {"summary": f"{i}" + "x" * 999, "start": {"dateTime": "2026-10-25T00:30:00Z"},
             "end": {"dateTime": "2026-10-25T01:15:00Z"}} for i in range(9)
        ]})
    serve(answer)
    data = pd.fetch("calendar", "synthetic", date(2026, 10, 25), PARIS)
    assert data["more"] and len(data["items"]) == 8
    item = data["items"][0]
    assert len(item["title"]) <= 180
    assert (item["start"], item["end"]) == ("2026-10-25T02:30:00+02:00", "2026-10-25T02:15:00+01:00")


@pytest.mark.parametrize(("status", "reason", "code"), [
    (401, "badToken", "expired"), (403, "insufficientPermissions", "denied"),
    (403, "userRateLimitExceeded", "unavailable"), (403, "SERVICE_DISABLED", "unavailable"),
    (429, "quotaExceeded", "unavailable"), (503, "internalError", "unavailable"),
    (302, "redirect", "unavailable"),
])
def test_access_and_failure_categories_never_expose_provider_text_or_follow_redirects(serve, status, reason, code):
    def answer(req):
        assert req.url.host == "gmail.googleapis.com"
        return httpx.Response(status, json={"error": {"message": "synthetic", "errors": [{"reason": reason}]}},
                              headers={"Location": "https://other.invalid/redirect"})
    serve(answer)
    with pytest.raises(pd.PersonalError) as err:
        pd.fetch("gmail", "synthetic", DAY, PARIS)
    assert str(err.value) == err.value.code == code


@pytest.mark.parametrize("data", [b"raw", b"[]", b'{"items": null}', b'{"items": {}}', b" " * pd._MAX_BYTES + b"{}"])
def test_malformed_or_oversized_answer_is_not_a_free_day(serve, data):
    serve(lambda req: httpx.Response(200, content=data))
    with pytest.raises(pd.PersonalError, match="unavailable"):
        pd.fetch("calendar", "synthetic", DAY, PARIS)


def test_timeout_and_unknown_source(serve):
    with pytest.raises(pd.PersonalError):
        pd.fetch("unregistered", "synthetic", DAY, PARIS)

    def timeout(req):
        raise httpx.ReadTimeout("synthetic")
    serve(timeout)
    with pytest.raises(pd.PersonalError) as err:
        pd.fetch("gmail", "synthetic", DAY, PARIS)
    assert str(err.value) == "unavailable"
    assert err.value.__context__ is None


@pytest.mark.parametrize("source", ["gmail", "calendar"])
def test_real_empty_result_and_no_cached_private_contents(serve, source):
    calls = []

    def answer(req):
        calls.append(req.url.host)
        return httpx.Response(200, json={})

    serve(answer)
    for _ in range(2):
        assert pd.fetch(source, "synthetic", DAY, PARIS) == {"more": False, "items": []}
    assert len(calls) == 2


def test_calendar_pagination_has_a_hard_limit(serve):
    calls = []

    def answer(req):
        calls.append(req.url.host)
        return httpx.Response(200, json={"items": [{"status": "cancelled"}], "nextPageToken": "repeat"})

    serve(answer)
    assert pd.fetch("calendar", "synthetic", DAY, PARIS) == {"more": True, "items": []}
    assert len(calls) == 3
