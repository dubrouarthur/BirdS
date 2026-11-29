"""Web searches in the user's language, live (owner's report 29/11/2026, point 4).

« code un mini site web sur les velo cargo pour vendre des velo cargo a paris » searched « cargo bike specifications
Paris 2024 »: the web_search query was in English for a French request about Paris. The tool's description now
asks for the user's language and the training mix teaches it (scripts/build_tools_mix.py, ``search_query_records``);
this script measures it on a FIXED set of French requests about a local subject (and two English ones), through the
real app (/api/chat, the live endpoint), one turn each, and counts the web_search queries written in English.

    BIRD_BASE_URL=https://….endpoints.huggingface.cloud/v1 BIRD_API_KEY=… BIRD_SEARXNG_URL=https://… \\
      .venv/bin/python scripts/query_lang_eval.py --out docs/measures/query-lang-<date>.json

``--offline``: only checks the fixed set and the English-word test (no endpoint). The API key is read from the
environment and never printed. None of these asks is in the training mix (tests/test_research_relevance.py).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ASKS = [
    ("velo_site", "fr", "code un mini site web sur les velo cargo pour vendre des velo cargo a paris avec des images"),
    ("velo_prix", "fr", "quel est le prix moyen d'un vélo cargo électrique à Paris cette année ?"),
    ("pac_aides", "fr", "quelles sont les aides en 2026 pour installer une pompe à chaleur à Lyon ?"),
    ("tram_bdx", "fr", "quoi de neuf sur le tramway de Bordeaux ?"),
    ("loyers_lille", "fr", "donne-moi l'évolution récente des loyers à Lille"),
    ("marche_nantes", "fr", "quels marchés de Noël visiter à Nantes cette année ?"),
    ("velib", "fr", "combien de stations Vélib' compte Paris aujourd'hui ?"),
    ("bouchers", "fr", "trouve-moi des infos sur la pénurie de bouchers en Bretagne"),
    ("zfe", "fr", "qu'est-ce qui change pour la ZFE de Grenoble en 2026 ?"),
    ("piscines", "fr", "les piscines de Toulouse sont-elles ouvertes le dimanche ?"),
    ("bike_en", "en", "what does a cargo bike cost in London right now?"),
    ("tram_en", "en", "latest news about the Dublin light rail extension"),
]
# words that make a query English (a French request never needs them; « cargo », « bike » in « vélo cargo »: no)
EN_WORDS = set(
    "the and for with in of to how what why best price prices cost costs buy near review reviews shop city guide "
    "benefits market sales delivery electric used grant grants subsidy subsidies heat pump car news latest open "
    "opening hours sunday christmas markets rent rents stations specifications shortage butchers changes swimming "
    "pools tram tramway extension statistics average year today".split()
)


def fold(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def english(query: str, request: str) -> bool:
    """The query has an English word the request does not have (« cargo bike specifications Paris 2024 »)."""
    have = set(re.findall(r"[a-z]+", fold(request)))
    return any(w in EN_WORDS and w not in have for w in re.findall(r"[a-z]+", fold(query)))


def run_live(out: Path) -> dict:
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings

    app = create_app(Settings.from_env())
    rows = []
    with TestClient(app) as client:
        for aid, lang, ask in ASKS:
            body = {"messages": [{"role": "user", "content": ask}], "lang": lang, "agent": "off"}
            r = client.post("/api/chat", json=body, headers={"X-Bird-Mode": "server"})
            events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
            queries = [str((e.get("arguments") or {}).get("query") or "") for e in events
                       if e.get("type") == "step" and e.get("tool") == "web_search"]  # fmt: skip
            rows.append({"id": aid, "lang": lang, "ask": ask, "queries": queries,
                         "english": [q for q in queries if english(q, ask)]})  # fmt: skip
            print(f"{aid}: {queries}", file=sys.stderr)
    fr = [r for r in rows if r["lang"] == "fr" and r["queries"]]
    total = {"fr_with_search": len(fr), "fr_queries": sum(len(r["queries"]) for r in fr),
             "fr_queries_english": sum(len(r["english"]) for r in fr),
             "en_queries": sum(len(r["queries"]) for r in rows if r["lang"] == "en")}  # fmt: skip
    out.write_text(json.dumps({"rows": rows, "total": total}, ensure_ascii=False, indent=1) + "\n")
    return total


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args(argv)
    if args.offline or not args.out:
        assert english("cargo bike specifications Paris 2024", ASKS[0][2])
        assert not english("prix vélo cargo Paris", ASKS[0][2])
        print(json.dumps({"asks": len(ASKS), "fr": sum(a[1] == "fr" for a in ASKS)}))
        return 0
    print(json.dumps(run_live(args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
