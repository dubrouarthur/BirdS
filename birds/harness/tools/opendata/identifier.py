"""check_identifier: is this IBAN, SIREN, SIRET or intra-community VAT number right?

The checks a model cannot be trusted with are computed here (birds/harness/identifiers.py: mod 97, Luhn, the French
VAT key, each country's format). Two lookups complete them, both official and keyless:

- a SIREN or SIRET whose key is right is looked up in the Annuaire des entreprises (the existing find_company tool:
  recherche-entreprises.api.gouv.fr, Licence Ouverte 2.0), so the card says whose number it is;
- a VAT number whose format is right is checked in VIES, the European Commission's VAT Information Exchange System
  (``ec.europa.eu/taxation_customs/vies/rest-api``): registered or not on the day asked, with the holder's name when
  the member state publishes it. If VIES or the member state does not answer, the card says « format only ».

Privacy: an IBAN never leaves the server (no lookup at all); no identifier is written to a log (the audit line keeps
the kind and a masked value, ``guard.private_args``), and a VIES answer is never cached.
"""

from __future__ import annotations

from birds.harness import identifiers as I
from birds.harness.guard import Blocked, ToolError

from . import countries, http

VIES = "https://ec.europa.eu/taxation_customs/vies/rest-api/ms/{cc}/vat/{num}"
VIES_PAGE = "https://ec.europa.eu/taxation_customs/vies/"
VIES_SOURCE = {
    "label": "VIES — Commission européenne",
    "url": VIES_PAGE,
    "license": {"label": "Conditions de réutilisation de la Commission européenne",
                "url": "https://commission.europa.eu/legal-notice_fr"},
}  # fmt: skip
LOCAL_SOURCE = {
    "fr": {"label": "Calcul de Bird (ISO 13616, ISO 7064, clé de Luhn)", "url": "",
           "license": {"label": "normes publiques, aucun envoi", "url": ""}},
    "en": {"label": "Computed by Bird (ISO 13616, ISO 7064, Luhn key)", "url": "",
           "license": {"label": "public standards, nothing sent", "url": ""}},
}  # fmt: skip
REGISTER_SOURCE = {
    "label": "Annuaire des entreprises",
    "url": "https://annuaire-entreprises.data.gouv.fr/",
    "license": {"label": "Licence Ouverte 2.0", "url": "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"},
}
# VIES « userError » values that mean « could not be checked now », not « invalid »
_VIES_DOWN = {"MS_UNAVAILABLE", "MS_MAX_CONCURRENT_REQ", "GLOBAL_MAX_CONCURRENT_REQ", "SERVICE_UNAVAILABLE", "TIMEOUT",
              "VAT_BLOCKED", "IP_BLOCKED"}  # fmt: skip


def _country(code: str, lang: str) -> dict:
    name = ""
    try:
        name = countries.name(code, lang) or ""
    except Exception:
        name = ""
    return {"code": code, "name": name if name and name != code else ""}


def _vies(ctx, prefix: str, number: str) -> dict:
    """{state: registered | unregistered | unavailable, name, address, date}: VIES's own answer, nothing added."""
    u = VIES.format(cc=prefix, num=number)
    data = None
    for attempt in (0, 1):
        try:
            data = http.get(ctx, u, store=False, retry=False)
        except (ToolError, Blocked):
            return {"state": "unavailable"}
        err = str(data.get("userError") or "") if isinstance(data, dict) else "?"
        if err == "MS_MAX_CONCURRENT_REQ" and attempt == 0 and getattr(ctx, "recorded", None) is None:
            from birds.harness import geo

            geo.POLICY.sleep(1.5)  # the member state's node is busy: one polite second try
            continue
        break
    if not isinstance(data, dict) or "isValid" not in data:
        return {"state": "unavailable"}
    err = str(data.get("userError") or "")
    date = http.clean(data.get("requestDate"), 30)[:10]
    if data.get("isValid") is True:
        def known(x):
            x = http.clean(x, 200)
            return "" if x.strip("- ") == "" else x

        return {"state": "registered", "name": known(data.get("name")), "date": date,
                "address": known(" ".join(str(data.get("address") or "").split()))}  # fmt: skip
    if err in _VIES_DOWN or (err and err not in ("INVALID", "INVALID_INPUT", "VALID")):
        return {"state": "unavailable", "reason": err[:40]}
    return {"state": "unregistered", "date": date}


