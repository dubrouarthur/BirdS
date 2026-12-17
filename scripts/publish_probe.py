"""« Publier », the proof against the REAL Vercel (docs/PUBLISH.md § Lot 0). Run once by the owner, on a throwaway
Vercel account, after the integration is registered and its settings are in the environment:

    BIRD_VERCEL_CLIENT_ID=… BIRD_VERCEL_CLIENT_SECRET=… BIRD_VERCEL_INTEGRATION_SLUG=… \\
      .venv/bin/python -I scripts/publish_probe.py --redirect https://<bird>/api/publish/vercel/oauth/callback

It uses the same client as the server (birds/web/publish_vercel.py, through the egress guard, exact hosts) and walks
the chain: install URL → code exchange → short-lived token → project create → file upload → deployment → status →
Bird's own check of the page → project delete → installation removal. Each unknown the tests could only fake is
printed as CONFIRMED / NOT CONFIRMED / TO CHECK BY HAND. Nothing secret is printed (no code, no token).
The project it creates is deleted at the end (``--keep`` leaves it online, ``--keep-install`` leaves the access).
"""

from __future__ import annotations

import argparse
import secrets
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PAGE = b"<!doctype html><meta charset=\"utf-8\"><title>Bird probe</title><p>Bird probe: this page can be deleted.</p>\n"
RESULTS: list[tuple[str, str, str]] = []


