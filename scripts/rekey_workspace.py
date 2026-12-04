"""Re-seal the synced workspace with the active data key (docs/SYNC.md § Rotation).

  1. put the new key first in BIRD_DATA_KEY ("k2:<new>,k1:<old>") on Vercel and redeploy;
  2. with the same BIRD_DATA_KEY, BIRD_SUPABASE_URL and BIRD_SUPABASE_SECRET_KEY in the environment:
       .venv/bin/python -I scripts/rekey_workspace.py --batch 200
  3. when it prints « 0 left », drop the old key from BIRD_DATA_KEY and redeploy.

Each row is opened with its own key and sealed again with the active one, then written by compare-and-swap on its old
key id (and its revision): a row the person changed meanwhile is skipped and picked up by the next pass (it is already
sealed with the new key). Revisions do not move: the devices have nothing new to fetch. Nothing readable is printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.web.workspace import crypto  # noqa: E402
from birds.web.workspace.store import SupabaseWorkspace  # noqa: E402

KIND = {"conv": "conv", "prefs": "prefs", "mem": "mem", "snap": "mem", "project": "project"}


def rekey(store, ring: crypto.Keyring, batch: int, prefix: str = "") -> tuple[int, int, int]:
    """(re-sealed, skipped, left) after one page. ``prefix`` "proj_": « Projets » (0012_projects.sql, its own entry
    point public.bird_projects)."""
    page = store.call(prefix + "rekey_page", "", {"active": ring.active_id, "limit": batch})
    done = skipped = 0
    for row in page.get("items") or []:
        table, uid, rid = row["table"], row["uid"], row["id"]
        aad_id = "snapshot" if table == "snap" else rid
        try:
            obj = crypto.open_(ring, row["key_id"], crypto.unb64(row["body"]), uid=uid, kind=KIND[table], rid=aad_id)
            kid, body = crypto.seal(ring, obj, uid=uid, kind=KIND[table], rid=aad_id)
            args = {"table": table, "uid": uid, "id": rid, "rev": row.get("rev"), "old_key": row["key_id"],
                    "key_id": kid, "body": crypto.b64(body)}  # fmt: skip
            if table == "conv":
                meta = crypto.open_(ring, row["key_id"], crypto.unb64(row["meta"]), uid=uid, kind="meta", rid=rid)
                args["meta"] = crypto.b64(crypto.seal(ring, meta, uid=uid, kind="meta", rid=rid)[1])
        except crypto.SealError:
            skipped += 1
            continue
        ok = store.call(prefix + "rekey_put", "", args).get("ok")
        done, skipped = done + bool(ok), skipped + (not ok)
    return done, skipped, int(page.get("left") or 0) - done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=200)
    args = ap.parse_args()
    ring = crypto.Keyring.from_env()
    if ring is None:
        sys.exit("BIRD_DATA_KEY is missing or invalid")
    store = SupabaseWorkspace(os.environ["BIRD_SUPABASE_URL"], os.environ["BIRD_SUPABASE_SECRET_KEY"], timeout=30)
    left_all = 0
    for prefix in ("", "proj_"):  # the workspace, then « Projets »
        total = 0
        while True:
            done, skipped, left = rekey(store, ring, args.batch, prefix)
            total += done
            print(json.dumps({"table": prefix or "workspace", "resealed": total, "skipped": skipped, "left": left}),
                  flush=True)  # fmt: skip
            if left <= 0 or done == 0:
                break
        left_all += max(left, 0)
    print(f"{left_all} left")


if __name__ == "__main__":
    main()
