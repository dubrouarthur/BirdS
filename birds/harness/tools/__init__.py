"""The product tools (8 trained ones + make_chart + the routed widget tools). Each takes arguments already validated
against its schema (birds.tools) and a Context."""

from birds.harness.chartedit import edit_chart
from birds.harness.tools.actions import draft_email, file_job, run_command, run_python
from birds.harness.tools.chart import make_chart
from birds.harness.tools.company import find_company
from birds.harness.tools.files import make_document, make_sheet, make_slides, read_file
from birds.harness.tools.fx import convert_currency
from birds.harness.tools.places import find_places
from birds.harness.tools.weather import get_weather
from birds.harness.tools.web import (
    BraveBackend,
    SearxngBackend,
    StaticBackend,
    TavilyBackend,
    WikipediaBackend,
    make_search,
    read_page,
    web_search,
)

TOOLS = {
    "web_search": web_search,
    "read_page": read_page,
    "read_file": read_file,
    "draft_email": draft_email,
    "make_slides": make_slides,
    "make_document": make_document,
    "make_sheet": make_sheet,
    "run_python": run_python,
    "make_chart": make_chart,
    "edit_chart": edit_chart,
    "find_places": find_places,
    "find_company": find_company,
    "convert_currency": convert_currency,
    "get_weather": get_weather,
}
# --- open data (birds/harness/tools/opendata)
from birds.harness.tools.opendata import OPENDATA_TOOLS  # noqa: E402

TOOLS.update(OPENDATA_TOOLS)
# --- end open data
# --- personal recall (birds/harness/tools/recall.py): the person's own exchanges, deliverables and notes
from birds.harness.tools.recall import memory_forget, memory_lookup, open_deliverable, recall  # noqa: E402

TOOLS.update({"recall": recall, "open_deliverable": open_deliverable, "memory_lookup": memory_lookup,
              "memory_forget": memory_forget})  # fmt: skip
# --- knowledge bases (birds/harness/tools/knowledge.py): the passages of the person's own documents
from birds.harness.tools.knowledge import search_knowledge  # noqa: E402

TOOLS["search_knowledge"] = search_knowledge
TOOLS["run_command"] = run_command  # the console of Bird Runner (birds/console_schemas.py)
TOOLS["file_job"] = file_job  # vetted file jobs on Bird Runner (birds/harness/filejobs.py)
from birds.harness.tools.site import look_at_site  # noqa: E402

TOOLS["look_at_site"] = look_at_site  # « inspire-toi de ce site » (docs/LOOK_AT_SITE.md)

__all__ = [
    "TOOLS",
    "BraveBackend",
    "SearxngBackend",
    "StaticBackend",
    "TavilyBackend",
    "WikipediaBackend",
    "make_search",
]
