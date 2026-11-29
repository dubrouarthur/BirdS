"""Adult content never reaches Bird's answers: search results, pages read, images, the relay."""

import pytest

from birds.harness import safety
from birds.harness.tools import search as S


@pytest.mark.parametrize("url", [
    "https://www.pornhub.com/", "https://fr.pornicom.com/", "https://xhamster.desi/x", "https://foo.xxx/",
    "https://m.xvideos.com/v", "https://sexcam-live.example.com/", "https://de.onlyfans.com/u",
])  # fmt: skip
def test_adult_hosts_are_recognised(url):
    assert safety.is_adult_url(url)


@pytest.mark.parametrize("url", [
    "https://www.essex.ac.uk/", "https://www.paris.fr/pages/velo-cargo", "https://www.middlesex.gov/",
    "https://fr.wikipedia.org/wiki/Sexualit%C3%A9", "https://www.apur.org/fr", "https://sussex.police.uk/",
])  # fmt: skip
def test_ordinary_hosts_are_kept(url):
    assert not safety.is_adult_url(url)


def test_titles_by_whole_words():
    assert safety.is_adult_text("Vidéos porno gratuites – Tube porno HD")
    assert safety.is_adult_text("The Rare Condition… Pornhub")
    assert not safety.is_adult_text("Éducation à la sexualité au collège")
    assert not safety.is_adult_text("Le vélo cargo à Paris : un essor")


def test_clean_results_drops_the_rows_seen_in_production():
    rows = [
        {"title": "Pornhub", "url": "https://www.pornhub.com/", "snippet": "x"},
        {"title": "Vidéos porno gratuites", "url": "https://fr.pornicom.com/", "snippet": ""},
        {"title": "Évolution du vélo à Paris | Apur", "url": "https://www.apur.org/fr/x", "snippet": "4 300 km"},
    ]
    assert [r["url"] for r in safety.clean_results(rows)] == ["https://www.apur.org/fr/x"]


class _R:
    status_code = 200
    headers: dict = {}

    def __init__(self, data):
        import json

        self._d = data
        self.content = json.dumps(data).encode()
        self.text = self.content.decode()

    def json(self):
        return self._d


class _Http:
    def __init__(self):
        self.params = None

    def get(self, url, params=None, headers=None, timeout=None):
        self.params = params
        return _R({"results": [{"title": "Apur", "url": "https://www.apur.org/", "content": ""}]})


def test_searxng_and_brave_ask_for_the_strictest_filter():
    h = _Http()
    S.SearxngBackend("http://searx.local", h).search("vélo cargo", 3)
    assert h.params["safesearch"] == 2
    h2 = _Http()
    try:
        S.BraveBackend("k", h2).search("vélo cargo", 3)
    except Exception:  # noqa: BLE001 - the fake answer is not Brave's shape; only the request matters here
        pass
    assert h2.params["safesearch"] == "strict"


def test_read_page_refuses_an_adult_site_before_fetching():
    from birds.harness.guard import ToolError
    from birds.harness.tools import web

    class Ctx:
        fetched = []
        sources = []

    with pytest.raises(ToolError, match="adult"):
        web.read_page({"url": "https://www.pornhub.com/"}, Ctx())
