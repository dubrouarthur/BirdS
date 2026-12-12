"""A return to the start needs evidence of the intermediate state on the same page."""
import pytest

from tests.test_edit_failures import play, runner_cfg  # noqa: F401

EDIT = {"do": "type", "target": "#amount", "text": "120"}
CLICK = {"do": "click", "target": "Remise à zéro"}
BEFORE = "Partage d'une addition 24,00 € par personne Remise à zéro"
AFTER = "Partage d'une addition 30,00 € par personne Remise à zéro"
CHECKS = [
    {"name": "modifier", "steps": [EDIT], "expect": {"text": "30,00 € par personne"}},
    {"name": "restaurer", "steps": [EDIT, CLICK], "expect": {"text": "24,00 € par personne"}},
]


class Browser:
    def __init__(self, intermediate=AFTER, final=BEFORE, timed=False, probe=False):
        self.intermediate, self.final, self.timed = intermediate, final, timed
        self.probe, self.batches = probe, []

    def post(self, url, json=None, **kw):
        items = []
        self.batches.append(json["accept"])
        for c in json["accept"]:
            if c["name"] == "__bird_after_input" and not self.probe:
                continue
            initial = c["name"] == "__bird_at_load"
            reset = c["name"] == "restaurer"
            text = BEFORE if initial else self.final if reset else self.intermediate
            ok = c["expect"].get("text", "") in text
            if "gone" in c["expect"]:
                ok = ok and c["expect"]["gone"] not in text
            timed = self.timed and not (initial or reset)
            items.append({"name": c["name"], "ran": not timed, "timeout": timed, "pass": ok and not timed,
                          "facts": {"text_after": text, "text_changed": text != BEFORE,
                                    **({"text_before": BEFORE, "text_at_start": reset} if self.timed else {})}})
        return type("Response", (), {"status_code": 200, "json": lambda self: {"ok": True, "accept": items}})()


def test_only_a_proven_return_to_the_initial_value_passes(runner_cfg):  # noqa: F811
    result = play(runner_cfg, Browser(), CHECKS)
    assert result.ok and result.outcomes[-1].facts["return_verified"]
    assert not play(runner_cfg, Browser(final=AFTER), CHECKS).ok
    assert not play(runner_cfg, Browser(), CHECKS[1:]).ok


def test_missing_intermediate_state_uses_the_same_browser_batch(runner_cfg):  # noqa: F811
    browser = Browser(probe=True)
    result = play(runner_cfg, browser, CHECKS[1:])
    assert result.ok and len(result.played) == 1 and len(browser.batches) == 2
    prefix = browser.batches[-1][1]
    assert prefix["steps"] == [dict(EDIT, enter=False)] and prefix["expect"] == {"gone": "24,00 € par personne"}
    assert not play(runner_cfg, Browser(probe=True, intermediate=BEFORE), CHECKS[1:]).ok
    assert not play(runner_cfg, Browser(probe=True, final=AFTER), CHECKS[1:]).ok
    assert not play(runner_cfg, Browser(probe=True, timed=True), CHECKS[1:]).ok


@pytest.mark.parametrize("browser", [
    Browser(intermediate=BEFORE + " " + AFTER), Browser(intermediate=AFTER + "a" * 250),
    Browser(final=AFTER + " " + BEFORE), Browser(timed=True),
])
def test_no_pass_on_a_partial_or_inconclusive_observation(runner_cfg, browser):  # noqa: F811
    assert not play(runner_cfg, browser, CHECKS).ok


@pytest.mark.parametrize("change", [{"page": "other.html"}, {"steps": [{**EDIT, "text": "127"}]}])
def test_cross_page_and_different_inputs_are_no_proof(runner_cfg, change):  # noqa: F811
    assert not play(runner_cfg, Browser(), [{**CHECKS[0], **change}, CHECKS[1]]).ok
