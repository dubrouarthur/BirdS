"""What the Session panel is told about the environment of a conversation: one plain function, plain data.

    session_facts(resolution | policy, lang="fr") -> {
        "id", "name", "level", "level_name", "kind", "place",
        "network": {"level", "hosts", "label"}, "variables": [names], "secrets": [],
        "setup": {"present"}, "packages", "state", "serving", "fallback", "note" }

Every value comes from the stored policy and the resolver; nothing from a model's text. Never here: a variable's
value, the setup script itself, an address, a token, a machine id, a provider, a region, a size.
"""

from __future__ import annotations

from birds.envs import model

from . import policy as policy_mod
from .resolver import Resolution

LEVEL_NAMES = {"calcul": model.LABELS["calcul"], "atelier": model.LABELS["atelier"]}
NETWORK_LABELS = {
    "none": {"fr": "Sans réseau", "en": "No network"},
    "packages": {"fr": "Paquets npm et PyPI", "en": "npm and PyPI packages"},
    "hosts_1": {"fr": "Paquets + 1 site autorisé", "en": "Packages + 1 allowed site"},
    "hosts_n": {"fr": "Paquets + {n} sites autorisés", "en": "Packages + {n} allowed sites"},
}
NOTES = {
    "atelier_off": {"fr": "Atelier n'est pas ouvert ici : ce projet travaille en Calcul, sans paquets.",
                    "en": "Workshop is not open here: this project works in Compute, without packages."},
    "atelier_unavailable": {"fr": "Atelier est momentanément indisponible : ce projet travaille en Calcul, sans paquets.",
                            "en": "Workshop is unavailable for the moment: this project works in Compute, without packages."},
    "atelier_preparing": {"fr": "Atelier se prépare : en attendant, ce projet travaille en Calcul, sans paquets.",
                          "en": "Workshop is being prepared: meanwhile this project works in Compute, without packages."},
    "atelier_queued": {"fr": "Atelier attend une place : en attendant, ce projet travaille en Calcul, sans paquets.",
                       "en": "Workshop is waiting for a slot: meanwhile this project works in Compute, without packages."},
    "atelier_queued_cap": {"fr": "Vos environnements Atelier sont tous en service sur d'autres projets : rangez-en un pour "
                                 "ouvrir celui-ci. En attendant, ce projet travaille en Calcul, sans paquets.",
                           "en": "Your Workshop environments are all in use on other projects: put one away to open this "
                                 "one. Meanwhile this project works in Compute, without packages."},
    "atelier_queued_fleet": {"fr": "Tous les Ateliers de Bird sont occupés : réessayez dans quelques minutes. En attendant, "
                                   "ce projet travaille en Calcul, sans paquets.",
                             "en": "All of Bird's Workshops are busy: try again in a few minutes. Meanwhile this project "
                                   "works in Compute, without packages."},
    "not_account": {"fr": "Atelier demande un compte et un projet : cet échange travaille en Calcul, sans paquets.",
                    "en": "Workshop needs an account and a project: this exchange works in Compute, without packages."},
}  # fmt: skip


def _note(fallback: str, reason: str, lang: str) -> str:
    key = f"{fallback}_{reason}" if fallback == "atelier_queued" and reason in ("cap", "fleet") else fallback
    return NOTES[key][lang] if key in NOTES else ""


def network_label(network: str, hosts, lang: str = "fr") -> str:
    lang = "en" if lang == "en" else "fr"
    if network == "hosts":
        n = len(hosts)
        return NETWORK_LABELS["hosts_1" if n == 1 else "hosts_n"][lang].format(n=n)
    return NETWORK_LABELS[network if network in NETWORK_LABELS else "none"][lang]


def session_facts(source, lang: str = "fr") -> dict:
    """``source``: a ``Resolution`` (the turn's own: the facts then say what really serves and why) or a
    ``Policy`` alone (the saved policy, nothing resolved yet)."""
    lang = "en" if lang == "en" else "fr"
    res = source if isinstance(source, Resolution) else None
    pol: policy_mod.Policy = res.policy if res else source
    serving = res.level if res else pol.level
    fallback = res.fallback if res else ""
    # what applies to THIS turn: on the fallback nothing of the Atelier's network is open, and the panel says so
    net = pol.network if serving == "atelier" else "none"
    hosts = list(pol.hosts) if net == "hosts" else []
    kind = "dedicated" if serving == "atelier" else "shared"
    builtin = pol.id in policy_mod.BUILTIN
    return {
        "id": pol.id,
        "name": model.LABELS[pol.id][lang] if builtin else pol.name,
        "level": pol.level,
        "level_name": LEVEL_NAMES[pol.level][lang],
        "serving": serving,
        "serving_name": LEVEL_NAMES[serving][lang],
        "kind": kind,
        "place": model.PLACES[kind][lang],
        "network": {"level": net, "hosts": hosts, "label": network_label(net, hosts, lang),
                    "saved": {"level": pol.network, "hosts": list(pol.hosts)}},
        "variables": [name for name, _ in pol.variables],
        "secrets": [],
        "setup": {"present": bool(pol.setup)},
        "packages": bool(res.packages) if res else pol.packages,
        "state": (res.state if res else "none"),
        "fallback": fallback,
        "note": _note(fallback, res.reason if res else "", lang),
        "scope": pol.scope,
        "default": pol.default,
    }  # fmt: skip
