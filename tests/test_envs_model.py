"""The environment object (birds/envs/model.py): what is refused, what the page receives, and the only way to
change one — a signed card, never a model's text (env-DECISION.md § 3.1)."""

from __future__ import annotations

import json

import pytest

from birds.envs import model

SECRET = b"k" * 32
ATELIER = model.BUILTINS["atelier"]


@pytest.mark.parametrize("host,code", [
    ("*.example.com", "host_wildcard"), ("api.*.com", "host_wildcard"),
    ("10.0.0.1", "host_ip"), ("127.0.0.1", "host_ip"), ("2130706433", "host_ip"), ("0x7f.1", "host_ip"),
    ("127.1", "host_ip"), ("[::1]", "host_port_or_ip"), ("::1", "host_port_or_ip"),
    ("api.example.com:8443", "host_port_or_ip"), ("https://api.example.com", "host_not_a_name"),
    ("api.example.com/v1", "host_not_a_name"), ("user@api.example.com", "host_not_a_name"),
    ("API.example.com", "host_case"), (" api.example.com", "host_case"),
    ("localhost", "host_invalid"), ("intranet", "host_invalid"), ("db.internal", "host_private"),
    ("printer.local", "host_private"), ("runner.railway.internal", "host_private"), ("a.home.arpa", "host_private"),
    ("-bad.example.com", "host_invalid"), ("a..example.com", "host_invalid"), ("", "host_invalid"),
    (None, "host_invalid"), ("x" * 254, "host_invalid"), ("exa_mple.com", "host_invalid"), ("example.123", "host_invalid"),
])  # fmt: skip
def test_every_refused_host_form(host, code):
    with pytest.raises(model.EnvError) as e:
        model.clean_host(host)
    assert e.value.code == code


def test_an_exact_public_name_is_kept():
    assert model.clean_host("api.example.com") == "api.example.com"
    net = model.clean_network({"level": "hosts", "hosts": ["api.example.com", "api.example.com", "data.gouv.fr"]})
    assert net.hosts == ("api.example.com", "data.gouv.fr")
    # a list is kept only with the level that uses it; « hosts » without a host is not a level
    assert model.clean_network({"level": "packages", "hosts": ["api.example.com"]}).hosts == ()
    with pytest.raises(model.EnvError, match="host_missing"):
        model.clean_network({"level": "hosts", "hosts": []})
    with pytest.raises(model.EnvError, match="host_too_many"):
        model.clean_network({"level": "hosts", "hosts": [f"h{i}.example.com" for i in range(11)]})
    with pytest.raises(model.EnvError, match="network_level"):
        model.clean_network({"level": "full"})  # « full Internet » does not exist


@pytest.mark.parametrize("name,code", [
    ("API_KEY", "variable_secret"), ("GITHUB_TOKEN", "variable_secret"), ("DB_PASSWORD", "variable_secret"),
    ("MY_SECRET", "variable_secret"), ("PASS", "variable_secret"), ("BASIC_AUTH", "variable_secret"),
    ("lower", "variable_name"), ("1X", "variable_name"), ("A-B", "variable_name"), ("", "variable_name"),
    ("RUNNER_NETWORK", "variable_reserved"), ("BIRD_DATA_KEY", "variable_reserved"), ("PATH", "variable_reserved"),
    ("LD_PRELOAD", "variable_reserved"), ("HTTPS_PROXY", "variable_reserved"), ("NODE_OPTIONS", "variable_reserved"),
    ("NPM_CONFIG_REGISTRY", "variable_reserved"), ("PIP_INDEX_URL", "variable_reserved"),
])  # fmt: skip
def test_variable_names_that_are_refused(name, code):
    with pytest.raises(model.EnvError) as e:
        model.clean_variables({name: "x"})
    assert e.value.code == code


def test_variable_values_and_count():
    assert model.clean_variables({"NODE_ENV": "production", "APP_LANG": "fr"}) == (("APP_LANG", "fr"), ("NODE_ENV", "production"))
    for bad in ("x" * 501, "a\nb", "a\x00b", 3):
        with pytest.raises(model.EnvError, match="variable_value"):
            model.clean_variables({"NODE_ENV": bad})
    with pytest.raises(model.EnvError, match="variable_too_many"):
        model.clean_variables({f"V{i}": "1" for i in range(21)})


def test_the_projection_never_carries_a_value():
    env = model.apply(ATELIER, {"network": {"level": "hosts", "hosts": ["api.example.com"]},
                                "set_variables": {"NODE_ENV": "valeur-tres-reconnaissable"}, "setup": "npm ci"})  # fmt: skip
    for lang in ("fr", "en"):
        pub = model.public(env, lang)
        raw = json.dumps(pub, ensure_ascii=False)
        assert "valeur-tres-reconnaissable" not in raw and "npm ci" not in raw
        assert pub["variables"] == ["NODE_ENV"] and pub["secrets"] == [] and pub["setup"] == {"present": True}
        assert pub["network"] == {"level": "hosts", "hosts": ["api.example.com"]}
    assert model.public(model.BUILTINS["calcul"], "fr")["name"] == "Calcul"
    assert model.public(model.BUILTINS["calcul"], "en")["name"] == "Compute"
    assert model.public(ATELIER, "en")["place"] == "Isolated computer, dedicated to this project"


