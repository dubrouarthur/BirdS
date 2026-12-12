"""Offline contract of the private Office pilot. No Office account or local host needed."""

import re
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree

MANIFEST = Path(__file__).resolve().parents[1] / "microsoft365" / "manifest.xml"
OFFICE = "{http://schemas.microsoft.com/office/appforoffice/1.1}"
PANE = "https://localhost:3000/microsoft365/"


def test_office_pilot_is_a_document_task_pane():
    root = ElementTree.parse(MANIFEST).getroot()
    assert root.tag == OFFICE + "OfficeApp"
    assert root.get("{http://www.w3.org/2001/XMLSchema-instance}type") == "TaskPaneApp"
    assert str(UUID(root.findtext(OFFICE + "Id"))) == root.findtext(OFFICE + "Id")
    assert re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){0,3}", root.findtext(OFFICE + "Version"))
    assert sorted(host.get("Name") for host in root.findall(f"{OFFICE}Hosts/{OFFICE}Host")) == [
        "Document", "Presentation", "Workbook",
    ]
    assert root.findtext(OFFICE + "Permissions") == "ReadWriteDocument"
    assert root.findtext(OFFICE + "DefaultLocale") == "fr-FR"
    for field in ("DisplayName", "Description"):
        setting = root.find(OFFICE + field)
        default = setting.get("DefaultValue")
        localized = {item.get("Locale"): item.get("Value") for item in setting.findall(OFFICE + "Override")}
        assert default and localized["en-US"] and localized["en-US"] != default


def test_office_pilot_keeps_all_executable_locations_off_the_chat_origin():
    root = ElementTree.parse(MANIFEST).getroot()
    assert root.find(OFFICE + "AppDomains") is None
    assert root.find(".//{*}VersionOverrides") is None
    source = root.find(f"{OFFICE}DefaultSettings/{OFFICE}SourceLocation")
    assert source.get("DefaultValue") == PANE
    assert not list(source)  # A locale override could silently move the task pane to another origin.
    for tag, size in (("IconUrl", 32), ("HighResolutionIconUrl", 64)):
        assert root.find(OFFICE + tag).get("DefaultValue") == f"{PANE}icon-{size}.png"
    assert root.find(OFFICE + "SupportUrl").get("DefaultValue") == "https://www.askbird.io/a-propos/#contact"
