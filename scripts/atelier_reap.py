"""The scheduled call of the Atelier's fleet: put away the private machines that have been idle for
``BIRD_ATELIER_IDLE_MIN`` and those that stayed « preparing » too long, then fill the warm pool when
``BIRD_ATELIER_POOL`` is above 0 (docs/ENVIRONMENTS-POLICY.md § 4 and § 7.6).

    .venv/bin/python -I scripts/atelier_reap.py            # one pass, with the deployment's own settings
    .venv/bin/python -I scripts/atelier_reap.py --no-refill

Meant for a scheduler outside the web application (every 5 minutes): the application keeps no process between two
requests, so nothing in it can run on a timer. Several passes at once are safe: every row change is a compare-and-set
in the store. Without it nothing breaks (``ensure`` puts idle machines away itself when a cap is reached, and the
provider's own idle timeout takes a forgotten machine), but a warm pool is never filled.

Prints one JSON line, never a token, an address or a machine id. Exit code 0 also when no fleet is configured.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def run(manager, *, refill: bool = True, limit: int = 50) -> dict:
    """One pass on ``manager`` (None: no fleet on this deployment): what was done, as counts only."""
    if manager is None:
        return {"ok": True, "fleet": False}
    started = time.monotonic()
    put_away = manager.reap(limit, refill=False)
    out = {"ok": True, "fleet": True, "put_away": int(put_away)}
    if refill and getattr(manager, "pool", 0):
        got = manager.refill()
        out["pool"] = {k: got.get(k) for k in ("dropped", "added", "ready", "pending", "refused")}
    out["s"] = round(time.monotonic() - started, 1)
    return out


def main(argv=None, *, manager=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--no-refill", action="store_true", help="put idle machines away only; leave the warm pool as it is")
    ap.add_argument("--limit", type=int, default=50, help="rows looked at in one pass (default 50)")
    a = ap.parse_args(argv)
    if manager is None:
        from birds.web import atelier_turn
        from birds.web.settings import Settings

        manager = atelier_turn.manager_for(Settings.from_env())
    print(json.dumps(run(manager, refill=not a.no_refill, limit=max(1, min(200, a.limit)))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
