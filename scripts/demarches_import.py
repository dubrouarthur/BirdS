"""Weekly import of « Vos droits et démarches » (module ``find_demarche``): the DILA's XML datasets of
Service-Public.gouv.fr (Particuliers, Entreprendre; Licence Ouverte 2.0) into Bird's compact local index.

Server side only, never at question time: the zips are fetched through the egress guard (``guard.fetch_bytes``: one
allowed host, public addresses only, DNS pinning, size and time caps), parsed with ``birds.harness.demarches_index``
(the CERFA links come from each fiche's own ``ServiceEnLigne type="Formulaire"``), and written atomically. Run it
once a week (the DILA publishes daily; a week keeps the « Mis à jour le » of each card close to the site's):

    .venv/bin/python scripts/demarches_import.py                       # → $BIRD_HOME/demarches/index.zip
    .venv/bin/python scripts/demarches_import.py --out birds/data/demarches/index.zip   # packaged with a deploy
    .venv/bin/python scripts/demarches_import.py --zip part=vosdroits-latest.zip       # a zip already downloaded

A run that reads fewer than ``--min`` fiches keeps the previous index (a truncated or changed download never replaces
a good one). Prints one JSON line: counts, sources, bytes; never a fiche's text.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import demarches_index as D  # noqa: E402

MAX_ZIP_BYTES = 120_000_000  # the Particuliers zip is about 20 MB; a much larger answer is not the dataset
HOSTS = ("lecomarquage.service-public.fr",)
USER_AGENT = "BirdS/1.0 (+https://www.askbird.io; open data import) httpx"


def fetch(url: str, timeout: float = 120.0) -> bytes:
    """One dataset through the egress guard: the only allowed host is the DILA's, redirects may not leave it."""
    import httpx

    from birds.harness import Config, guard

    cfg = Config(workspace=Path("."), allow_domains=HOSTS, http_timeout=timeout)
    with httpx.Client(follow_redirects=False) as http:
        status, ctype, body, _ = guard.fetch_bytes(
            http, cfg, url, accept="application/zip, application/octet-stream",
            types=("application/zip", "application/octet-stream", "application/x-zip"),
            max_bytes=MAX_ZIP_BYTES, user_agent=USER_AGENT, timeout=timeout,
            redirect_ok=lambda u: httpx.URL(u).host in HOSTS,
        )  # fmt: skip
    if status != 200 or not body.startswith(b"PK"):
        raise RuntimeError(f"not a zip ({status}, {ctype})")
    return body


def run(out: Path, zips: dict[str, bytes | Path], minimum: int, built: str | None = None) -> dict:
    fiches, sources = [], []
    for aud, blob in zips.items():
        got = D.parse_zip(blob, {"part": "Particuliers", "pro": "Professionnels"}.get(aud, ""))
        fiches += got
        sources.append({"audience": aud, "fiches": len(got),
                        "url": D.DATASETS.get(aud, ("",))[0] if not isinstance(blob, Path) else "local zip"})  # fmt: skip
    index = D.build(fiches, sources, built or datetime.now(UTC).date().isoformat())
    report = {"fiches": index["count"], "sources": sources, "out": str(out), "kept_previous": False}
    if index["count"] < minimum:
        report["kept_previous"] = True  # a truncated download never replaces a good index
        return report
    D.write(out, index)
    report["bytes"] = out.stat().st_size
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=None, help="index file (default $BIRD_HOME/demarches/index.zip)")
    ap.add_argument("--audience", default="part,pro", help="part, pro or both (default)")
    ap.add_argument("--zip", action="append", default=[], help="audience=path of a zip already downloaded")
    ap.add_argument("--min", type=int, default=1000, help="fewer fiches than this: keep the previous index")
    a = ap.parse_args(argv)
    import os

    out = a.out or Path(os.environ.get("BIRD_HOME") or Path.home() / ".bird") / "demarches" / "index.zip"
    zips: dict[str, bytes | Path] = {}
    for z in a.zip:
        aud, _, path = z.partition("=")
        zips[aud] = Path(path)
    t0 = time.monotonic()
    failed: dict[str, str] = {}
    if not zips:
        for aud in [x.strip() for x in a.audience.split(",") if x.strip() in D.DATASETS]:
            last = None
            for url in D.DATASETS[aud]:
                try:
                    zips[aud] = fetch(url)
                    break
                except Exception as e:  # noqa: BLE001 - the next mirror, then a clear report
                    last = f"{type(e).__name__}: {e}"
            if aud not in zips:
                failed[aud] = str(last)  # said in the report; the other audience is still built (--min decides)
                print(json.dumps({"error": f"{aud}: {last}"}), file=sys.stderr)
        if not zips:
            return 1
    report = run(out, zips, a.min)
    if failed:
        report["failed"] = failed
    report["seconds"] = round(time.monotonic() - t0, 1)
    print(json.dumps(report, ensure_ascii=False))
    return 2 if report["kept_previous"] else 3 if failed else 0  # 3: built, but an audience is missing


if __name__ == "__main__":
    raise SystemExit(main())
