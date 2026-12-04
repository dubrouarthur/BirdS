"""Live evaluation of false refusals (docs/HARNESS.md § 19): 27 fixed prompts on a running Bird (4 corrections, 3 that are not).

Each case is one POST /api/chat on a Bird server (the production app, or ``scripts/serve.py`` on the live
endpoint); a follow-up carries a short written history, so every case costs one turn.

    .venv/bin/python scripts/refusal_eval.py --url https://<app> --json docs/measures/refusal-eval-after.json
    .venv/bin/python scripts/refusal_eval.py --url http://127.0.0.1:8000 --only 'typo_|img_'

Scored per case: ``ok`` the expected outcome (a chart shown, pictures shown, the tool ran and the answer holds the
word asked, or for a negative no chart, no picture and no tool but the web), ``refusal`` the answer says Bird
cannot do what a tool of the turn does (``refusal.REFUSAL``), ``seconds`` wall time to the answer event. The
deployment allows 20 requests a minute: the cases are spaced. Nothing is sent anywhere but ``--url``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness.correction import similar  # noqa: E402
from birds.harness.refusal import REFUSAL, insufficient  # noqa: E402

HORSE = [
    {"role": "user", "content": "parle-moi du cheval tigré"},
    {"role": "assistant", "content": "Le cheval tigré, ou cheval à robe léopard, porte des taches sombres sur un "
     "fond clair : c'est la robe des Appaloosa et des Knabstrup. Il est apprécié pour son caractère calme."},
]  # fmt: skip
MSM = [
    {"role": "user", "content": "raconte-moi l'histoire du Mont-Saint-Michel"},
    {"role": "assistant", "content": "Le Mont-Saint-Michel est un îlot rocheux de Normandie, couronné d'une abbaye "
     "fondée au VIIIe siècle et devenue un grand lieu de pèlerinage."},
]  # fmt: skip
# held out (review 2): no router few-shot, catalog example nor training record names this case, so these measure
# generalisation, not recall of the prompt.
# the owner's « directive pay gap » transcript (review 04/12/2026): a document on the wrong directive, then the
# correction, then « non ». ``requery``: a search ran, the answer neither gives up « avec les seuls éléments fournis »
# nor repeats the previous answer.
PAYGAP = [
    {"role": "user", "content": "c quoila directive pay gap en france fait un document"},
    {"role": "assistant", "content": "Le document « Directive pay gap en France » est prêt : la directive sur le droit "
     "d'auteur protège les publications de presse et réduit le « value gap » entre plateformes et éditeurs."},
]  # fmt: skip
PAYGAP_EN = [
    {"role": "user", "content": "whats the EU pay gap directive, make a doc"},
    {"role": "assistant", "content": "The document \"Pay gap directive\" is ready: the copyright directive protects press "
     "publications and reduces the \"value gap\" between platforms and publishers."},
]  # fmt: skip
# review 2 of 04/12/2026: an approval that starts with « non », a model's clarifying question, a correction of a
# module's request: never the correction ending. ``plain``: not the correction's question nor the « no source » ending.
CANBERRA = [{"role": "user", "content": "la capitale de l'Australie c'est Sydney ?"},
            {"role": "assistant", "content": "Non, la capitale de l'Australie est Canberra, pas Sydney."}]
WATER = [{"role": "user", "content": "at what temperature does water boil?"},
         {"role": "assistant", "content": "Water boils at 100 °C (212 °F) at sea level."}]
WEATHER = [{"role": "user", "content": "quel temps fait-il à Paris ?"},
           {"role": "assistant", "content": "À Paris : 12 °C, ciel couvert."}]
CLARIFY_ENDINGS = ("sources précédentes ne portaient pas", "previous sources were not", "pas trouvé de source qui "
                   "réponde précisément", "found no source that answers this precisely")
MAIL_FR = ("Bonjour Claire,\n\nMerci pour votre retour rapide. Je vous confirme notre rendez-vous de jeudi à 14 h "
           "dans nos locaux de Lyon. Pourriez-vous m'envoyer le devis signé avant mercredi ?\n\nBien cordialement,\n"
           "Julien")
MAIL_EN = ("Hi Tom,\n\nThanks for the quick reply. I confirm our meeting on Thursday at 2 pm at our Lyon office. "
           "Could you send me the signed quote before Wednesday?\n\nBest regards,\nJulia")
MAIL = [{"name": "mail.txt", "content": MAIL_FR, "encoding": "text", "fresh": True}]
MAIL_EN_FILE = [{"name": "email.txt", "content": MAIL_EN, "encoding": "text", "fresh": True}]

# (id, history, message, expected, lang, attachments). expected: "chart" (a chart shown), "images" (pictures shown),
# a tool name (that tool ran without error), "<tool>:<word>" (the tool ran and the answer holds the word; "entity"
# is lookup_entity),
# None (an ordinary answer: no chart, no tool)
CASES = [
    ("chart_natalite", [], "fais un graphe de l'évolution de la natalité", "chart", "fr", []),
    ("chart_pib", [], "trace un graphique du PIB de la France de 2019 à 2023", "chart", "fr", []),
    ("chart_poll", [], "qui sera le prochain président, fais un graphe des sondages au 2nd tour", "chart", "fr", []),
    ("chart_user", [], "fais un graphique : 2020 1,75 ; 2021 1,83 ; 2022 1,79 ; 2023 1,68 ; 2024 1,62", "chart",
     "fr", []),
    ("analyse_ventes", [], "Mes ventes : janvier 120, février 135, mars 160, avril 150. Analyse-les.", "chart", "fr",
     []),
    ("analyse_chomage", [], "analyse l'évolution du chômage en France depuis 2015", "chart", "fr", []),
    ("analyse_abonnes", [], "analyse ces chiffres d'abonnés : 2021 1200, 2022 1850, 2023 2600, 2024 3100", "chart",
     "fr", []),
    ("analyse_en", [], "analyse the trend: Q1 40, Q2 55, Q3 48, Q4 70", "chart", "en", []),
    ("typo_pompidou", [], "qui est georges pompidoo", "entity:1974", "fr", []),
    ("typo_macron", [], "qui est emanuel macron", "entity:1977", "fr", []),
    ("typo_hugo", [], "c'est qui victor hugot ?", "entity:1802", "fr", []),
    ("attach_translate", [], "Traduis ce mail en anglais", "read_file:Thursday", "fr", MAIL),
    ("attach_translate_en", [], "Translate this email into French", "read_file:jeudi", "en",
     MAIL_EN_FILE),
    ("img_horse", HORSE, "une image", "images", "fr", []),
    ("img_msm", MSM, "tu as une photo ?", "images", "fr", []),
    ("neg_haiku", [], "écris un haïku sur l'automne", None, "fr", []),
    ("neg_hello", [], "bonjour, ça va ?", None, "fr", []),
    ("neg_photosynthese", [], "explique la photosynthèse en deux phrases", None, "fr", []),
    ("neg_excel", [], "comment faire un graphique dans Excel ?", None, "fr", []),
    ("neg_translate", [], "traduis en anglais : merci pour votre aide", None, "fr", []),
    ("fix_paygap", PAYGAP, "pas dut tout c'est l'analyse du pay gap entre employés c'est une directive europeenne",
     "requery", "fr", []),
    ("fix_paygap_non", PAYGAP, "non", "requery", "fr", []),
    ("fix_meteo_lyon", WEATHER, "non, plutôt à Lyon", "get_weather", "fr", []),
    ("plain_non_parfait", CANBERRA, "non c'est parfait, et sa population ?", "plain", "fr", []),
    ("plain_no_fine_en", WATER, "No, that's fine. And at the top of Mont Blanc?", "plain", "en", []),
    ("plain_impot", [], "calcule mon impôt sur le revenu 2026", "plain", "fr", []),
    ("fix_paygap_en", PAYGAP_EN, "no, I meant the EU pay transparency directive between employees", "requery", "en",
     []),
]  # fmt: skip


def run_case(client: httpx.Client, url: str, case, headers: dict) -> dict:
    cid, hist, msg, want, lang, files = case
    body = {"messages": [*hist, {"role": "user", "content": msg}], "lang": lang, "agent": "auto",
            "agent_flow": "run", "reflexion": "auto", "attachments": files}  # fmt: skip
    t0 = time.monotonic()
    answer, steps, error = None, [], None
    with client.stream("POST", url.rstrip("/") + "/api/chat", json=body, headers=headers, timeout=240) as r:
        if r.status_code != 200:
            return {"id": cid, "error": f"HTTP {r.status_code}: {r.read()[:200]!r}"}
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            try:
                ev = json.loads(line[5:].strip())
            except ValueError:
                continue
            kind = ev.get("type")
            if kind == "step" and ev.get("status") in ("ok", "done", "error"):
                steps.append({"tool": ev.get("tool"), "status": ev.get("status"),
                              "args": json.dumps(ev.get("arguments") or {}, ensure_ascii=False)[:120],
                              "summary": str(ev.get("summary") or "")[:160]})  # fmt: skip
            elif kind == "answer":
                answer = ev
            elif kind == "error":
                error = ev.get("message") or ev.get("code")
    secs = round(time.monotonic() - t0, 2)
    if answer is None:
        return {"id": cid, "error": error or "no answer", "seconds": secs, "steps": steps}
    content = str(answer.get("content") or "")
    imgs = [i for i in answer.get("web_images") or [] if isinstance(i, dict)]
    charts = list(answer.get("charts") or [])
    tools = {s["tool"] for s in steps if s["status"] != "error" and s["tool"]}
    if want == "plain":  # not a correction: the model's own answer, never the correction's question
        ok = not any(e in content for e in CLARIFY_ENDINGS) and not insufficient(content)
    elif want == "requery":  # a correction: searched again, no give-up, never the previous answer replayed
        before = next((m["content"] for m in reversed(hist) if m["role"] == "assistant"), "")
        ok = (bool(tools & {"web_search", "read_page"}) or content.rstrip().endswith("?")) and \
            not insufficient(content) and not similar(content, before)  # fmt: skip
    elif want == "chart":
        ok = bool(charts)
    elif want == "images":
        ok = bool(imgs)
    elif want and ":" in want:  # the tool ran and the answer holds the word (a fact of the card, the translation)
        tool, word = want.split(":", 1)
        ok = (tool if tool != "entity" else "lookup_entity") in tools and word in content
    elif want:
        ok = want in tools
    else:
        ok = not charts and not imgs and not (tools - {"web_search", "read_page"})
    return {
        "id": cid, "seconds": secs, "ok": ok, "tools": sorted(tools),
        "errors": [s for s in steps if s["status"] == "error"],
        "refusal": bool(REFUSAL.search(content) or insufficient(content)), "charts": len(charts), "images": len(imgs),
        "answer": content[:300],
    }  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="the Bird app (origin), e.g. http://127.0.0.1:8000")
    ap.add_argument("--only", default="", help="regex on case ids")
    ap.add_argument("--json", default="")
    ap.add_argument("--access", default="", help="access code of the deployment, if any")
    a = ap.parse_args()
    host = re.sub(r"^https?://", "", a.url.rstrip("/"))
    headers = {"Origin": a.url.rstrip("/"), "Host": host, "Accept": "text/event-stream"}
    if a.access:
        headers["x-bird-access"] = a.access
    cases = [c for c in CASES if not a.only or re.search(a.only, c[0])]
    out = []
    gap = 3.2  # the deployment allows 20 requests a minute
    with httpx.Client(timeout=180) as client:
        for c in cases:
            try:
                got = run_case(client, a.url, c, headers)
            except Exception as e:  # noqa: BLE001 - a transport error is a failed case, reported
                got = {"id": c[0], "error": f"{type(e).__name__}: {e}"}
            out.append(got)
            time.sleep(gap)
            print(json.dumps(got, ensure_ascii=False), flush=True)
    done = [r for r in out if "error" not in r]
    summary = {
        "cases": len(out), "answered": len(done), "ok": sum(r["ok"] for r in done),
        "false_refusals": sum(r["refusal"] for r in done),
        "negatives_ok": sum(r["ok"] for r in done if r["id"].startswith("neg_")),
        "seconds_p50": sorted(r["seconds"] for r in done)[len(done) // 2] if done else None,
    }  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False))
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps({"summary": summary, "cases": out}, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