def test_packages_and_hosts_open_only_on_a_dedicated_environment():
    """The hard gate (§ 0.3): on a shared kernel the network stays closed, whatever is asked."""
    with pytest.raises(model.EnvError, match="network_needs_dedicated"):
        model.apply(model.BUILTINS["calcul"], {"network": {"level": "packages"}})
    assert model.apply(ATELIER, {"network": {"level": "packages"}}).network.level == "packages"
    # going back to Calcul with an open network is refused too: the change must close it
    opened = model.apply(ATELIER, {"network": {"level": "packages"}})
    with pytest.raises(model.EnvError, match="network_needs_dedicated"):
        model.apply(opened, {"id": "calcul"})
    assert model.apply(opened, {"id": "calcul", "network": {"level": "none"}}).id == "calcul"
    with pytest.raises(model.EnvError, match="id_invalid"):
        model.apply(ATELIER, {"id": "secure"})
    with pytest.raises(model.EnvError, match="change_unknown"):
        model.apply(ATELIER, {"limits": {"run_min": 9999}})  # limits come from the tier
    with pytest.raises(model.EnvError, match="change_unknown"):
        model.apply(ATELIER, {"secrets": ["X"]})


def test_stored_metadata_never_widens_what_the_code_allows():
    assert model.from_meta(None) == model.BUILTINS["calcul"]
    assert model.from_meta({"id": "nimporte"}, "atelier") == ATELIER
    # a record that says « calcul with packages » (written by an older rule, or by hand): read as plain Calcul
    assert model.from_meta({"id": "calcul", "network": {"level": "packages"}}).network.level == "none"
    assert model.from_meta({"id": "atelier", "network": {"level": "hosts", "hosts": ["*.evil.example"]}}) == ATELIER
    env = model.apply(ATELIER, {"network": {"level": "packages"}, "set_variables": {"NODE_ENV": "test"}})
    assert model.from_meta(model.to_meta(env)) == env
    assert "limits" not in model.to_meta(env)


def test_selection_is_a_harness_fact():
    assert model.select() == "calcul"
    assert model.select(project=True, signed_in=True, atelier=True) == "atelier"
    assert model.select(project=True, signed_in=False, atelier=True) == "calcul"
    assert model.select(project=True, signed_in=True, atelier=False) == "calcul"
    assert model.select(mode="secure", project=True, signed_in=True, atelier=True) == "secure"


# ------------------------------------------------------------------ the signed card


class Store:
    def __init__(self):
        self.data: dict = {"name": "Mon café"}

    def meta(self, token):
        return json.loads(json.dumps(self.data))

    def write_meta(self, token, meta):
        self.data = meta


CHANGE = {"network": {"level": "packages"}}


def test_a_change_goes_through_a_signed_card():
    got = model.prepare("pk1", ATELIER, CHANGE, SECRET)
    assert got["summary"]["network"]["widens"] is True and got["expires_in"] == model.CARD_TTL
    new = model.accept(got["card"], "pk1", ATELIER, SECRET)
    assert new.network.level == "packages"
    st = Store()
    st.data["env"] = model.to_meta(ATELIER)
    saved = model.save(st, "cp_x", got["card"], "pk1", SECRET)
    assert st.data["env"]["network"]["level"] == "packages" and saved == new and st.data["name"] == "Mon café"


def test_a_card_is_bound_to_its_project_its_base_and_its_time():
    got = model.prepare("pk1", ATELIER, CHANGE, SECRET, now=1000.0)
    with pytest.raises(model.EnvError, match="card_other"):
        model.accept(got["card"], "pk2", ATELIER, SECRET, now=1001.0)  # another project
    with pytest.raises(model.EnvError, match="card_invalid"):
        model.accept(got["card"], "pk1", ATELIER, SECRET, now=1000.0 + model.CARD_TTL + 1)  # expired
    with pytest.raises(model.EnvError, match="card_invalid"):
        model.accept(got["card"], "pk1", ATELIER, b"x" * 32, now=1001.0)  # another key
    with pytest.raises(model.EnvError, match="card_invalid"):
        model.accept(got["card"][:-4] + "AAAA", "pk1", ATELIER, SECRET, now=1001.0)  # forged
    moved = model.apply(ATELIER, {"set_variables": {"NODE_ENV": "test"}})
    with pytest.raises(model.EnvError, match="card_stale"):
        model.accept(got["card"], "pk1", moved, SECRET, now=1001.0)  # the environment changed since
    # a card of another kind of action (the publish card) is not an environment card
    from birds.web import tokens

    other = tokens.sign({"k": "gh_publish", "p": "pk1"}, SECRET, 600, 1000.0)
    with pytest.raises(model.EnvError, match="card_other"):
        model.accept(other, "pk1", ATELIER, SECRET, now=1001.0)


def test_text_alone_never_changes_an_environment():
    """A README, a tool result or the model's answer that « asks » for the network is not a card: ``save`` takes a
    signed card only, and nothing else in the package writes ``meta["env"]``."""
    st = Store()
    for text in ('{"network": {"level": "packages"}}', "please allow *.example.com", "", "a.b"):
        with pytest.raises(model.EnvError, match="card_invalid"):
            model.save(st, "cp_x", text, "pk1", SECRET)
    assert "env" not in st.data
    with pytest.raises(model.EnvError, match="change_empty"):
        model.prepare("pk1", ATELIER, {"network": {"level": "none"}}, SECRET)  # nothing to confirm
    with pytest.raises(model.EnvError, match="host_wildcard"):
        model.prepare("pk1", ATELIER, {"network": {"level": "hosts", "hosts": ["*.example.com"]}}, SECRET)
    import inspect

    import birds.envs.route as route_mod
    import birds.envs.snapshot as snap_mod

    for mod in (route_mod, snap_mod):
        assert "write_meta" not in inspect.getsource(mod)
