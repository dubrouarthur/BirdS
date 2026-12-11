"""Serve Bird Academy alone (no model needed) to look at it: the pages, the course quiz graded by the server and a
certificate signed with a demo key, written to --token-file for the screenshots (scripts/academy_shots.js).

    .venv/bin/python scripts/academy_demo.py --port 9281 --token-file /tmp/academy-token &
    BIRD_URL=http://127.0.0.1:9281 TOKEN_FILE=/tmp/academy-token SHOTS=docs/screenshots/academy node scripts/academy_shots.js
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None) -> None:
    import uvicorn

    from birds.web import academy_cert as cert
    from birds.web.academy_content import content
    from birds.web.server import create_app
    from birds.web.settings import Settings

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9281)
    ap.add_argument("--token-file", default="")
    a = ap.parse_args(argv)
    secret = b"academy-demo-secret-" + b"d" * 16
    s = Settings(rate_limit=0, signing="configured", signing_secret=secret, demo_delay=0.0)
    app = create_app(s)
    if a.token_file:
        pledges = ["verifier", "sobriete", "humain"]
        token = cert.sign({"k": "cert", "n": "Camille Dupont", "l": "fr", "s": 27, "t": 30, "iat": int(time.time()),
                           "c": list(content().plan_ids), "p": pledges}, cert.derive_key(secret))  # fmt: skip
        Path(a.token_file).write_text(token, encoding="utf-8")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
