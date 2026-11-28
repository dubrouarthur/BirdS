"""Real free-licence pictures for the e2e capture of a deck (tests/e2e/canvas_images.spec.js).

The demo server draws its own illustrations (no network); the capture of a deck WITH real photos replays, for each
query of the demo gallery, the browser entry that ``birds.canvas.images.search_web`` returns here (Openverse /
Wikimedia Commons, licence checked, author and source kept). The browser still only talks to the app: the spec
answers its ``/api/canvas/image`` calls with these entries.

    .venv/bin/python scripts/image_fixture.py /tmp/shots/pictures.json
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

QUERIES = ["paysage de montagne", "atelier équipe", "vélo en ville", "forêt", "mer", "montagne", "ville"]


def main() -> int:
    import httpx

    from birds.canvas import images
    from birds.harness import Config
    from birds.harness import office_media as om

    out = Path(sys.argv[1] if len(sys.argv) > 1 else "out/pictures.json")
    proxied = bool(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"))
    cfg = Config(workspace=Path("."), audit_file=None, pin_dns=not proxied, search_contact="https://bird-s.vercel.app")
    got: dict[str, dict] = {}
    for i, q in enumerate(QUERIES, 1):
        client = httpx.Client(follow_redirects=False, trust_env=proxied)
        m = images.search_web(q, om.Fetcher(client, cfg), [], f"w{i}", deadline=time.monotonic() + 15, lang="fr")
        client.close()
        if m is not None:
            got[q] = images.to_entry(m, q)
        print(f"{'ok ' if m else '---'} {q:22} {(m.credit if m else '')[:90]}", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    print(f"{len(got)}/{len(QUERIES)} written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
