"""Refusal from the runner is evidence even on shell exit 0."""
from types import SimpleNamespace

import pytest

from birds.harness.tools.actions import _workbench_notes, terminal_card


@pytest.mark.parametrize("host", ["api-adresse.data.gouv.fr", "data.geopf.fr", "example.com"])
def test_failed_download_successful_pipeline(host):
    got = {"egress": [{"host": host, "denied": 1, "down": 0}], "packages": True, "exit_code": 0}
    code = "curl -s https://" + host + " | head"
    notes = " ".join(_workbench_notes(SimpleNamespace(), got, code, "shell"))
    assert "exit code zero does not confirm" in notes
    assert ("find_commune" in notes) == (host != "example.com")
    assert terminal_card(code, got, [], "sh")["egress"] == got["egress"]


def test_cut_session_is_not_an_invitation_to_retry():
    got = {"blocked": True, "packages": True, "egress": [{"host": "data.geopf.fr", "denied": 1}]}
    notes = " ".join(_workbench_notes(SimpleNamespace(), got, "curl", "shell"))
    assert "Do not try again" in notes and "find_commune" not in notes
