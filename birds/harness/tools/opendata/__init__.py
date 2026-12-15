"""Open-data tools (keyless, licence-clean public APIs): holidays and working days, entity cards, official
statistics drawn as charts, public tenders, scholarly works, communes and addresses, road routes. See docs/WEB.md « Données
ouvertes » and birds/opendata_schemas.py for the schemas the model sees when the harness routes one in."""

from .about import about_bird
from .air import air_quality
from .calendar import work_calendar
from .commune import find_commune
from .demarches import find_demarche
from .dpe import energy_label
from .energy import energy_now
from .entity import lookup_entity
from .finance import get_quote
from .fuel import fuel_prices
from .groundwater import groundwater_level
from .identifier import check_identifier
from .medicine import find_medicine
from .papers import find_papers
from .plot import plot_function
from .risks import natural_risks
from .route import route_travel
from .schools import find_school
from .stations import station_traffic
from .stats import get_statistics
from .tenders import find_tenders
from .water import water_quality

OPENDATA_TOOLS = {
    "work_calendar": work_calendar,
    "lookup_entity": lookup_entity,
    "get_statistics": get_statistics,
    "find_tenders": find_tenders,
    "find_papers": find_papers,
    "find_commune": find_commune,
    "get_quote": get_quote,
    "plot_function": plot_function,  # the scientific grapher: computed here, no network
    "route_travel": route_travel,
    "check_identifier": check_identifier,  # IBAN, SIREN/SIRET, VAT: computed here, VIES for VAT
    "water_quality": water_quality,  # tap water: the health agencies' checks (Hub'Eau)
    "groundwater_level": groundwater_level,
    "station_traffic": station_traffic,
    "energy_now": energy_now,  # the French electricity mix now (RTE éCO2mix via ODRÉ) and the greener slot
    "find_demarche": find_demarche,  # Service-Public.gouv.fr fiches (DILA): the local weekly index, no network
    "about_bird": about_bird,  # Bird's own company facts (the press kit): local, no network
    "air_quality": air_quality,  # the air and the pollens at a place (Open-Meteo, CAMS forecasts)
    "natural_risks": natural_risks,  # known risks at a French address or commune (Géorisques)
    "energy_label": energy_label,  # energy labels (DPE) of a commune or postcode, aggregates only (ADEME)
    "find_medicine": find_medicine,  # a medicine's official record (public medicines database): the local index
    "fuel_prices": fuel_prices,  # the cheapest stations for a fuel near a French place (government open data)
    "find_school": find_school,  # the schools of a French commune or postcode (the Ministry's directory)
}
from .brief import get_brief  # noqa: E402  (the morning brief: the tools above, cut to one card)

OPENDATA_TOOLS["get_brief"] = get_brief
from birds.harness.tools.draw import draw_scene  # noqa: E402  (Bird's drawings: named shapes, no network)

OPENDATA_TOOLS["draw_scene"] = draw_scene
from .recipe import find_recipe  # noqa: E402  (recipes: Bird's search and guarded page fetch, schema.org/Recipe)

OPENDATA_TOOLS["find_recipe"] = find_recipe
from birds.harness.tools.diagram import make_diagram  # noqa: E402  (Bird's diagrams: Mermaid read and drawn here)
from birds.harness.tools.qr import make_qr  # noqa: E402  (QR codes: segno, local, nothing logged)

OPENDATA_TOOLS["make_diagram"] = make_diagram
OPENDATA_TOOLS["make_qr"] = make_qr
from birds.harness.tools.connectors import (
    connect_mcp,  # noqa: E402  (MCP connectors from the chat: a card, never a connection)
)

OPENDATA_TOOLS["connect_mcp"] = connect_mcp

__all__ = ["OPENDATA_TOOLS"]
