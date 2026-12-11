"""Import of the French public medicines database (module ``find_medicine``): the downloadable files of
base-donnees-publique.medicaments.gouv.fr (ANSM, HAS, UNCAM; Licence Ouverte) into Bird's compact local index.

Server side only, never at question time: the eleven text files and the download page (for the base's own « date de
mise à jour », which the licence asks to show) are fetched through the egress guard (``guard.fetch_bytes``: one
allowed host, public addresses only, DNS pinning, size and time caps), parsed with ``birds.harness.medicines_index``
and written atomically. The base is updated monthly (packs, shortages and safety information more often): run it
once a week.

    .venv/bin/python scripts/medicines_import.py                        # → $BIRD_HOME/medicines/index.zip
    .venv/bin/python scripts/medicines_import.py --out birds/data/medicines/index.zip    # packaged with a deploy
    .venv/bin/python scripts/medicines_import.py --dir tests/fixtures/bdpm --updated 2026-11-30 \
        --out birds/web/demo_data/medicines.zip --min 10                # files already downloaded (the demo's sample)

A run that reads fewer than ``--min`` specialities, or misses one of the three core files, keeps the previous index
(a truncated or changed download never replaces a good one). Prints one JSON line: counts and bytes, never a name.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from birds.harness import medicines_index as M  # noqa: E402

MAX_FILE_BYTES = 40_000_000  # the largest file is about 4.6 MB; a much larger answer is not the dataset
HOST = "base-donnees-publique.medicaments.gouv.fr"
USER_AGENT = "BirdS/1.0 (+https://www.askbird.io; open data import) httpx"


def fetch(url: str, html: bool = False, timeout: float = 120.0) -> bytes:
    """One file through the egress guard: the only allowed host is the database's own, redirects may not leave it."""
    import httpx

    from birds.harness import Config, guard

    cfg = Config(workspace=Path("."), allow_domains=(HOST,), http_timeout=timeout)
    types = ("text/html",) if html else ("application/octet-stream", "application/force-download", "text/plain")
    with httpx.Client(follow_redirects=False) as http:
        status, ctype, body, _ = guard.fetch_bytes(
            http, cfg, url, accept="text/html" if html else "text/plain, application/octet-stream", types=types,
            max_bytes=MAX_FILE_BYTES, user_agent=USER_AGENT, timeout=timeout,
            redirect_ok=lambda u: httpx.URL(u).host == HOST,
        )  # fmt: skip
    if status != 200 or not body:
        raise RuntimeError(f"not the file ({status}, {ctype})")
    return body


def updated_on(page: str) -> str:
    """The base's own date (« Dernière mise à jour le 30/11/2026 » on the download page) as an ISO day, or ''."""
    m = re.search(r"Derni[èe]re\s+mise\s+[àa]\s+jour\s+le\s+(\d{2})/(\d{2})/(\d{4})", page)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def run(out: Path, files: dict[str, bytes], minimum: int, updated: str, built: str | None = None) -> dict:
    missing = [k for k, (_, _, required) in M.FILES.items() if required and not files.get(k)]
    index = M.build(files, built or datetime.now(UTC).date().isoformat(), updated)
    report = {"medicines": index["count"], "files": sorted(files), "updated": updated, "out": str(out),
              "kept_previous": False}  # fmt: skip
    if missing or index["count"] < minimum or not updated:
        # no core file, a truncated download, or no update date to show (the licence asks for it): the good index stays
        report["kept_previous"] = True
        report["why"] = f"missing {missing}" if missing else "too few specialities" if updated else "no update date"
        return report
    M.write(out, index)
    report["bytes"] = out.stat().st_size
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=None, help="index file (default $BIRD_HOME/medicines/index.zip)")
    ap.add_argument("--dir", type=Path, default=None, help="a folder of files already downloaded (their site names)")
    ap.add_argument("--updated", default="", help="with --dir: the base's update date (YYYY-MM-DD)")
    ap.add_argument("--built", default="", help="the import day to write (default today)")
    ap.add_argument("--min", type=int, default=5000, help="fewer specialities than this: keep the previous index")
    a = ap.parse_args(argv)
    out = a.out or Path(os.environ.get("BIRD_HOME") or Path.home() / ".bird") / "medicines" / "index.zip"
    t0 = time.monotonic()
    files: dict[str, bytes] = {}
    failed: dict[str, str] = {}
    updated = a.updated
    if a.dir:
        for key, (path, _, _) in M.FILES.items():
            p = a.dir / path.rsplit("/", 1)[1]
            if p.is_file():
                files[key] = p.read_bytes()
    else:
        for key, (path, _, _) in M.FILES.items():
            try:
                files[key] = fetch(M.SITE + path)
            except Exception as e:  # noqa: BLE001 - said in the report; a missing core file keeps the previous index
                failed[key] = f"{type(e).__name__}: {e}"
        try:
            updated = updated_on(fetch(M.DOWNLOAD_PAGE, html=True).decode("utf-8", errors="replace"))
        except Exception as e:  # noqa: BLE001
            failed["page"] = f"{type(e).__name__}: {e}"
    report = run(out, files, a.min, updated, a.built or None)
    if failed:
        report["failed"] = failed
    report["seconds"] = round(time.monotonic() - t0, 1)
    print(json.dumps(report, ensure_ascii=False))
    return 2 if report["kept_previous"] else 3 if failed else 0  # 3: built, but an optional file is missing


if __name__ == "__main__":
    raise SystemExit(main())