def _company(ctx, siren: str) -> dict | None:
    """The register's record of a SIREN (through find_company), or None when the register cannot be reached; a
    number absent from the register gives {"found": False}."""
    from birds.harness.tools.company import find_company

    try:
        find_company({"name": siren}, ctx)
    except (ToolError, Blocked):
        ctx.step_info = None
        return None
    info, ctx.step_info = dict(ctx.step_info or {}), None
    w = info.get("widget")
    if not isinstance(w, dict) or str(w.get("siren") or "") != siren:
        return {"found": False}
    return {"found": True, "name": http.clean(w.get("name"), 120), "status": w.get("status") or "",
            "legal_form": http.clean(w.get("legal_form"), 80), "commune": http.clean(w.get("commune"), 60),
            "closed_on": w.get("closed_on") or "", "url": (w.get("source") or {}).get("url") or "",
            "natural_person": bool(w.get("natural_person"))}  # fmt: skip


def check_identifier(args: dict, ctx) -> str:
    lang = http.lang_of(ctx)
    fr = lang == "fr"
    raw = " ".join(str(args.get("value") or "").split())[:60]
    res = I.check(raw, str(args.get("kind") or ""))
    if res is None:
        raise ToolError(
            "this is not an IBAN, a SIREN (9 digits), a SIRET (14 digits) or a VAT number (country prefix + number): "
            "say so in one sentence and ask the user to paste the identifier; never judge its validity yourself"
        )
    kind = res["kind"]
    sources = [dict(LOCAL_SOURCE[lang])]
    w = {"type": "identifier", "v": 1, "kind": kind, "value": res["pretty"], "local": bool(res["valid"]),
         "checks": [{"id": k, "ok": v} for k, v in res["checks"].items()]}  # fmt: skip
    cite = None
    lines: list[str] = []
    yes, no = ("oui", "non") if fr else ("yes", "no")

    if kind == "iban":
        w["country"] = _country(res["country"], lang)
        w["expected_length"], w["length"] = res.get("expected_length"), len(res["value"])
        for k in ("bank_code", "branch_code", "bank"):
            if res.get(k):
                w[k] = res[k]
        w["status"] = "valid" if res["valid"] else "invalid"
        c = res["checks"]
        where = w["country"]["name"] or res["country"]
        if fr:
            lines.append(f"IBAN {res['pretty']} : {'VALIDE' if res['valid'] else 'INVALIDE'} (calcul exact de Bird).")
            lines.append(f"Pays : {where if c['country'] else 'code pays inconnu du registre IBAN'}. "
                         + (f"Longueur : {len(res['value'])} caractères, attendu {res['expected_length']}. "
                            if c["country"] else "")
                         + (f"Contrôle mod 97 : {yes if c['mod97'] else no}." if c["mod97"] is not None else
                            "Contrôle mod 97 : non calculé (longueur ou pays incorrect)."))  # fmt: skip
            if "rib" in c:
                lines.append(f"Code banque {res['bank_code']}, code guichet {res['branch_code']}, clé RIB "
                             f"{'correcte' if c['rib'] else 'incorrecte'}."
                             + (f" Banque d'après le code : {res['bank']}." if res.get("bank") else ""))  # fmt: skip
            lines.append("Un IBAN valide est bien formé ; cela ne prouve ni que le compte existe ni à qui il "
                         "appartient : dis-le si l'utilisateur veut payer quelqu'un.")  # fmt: skip
        else:
            lines.append(f"IBAN {res['pretty']}: {'VALID' if res['valid'] else 'INVALID'} (computed exactly by Bird).")
            lines.append(f"Country: {where if c['country'] else 'country code unknown to the IBAN registry'}. "
                         + (f"Length: {len(res['value'])} characters, expected {res['expected_length']}. "
                            if c["country"] else "")
                         + (f"Mod 97 check: {yes if c['mod97'] else no}." if c["mod97"] is not None else
                            "Mod 97 check: not computed (wrong length or country)."))  # fmt: skip
            if "rib" in c:
                lines.append(f"Bank code {res['bank_code']}, branch code {res['branch_code']}, RIB key "
                             f"{'right' if c['rib'] else 'wrong'}."
                             + (f" Bank from its code: {res['bank']}." if res.get("bank") else ""))  # fmt: skip
            lines.append("A valid IBAN is well formed; it proves neither that the account exists nor whose it is: "
                         "say so if the user is about to pay someone.")  # fmt: skip

    elif kind in ("siren", "siret"):
        name = kind.upper()
        w["status"] = "valid" if res["valid"] else "invalid"
        if res.get("vat"):
            w["vat"] = res["vat"]
        if res.get("la_poste"):
            w["la_poste"] = True
        comp = _company(ctx, res["siren"]) if res["valid"] else None
        if res["valid"]:
            w["checks"].append({"id": "register", "ok": None if comp is None else bool(comp.get("found"))})
        if comp and comp.get("found"):
            w["company"] = comp
            w["siren"] = res["siren"]
            sources.append(dict(REGISTER_SOURCE))
            cite = http.cite(ctx, comp["url"] or REGISTER_SOURCE["url"])
        if fr:
            lines.append(f"{name} {res['pretty']} : clé de Luhn {'CORRECTE' if res['valid'] else 'INCORRECTE'} "
                         "(calcul exact de Bird)." if res["checks"]["digits"] else
                         f"{name} {res['pretty']} : INVALIDE, il faut 9 chiffres (SIREN) ou 14 (SIRET).")  # fmt: skip
            if comp and comp.get("found"):
                state = "active" if comp["status"] == "active" else f"cessée ({comp.get('closed_on') or 'date inconnue'})"
                lines.append(f"Annuaire des entreprises : {comp['name']}, {state}"
                             + (f", {comp['commune']}" if comp.get("commune") else "") + f" [{cite}].")  # fmt: skip
            elif comp is not None:
                lines.append("Annuaire des entreprises : aucun établissement sous ce numéro (clé juste, numéro "
                             "non attribué ou non diffusé).")  # fmt: skip
            elif res["valid"]:
                lines.append("Annuaire des entreprises non consulté (service injoignable) : seule la clé est vérifiée.")
            if res.get("vat"):
                lines.append(f"Numéro de TVA intracommunautaire calculé à partir du SIREN : {res['vat']} (à confirmer "
                             "dans VIES si besoin).")  # fmt: skip
        else:
            lines.append(f"{name} {res['pretty']}: Luhn key {'RIGHT' if res['valid'] else 'WRONG'} (computed exactly "
                         "by Bird)." if res["checks"]["digits"] else
                         f"{name} {res['pretty']}: INVALID, 9 digits (SIREN) or 14 (SIRET) are needed.")  # fmt: skip
            if comp and comp.get("found"):
                state = "active" if comp["status"] == "active" else f"closed ({comp.get('closed_on') or 'date unknown'})"
                lines.append(f"French company register: {comp['name']}, {state}"
                             + (f", {comp['commune']}" if comp.get("commune") else "") + f" [{cite}].")  # fmt: skip
            elif comp is not None:
                lines.append("French company register: no establishment under this number (right key, number not "
                             "assigned or not public).")  # fmt: skip
            elif res["valid"]:
                lines.append("The company register was not reached: only the key is checked.")
            if res.get("vat"):
                lines.append(f"Intra-community VAT number computed from the SIREN: {res['vat']} (confirm in VIES if "
                             "needed).")  # fmt: skip

    else:  # vat
        w["country"] = _country(res["country"], lang)
        w["prefix"] = res["prefix"]
        if res.get("siren"):
            w["siren"] = res["siren"]
        if res.get("letter_key"):
            w["letter_key"] = True
        vies = _vies(ctx, res["prefix"], res["number"]) if res["checks"]["format"] else None
        if vies is not None:
            w["checks"].append({"id": "vies", "ok": {"registered": True, "unregistered": False}.get(vies["state"])})
            w["vies"] = vies
            sources.append(dict(VIES_SOURCE))
            cite = http.cite(ctx, VIES_PAGE)
        local_bad = not res["valid"]
        w["status"] = ("invalid" if local_bad or (vies and vies["state"] == "unregistered") else
                       "valid" if vies and vies["state"] == "registered" else "format_only")  # fmt: skip
        where = w["country"]["name"] or res["country"]
        if fr:
            if not res["checks"]["country"]:
                lines.append(f"Numéro de TVA {res['pretty']} : INVALIDE, « {res['prefix']} » n'est pas un préfixe "
                             "d'État membre.")  # fmt: skip
            elif not res["checks"]["format"]:
                lines.append(f"Numéro de TVA {res['pretty']} : INVALIDE, il ne respecte pas le format de {where}.")
            else:
                lines.append(f"Numéro de TVA {res['pretty']} ({where}) : format correct"
                             + (", clé française correcte" if res["checks"].get("key") else
                                ", clé française INCORRECTE" if res["checks"].get("key") is False else "") + ".")  # fmt: skip
                if vies["state"] == "registered":
                    who = f" au nom de {vies['name']}" if vies.get("name") else " (nom non communiqué par l'État membre)"
                    lines.append(f"VIES (Commission européenne), le {vies.get('date')} : numéro VALIDE, enregistré"
                                 f"{who}{', ' + vies['address'] if vies.get('address') else ''} [{cite}].")  # fmt: skip
                elif vies["state"] == "unregistered":
                    lines.append(f"VIES (Commission européenne), le {vies.get('date')} : numéro NON VALIDE, non "
                                 f"enregistré pour les échanges intracommunautaires [{cite}].")  # fmt: skip
                else:
                    lines.append("VIES n'a pas répondu (service ou État membre indisponible) : validité de FORMAT "
                                 "SEULE, dis-le clairement et propose de réessayer plus tard.")  # fmt: skip
        else:
            if not res["checks"]["country"]:
                lines.append(f"VAT number {res['pretty']}: INVALID, '{res['prefix']}' is not a member state prefix.")
            elif not res["checks"]["format"]:
                lines.append(f"VAT number {res['pretty']}: INVALID, it does not follow the format of {where}.")
            else:
                lines.append(f"VAT number {res['pretty']} ({where}): right format"
                             + (", right French key" if res["checks"].get("key") else
                                ", WRONG French key" if res["checks"].get("key") is False else "") + ".")  # fmt: skip
                if vies["state"] == "registered":
                    who = f" in the name of {vies['name']}" if vies.get("name") else " (name not given by the member state)"
                    lines.append(f"VIES (European Commission), on {vies.get('date')}: VALID number, registered"
                                 f"{who}{', ' + vies['address'] if vies.get('address') else ''} [{cite}].")  # fmt: skip
                elif vies["state"] == "unregistered":
                    lines.append(f"VIES (European Commission), on {vies.get('date')}: NOT VALID, not registered for "
                                 f"intra-community trade [{cite}].")  # fmt: skip
                else:
                    lines.append("VIES did not answer (service or member state unavailable): FORMAT ONLY, say so "
                                 "clearly and offer to try again later.")  # fmt: skip

    w["sources"] = sources
    w["source"], w["license"] = ({"label": sources[-1]["label"], "url": sources[-1]["url"]}, sources[-1]["license"])
    ctx.step_info = {"widget": w, "found": 1, "label": {"iban": "IBAN", "siren": "SIREN", "siret": "SIRET",
                                                        "vat": "TVA" if fr else "VAT"}[kind]}  # fmt: skip
    lines.append("Une fiche de vérification est affichée sous ta réponse : réponds en 1 ou 2 phrases avec ce verdict "
                 "exact, sans rien ajouter ni recalculer." if fr else
                 "A verification card is shown under your answer: answer in 1 or 2 sentences with this exact verdict, "
                 "adding and recomputing nothing.")  # fmt: skip
    return "\n".join(lines)