def note(key: str, verdict: str, detail: str = "") -> None:
    RESULTS.append((key, verdict, detail))
    print(f"  [{verdict}] {key}" + (f" — {detail}" if detail else ""), flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--redirect", required=True, help="the redirect URL registered on the integration, exactly")
    ap.add_argument("--keep", action="store_true", help="do not delete the probe project")
    ap.add_argument("--keep-install", action="store_true", help="do not remove the installation at the end")
    args = ap.parse_args(argv)

    import httpx

    from birds.harness import Config
    from birds.web import publish_vercel as pv

    cfg = pv.settings()
    if cfg is None:
        print("BIRD_VERCEL_CLIENT_ID and BIRD_VERCEL_CLIENT_SECRET are not set: nothing to probe.")
        return 2
    egress = Config(workspace=Path(tempfile.gettempdir()), audit_file=None)
    http = httpx.Client(trust_env=False)
    state = secrets.token_urlsafe(18)

    print("1. Install. Open this address in a browser signed in to a Vercel account OUTSIDE Bird's team, accept,")
    print("   then paste here the full address of the page you land on (it starts with the redirect URL):\n")
    print("   " + pv.install_url(cfg, state) + "\n")
    landed = input("   address after consent > ").strip()
    q = {k: v[0] for k, v in parse_qs(urlsplit(landed).query).items()}
    code = q.get("code") or ""
    note("(a) an account outside Bird's team can install the integration", "CONFIRMED" if code else "NOT CONFIRMED",
         "" if code else "no code came back: " + (q.get("error") or "see the page Vercel showed"))  # fmt: skip
    note("(b) install URL shape https://vercel.com/integrations/<slug>/new", "CONFIRMED" if code else "NOT CONFIRMED")
    echoed = q.get("state") == state
    note("(b) `state` is echoed on the redirect", "CONFIRMED" if echoed else "NOT CONFIRMED",
         "" if echoed else "fix the install URL; BIRD_VERCEL_STATE_OPTIONAL=1 drops the binding between the consent "
         "and the tab that asked: unsafe, a temporary stopgap only (docs/PUBLISH.md)")  # fmt: skip
    note("(b) the redirect carries `next`", "CONFIRMED" if q.get("next") else "NOT CONFIRMED",
         "Bird ends on its own page and does not follow it: check by hand that the installation is listed as complete")  # fmt: skip
    note("(b) the registered Redirect URL is BIRD_PUBLIC_URL + /api/publish/vercel/oauth/callback, same host as Bird's page",
         "CONFIRMED" if landed.split("?")[0] == args.redirect else "NOT CONFIRMED", "the cookie and redirect_uri depend on it")  # fmt: skip
    note("(b) the redirect carries configurationId", "CONFIRMED" if q.get("configurationId") else "NOT CONFIRMED",
         "informative: Bird reads installation_id from the exchange")  # fmt: skip
    if not code:
        return summary()

    print("2. Code exchange")
    try:
        got = pv.exchange(cfg, code, args.redirect, http, egress)
    except pv.VercelError as e:
        note("code exchange POST /v2/oauth/access_token (form) returns access_token + installation_id", "NOT CONFIRMED", f"{e.code} {e.status}")
        return summary()
    note("code exchange POST /v2/oauth/access_token (form) returns access_token + installation_id", "CONFIRMED",
         "team install" if got["team_id"] else "personal account install (team_id null)")  # fmt: skip
    record = pv.unpack(pv.pack(got))

    print("3. Short-lived token (grant client_credentials + installation_id)")
    try:
        token = pv._oauth(http, egress, {"grant_type": "client_credentials", "installation_id": record["i"],
                                         "client_id": cfg["id"], "client_secret": cfg["secret"]})["access_token"]  # fmt: skip
        note("short-lived token grant", "CONFIRMED")
    except pv.VercelError as e:
        token = record["a"]
        note("short-lived token grant", "NOT CONFIRMED", f"{e.code} {e.status}: Bird falls back to the sealed install token "
             "(enable short-lived tokens on the integration to avoid keeping a long-lived one)")  # fmt: skip

    v = pv.Vercel(token, record["t"], http, egress)
    name = "bird-probe-" + secrets.token_hex(4)
    project = None
    try:
        print("4. Team label")
        try:
            note("team/user label (GET /v2/teams/<id> or /v2/user)", "CONFIRMED", "a name came back" if v.label() else "empty name")
        except pv.VercelError as e:
            note("team/user label (GET /v2/teams/<id> or /v2/user)", "NOT CONFIRMED", f"{e.code} {e.status}")

        print("5. Project create")
        try:
            project = v.create_project(name)
            note("(c) the integration's scopes allow creating a project (POST /v11/projects, framework null)", "CONFIRMED")
            note("(d) a « selected projects » install covers a project the integration creates", "TO CHECK BY HAND",
                 "true only if you chose « selected projects » at step 1 and this step passed")  # fmt: skip
        except pv.VercelError as e:
            note("(c) the integration's scopes allow creating a project (POST /v11/projects, framework null)", "NOT CONFIRMED",
                 f"{e.code} {e.status}: check the integration's scopes (projects: read/write, deployments: read/write)")  # fmt: skip
            return summary()

        print("6. File upload and deployment")
        try:
            v.upload(PAGE)
            note("(e) file upload POST /v2/files with x-vercel-digest (SHA-1)", "CONFIRMED")
            # a tree Vercel would serve differently by default (a public/ folder, a build script), and an empty file
            tree = {"index.html": PAGE, "public/in-public.txt": b"served at /public/in-public.txt\n",
                    "package.json": b'{"scripts":{"build":"exit 1"}}\n', "empty.txt": b""}
            for data in tree.values():
                v.upload(data)
            note("(e) a zero-byte file is accepted by POST /v2/files", "CONFIRMED")
            sent = []
            real = v._call
            v._call = lambda *a, **k: (sent.append((k.get("body") or {}).get("projectSettings")), real(*a, **k))[1]
            try:
                dep = v.deploy(project, pv.file_entries(tree))
                note("projectSettings {framework null, buildCommand '', installCommand '', outputDirectory '.'} accepted",
                     "CONFIRMED" if sent[-1] == pv.STATIC_SETTINGS and len(sent) == 1 else "NOT CONFIRMED")  # fmt: skip
            finally:
                v._call = real
            note("(e) by-SHA file entries {file, sha, size} on POST /v13/deployments, target production", "CONFIRMED")
            dep = v.wait(dep)
            note("deployment status GET /v13/deployments/<id> reaches READY with aliasAssigned", "CONFIRMED")
            raw = v._call("GET", f"/v13/deployments/{dep['id']}")
            note("the deployment answer carries the `aliasAssigned` field", "CONFIRMED" if "aliasAssigned" in raw else "NOT CONFIRMED",
                 "" if "aliasAssigned" in raw else "Bird then reads the alias list and relies on its own check of the page")  # fmt: skip
            host = pv.address(dep, project["name"])
            note("(f) the deployment lists the production domain (alias)", "CONFIRMED" if host else "NOT CONFIRMED",
                 (host or "no alias returned: Bird would show « adresse non confirmée »"))  # fmt: skip
            note("(f) the domain returned when <name>.vercel.app is taken", "TO CHECK BY HAND",
                 "rerun with a project name that is certainly taken and read the alias above")  # fmt: skip
            if host:
                check = pv.verify(host, PAGE, http, egress)
                note("Bird's own check: the page answers 200 without Vercel Authentication (ssoProtection null on create)",
                     "CONFIRMED" if check["ok"] else "NOT CONFIRMED", "" if check["ok"] else str(check.get("why")))  # fmt: skip
                if check["ok"]:
                    note("the page served is byte-for-byte the file sent", "CONFIRMED" if check.get("exact") else "NOT CONFIRMED")
                note("with a public/ folder and a failing build script, the root is served as uploaded (no build ran)",
                     "TO CHECK BY HAND", f"open https://{host}/public/in-public.txt (expected 200) and https://{host}/in-public.txt (expected 404)")  # fmt: skip
        except pv.VercelError as e:
            note("upload / deployment", "NOT CONFIRMED", f"{e.code} {e.status}")
    finally:
        if project and not args.keep:
            print("7. Project delete")
            try:
                v.delete_project(project["id"])
                gone = v.project(project["id"]) is None
                note("(e) delete project DELETE /v9/projects/<id>", "CONFIRMED" if gone else "NOT CONFIRMED")
            except pv.VercelError as e:
                note("(e) delete project DELETE /v9/projects/<id>", "NOT CONFIRMED", f"{e.code} {e.status}: delete « {name} » by hand")
        if not args.keep_install:
            print("8. Installation removal")
            try:
                ok = v.remove_installation(record["i"])
                note("(e) remove installation DELETE /v1/integrations/configuration/<id>", "CONFIRMED" if ok else "NOT CONFIRMED",
                     "" if ok else "remove Bird's access by hand in the Vercel dashboard (Integrations)")  # fmt: skip
            except pv.VercelError as e:
                note("(e) remove installation DELETE /v1/integrations/configuration/<id>", "NOT CONFIRMED", f"{e.code} {e.status}")
        v.close()
    return summary()


def summary() -> int:
    bad = [r for r in RESULTS if r[1] == "NOT CONFIRMED"]
    hand = [r for r in RESULTS if r[1] == "TO CHECK BY HAND"]
    print(f"\n{len(RESULTS) - len(bad) - len(hand)} confirmed, {len(bad)} not confirmed, {len(hand)} to check by hand.")
    print("Write these lines down in docs/PUBLISH.md § « Vérifié / non vérifié ».")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
