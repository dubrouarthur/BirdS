"""A chart's automatic takeaway never compares series of different units (audit 16/12/2026, DOC-6)."""

from birds.harness import chartsense, office_media

REGIONS = {"type": "bar", "title": "Regional breakdown", "columns": ["Region", "Orders", "Revenue (k€)"],
           "rows": [["West", 1350, 1480], ["East", 980, 1105], ["South", 1120, 1215], ["North", 640, 400]]}


def test_categories_with_two_units_name_each_series_leader():
    lines = chartsense.headlines(REGIONS, "en")
    assert lines == ["Orders: West leads (1,350)", "Revenue (k€): West leads (1,480)"]
    assert not any("North" in line for line in chartsense.headlines(REGIONS, "fr"))


def test_periods_in_one_unit_keep_the_last_period_comparison():
    part = {"type": "bar", "title": "CA", "unit": "M€", "columns": ["Année", "A", "B"],
            "rows": [["2023", 10, 12], ["2024", 11, 15], ["2025", 14, 13]]}
    assert chartsense.headlines(part, "fr") == ["En 2025, A en tête (14 M€)"]


def test_periods_with_two_units_state_nothing():
    part = {"type": "bar", "title": "Activité", "columns": ["Année", "Commandes", "CA (k€)"],
            "rows": [["2023", 900, 1200], ["2024", 1000, 1300], ["2025", 1100, 1250]]}
    assert chartsense.headlines(part, "fr") == []


def test_captions_follow_the_document_language():
    media = [office_media.chart_media(REGIONS, "c1", "fr")]
    assert media[0].spec["headline"] == "Orders : West en tête (1 350)"
    office_media.captions_in(media, "en")
    assert media[0].spec["headline"] == "Orders: West leads (1,350)"
    assert "Bar chart" in media[0].alt
