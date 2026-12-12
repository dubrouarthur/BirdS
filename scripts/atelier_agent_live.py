"""The agent's tools on a REAL Atelier machine, end to end (docs/ATELIER.md « Exécuteur », « Mesures »).

    .venv/bin/python scripts/atelier_agent_live.py --checkpoint bird-runner-v10-<sha>-toolbox

(in a session whose proxy injects the Railway project token: the placeholder « proxy-injected » is used).

Through Bird's own code only: the ``Manager`` (warm pool of 1, then the claim for a new account and project), the
``Workspace`` (birds/workshop/workspace.py) and the qwen arm of the tools (birds/workshop/agent_tools.py) on a
project in Bird's git (``codegit_web.Store``):

 1. the pool is filled (time until its machine is ready), the project's first tool call claims it (time); every
    tool of the image is proven again on that machine (deploy/atelier/toolbox/check.py, 16 checks);
 2. write_file app.py → read_file → edit with a line hint (the second of two equal lines) → grep_search →
    run_shell_command « pip install humanize » (the package gate: PyPI only) → run it, its output file committed
    (« Commande : … »);
 3. bird-new vite-react (the offline starter) → « npm run dev » in the background → the turn's task list → its page
    read through the machine's PUBLIC DOMAIN (runner /v1/exec joined to the task, as Bird's server previews it) → 200
    with <div id="root"> → screenshot_page at 360 px (PNG checked; ``--save-shot`` keeps it to look at) → task_stop;
 3b. a long foreground command (70 s, a line every 5 s): its output streamed to the console hook, the manager's
    heartbeat counted while it runs (``keepalive_s`` 60 s here); the runner's stream timed INSIDE the machine
    (chunks arrive while the command runs); another token refused (401) by the machine's runner;
 4. convert_document README.md → README.pdf (bytes checked);
 5. the machine is destroyed under the project: the next command prepares another one and the project comes back
    from git, whole;
 6. EVERYTHING is destroyed; the environment is listed to prove it.

This session cannot reach *.up.railway.app: every runner call is sent from INSIDE the machine (``sandboxExec`` +
curl to the machine's own public domain), the token read there from the machine's variable. Prints one JSON line;
never a token, never an address.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import statistics
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from atelier_golden import ENVIRONMENT  # noqa: E402
from atelier_pool_live import live, rig  # noqa: E402

from birds.web import codegit_web  # noqa: E402
from birds.workshop import RUNNER_ENV, agent_tools, lifecycle, policy, railway, store  # noqa: E402
from birds.workshop.workspace import Workspace, WorkspaceError, context_line, manager_connect, png_size  # noqa: E402

CHUNK = 12_000  # characters of base64 per sandboxExec (a command of 16 000 characters passes, 34 000 is refused)
OUT_CHUNK = 40_000  # characters of base64 read back per sandboxExec (a 60 KB screenshot did not come back whole)


class ExecTransport(httpx.BaseTransport):
    """Bird's server -> the machine's runner on its public domain, sent from inside the machine (see above). The
    Authorization header is replaced by the machine's own $RUNNER_TOKEN: the token never travels in a command."""

    def __init__(self, drv, by_url: dict):
        self.drv, self.by_url, self.calls, self.ms = drv, by_url, 0, []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        base = f"{request.url.scheme}://{request.url.host}"
        mid = self.by_url.get(base)
        if not mid:
            raise httpx.ConnectError("unknown machine", request=request)
        body = request.read()
        tag = secrets.token_hex(4)
        wait = int((request.extensions.get("timeout") or {}).get("read") or 60)
        t0 = time.monotonic()
        try:
            pre, data = "", ""
            if body:
                b64 = base64.b64encode(body).decode()
                for i in range(0, len(b64), CHUNK):
                    self.calls += 1
                    self.drv.exec(mid, f"printf %s '{b64[i:i + CHUNK]}' >> /tmp/q{tag}.b64", 30)
                pre, data = f"base64 -d /tmp/q{tag}.b64 > /tmp/q{tag} && ", f"--data-binary @/tmp/q{tag}"
            path = request.url.raw_path.decode()
            cmd = (f"{pre}curl -sS -m {min(wait, 85)} -X {request.method} -H \"Authorization: Bearer $RUNNER_TOKEN\" "
                   f"-H 'content-type: application/json' {data} -D /tmp/h{tag} -o /tmp/b{tag} '{base}{path}'; "
                   f"echo \"BIRD-RC $?\"; echo \"BIRD-STATUS $(head -1 /tmp/h{tag})\"; "
                   f"echo \"BIRD-TYPE $(grep -i '^content-type:' /tmp/h{tag} | tail -1 | cut -d' ' -f2-)\"; "
                   f"base64 -w0 /tmp/b{tag} > /tmp/b{tag}.64; echo \"BIRD-LEN $(wc -c < /tmp/b{tag}.64)\"; "
                   f"echo \"BIRD-BODY $(head -c {OUT_CHUNK} /tmp/b{tag}.64)\"; rm -f /tmp/q{tag}* /tmp/h{tag} /tmp/b{tag}")  # fmt: skip
            self.calls += 1
            got = self.drv.exec(mid, cmd, min(wait, 85) + 10)
            out = {m.group(1): m.group(2).strip() for m in re.finditer(r"^BIRD-(RC|STATUS|TYPE|LEN|BODY) ?(.*)$",
                                                                         got["stdout"], re.M)}  # fmt: skip
            body64 = out.get("BODY") or ""
            # an answer longer than one command's output (a screenshot): read back in pieces
            while len(body64) < int(out.get("LEN") or 0):
                self.calls += 1
                part = self.drv.exec(mid, f"tail -c +{len(body64) + 1} /tmp/b{tag}.64 | head -c {OUT_CHUNK}", 30)["stdout"].strip()
                if not part:
                    break
                body64 += part
            self.drv.exec(mid, f"rm -f /tmp/b{tag}.64", 15)
        except lifecycle.DriverError as e:
            raise httpx.ConnectError(f"machine: {e.code}", request=request) from None
        self.ms.append((time.monotonic() - t0) * 1000)
        out["BODY"] = body64
        if out.get("RC") != "0":
            raise httpx.ConnectError(f"curl {out.get('RC')}", request=request)
        status = re.search(r"HTTP/\S+ (\d{3})", out.get("STATUS", ""))
        return httpx.Response(int(status.group(1)) if status else 502, content=base64.b64decode(out.get("BODY") or ""),
                              headers={"content-type": out.get("TYPE") or "application/json"})  # fmt: skip


def step(out: dict, name: str, fn):
    t = time.monotonic()
    try:
        res = fn()
        out["steps"][name] = {"ok": True, "s": round(time.monotonic() - t, 2)}
        return res
    except Exception as e:  # noqa: BLE001 - recorded, the journey goes on where it can
        out["steps"][name] = {"ok": False, "s": round(time.monotonic() - t, 2), "error": f"{type(e).__name__}: {str(e)[:240]}"}
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--environment", default=os.environ.get(railway.ENVIRONMENT_VAR) or ENVIRONMENT)
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--save-shot", default="", help="where to keep the 360 px screenshot (to look at it)")
    a = ap.parse_args(argv)
    drv, by_url, health = rig(a.checkpoint, a.environment)
    # every provider call Bird's manager makes, counted (the exec calls of the transport below are this session's
    # detour, not the product's)
    counts: dict = {}
    beats: list[float] = []
    def counting(name: str, fn):
        def counted(*args, **kw):
            counts[name] = counts.get(name, 0) + 1
            if name == "keepalive":
                beats.append(time.monotonic())
            return fn(*args, **kw)

        return counted

    for name in ("create", "status", "start", "keepalive", "destroy"):
        setattr(drv, name, counting(name, getattr(drv, name)))
    db = store.MemoryStore()
    secret = os.urandom(32)
    m = lifecycle.Manager(db, drv, secret, pool=1, health=health, idle_min=10, wait_s=90, poll_s=0.5, runner_env=RUNNER_ENV,
                          keepalive_s=60)  # fmt: skip
    transport = ExecTransport(drv, by_url)
    client = httpx.Client(transport=transport)
    owner, key = f"user:{store.new_account()}", "cp_" + secrets.token_hex(16)
    projects = codegit_web.Store(tempfile.mkdtemp(prefix="bird-live-"), secret)
    token, repo = projects.new("Démo Atelier", {"kind": "bird"}, owner=owner)
    repo.commit({"README.md": "# Démo Atelier\n\nUn projet *Bird* sur sa machine.\n".encode()}, "Importe")
    out: dict = {"checkpoint": a.checkpoint, "before": len(live(drv)), "steps": {}}
    state: dict = {}
    session = "live" + secrets.token_hex(16)
    ws = Workspace(manager_connect(m, owner, key, policy.BUILTIN["atelier"], wait_s=90), session=session,
                   store=projects, token=token, state=state.setdefault("atelier", {}), client=client,
                   heartbeat=lambda: m.heartbeat(owner, key))  # fmt: skip
    live_hooks: dict = {}
    tools = {t.name: t for t in agent_tools.atelier_tools(projects, token, ws, lang="fr", live=live_hooks, state=state,
                                                          arm="qwen")}  # fmt: skip

    def call(name, **args):
        res = tools[name].run(args)
        card = tools[name].after() if tools[name].after else {}
        return res, card

    try:
        filled = step(out, "pool_refill", lambda: m.refill(wait_s=120))
        out["pool"] = filled
        target = step(out, "claim", ws.target)
        out["claim_pooled"] = bool(target and target.pooled)
        facts = step(out, "facts", ws.facts) or {}
        out["facts"] = {"commands": len(facts.get("commands") or {}), "python": len(facts.get("python") or []),
                        "bird": facts.get("bird"), "timeout_s": facts.get("timeout_s"), "packages": facts.get("packages")}  # fmt: skip

        def toolbox():  # every tool of the image, proven again on the machine restored from the checkpoint
            got = drv.exec(by_url[target.runner_url], "cd /tmp && /usr/bin/python3 -I /opt/bird-atelier/toolbox/check.py", 95)
            line = next((ln for ln in got["stdout"].splitlines() if ln.startswith("ATELIER-TOOLBOX ")), "")
            res = json.loads(line.split(" ", 1)[1]) if line else {}
            if res.get("ok") is not True:
                raise RuntimeError(json.dumps({k: v for k, v in (res.get("checks") or {}).items() if not v.get("ok")})[:400]
                                   or got["stdout"][-300:])  # fmt: skip
            return res

        res = step(out, "toolbox_check", toolbox) if target else None
        if res:
            out["toolbox_check"] = {"passed": res.get("passed"), "total_s": res.get("total_s"),
                                    "mem_low_mb": res.get("mem_low_mb"), "mem_peak_mb": res.get("mem_peak_mb"),
                                    "ms": {k: v.get("ms") for k, v in (res.get("checks") or {}).items()}}  # fmt: skip
        out["context"] = context_line(facts, "fr") if facts else ""
        step(out, "write_file", lambda: call("write_file", file_path="app.py", content="import humanize\n"
                                             "print(humanize.intcomma(1234567))\nprint(humanize.intcomma(1234567))\n"))  # fmt: skip
        step(out, "read_file", lambda: call("read_file", file_path="app.py"))
        res = step(out, "edit_line_hint", lambda: call("edit", file_path="app.py", line=3,
                                                       old_string="print(humanize.intcomma(1234567))",
                                                       new_string="print(humanize.intword(1234567))"))  # fmt: skip
        out["edited"] = repo.files_at(None).get("app.py", b"").decode().splitlines()[1:]
        res = step(out, "grep_search", lambda: call("grep_search", pattern="intword", glob="*.py"))
        out["grep"] = res[0].strip().splitlines()[-1][:80] if res else None
        res = step(out, "pip_install", lambda: call("run_shell_command", command="pip install humanize", timeout=90000))
        out["pip"] = (res[0].split("Exit code:")[1].split("\n")[0].strip() if res else None)
        res = step(out, "run", lambda: call("run_shell_command", command="python3 app.py | tee result.txt"))
        out["run_output"] = repo.files_at(None).get("result.txt", b"").decode().strip()
        res = step(out, "bird_new", lambda: call("run_shell_command", command="bird-new vite-react app"))
        out["template_files"] = sorted(p for p in repo.files_at(None) if p.startswith("app/"))[:12]
        res = step(out, "dev_server", lambda: call("run_shell_command", command="npm run dev -- --port 5173",
                                                    directory="app", is_background=True))  # fmt: skip
        tid = res[1]["work"]["id"] if res else ""
        res = step(out, "task_list", lambda: call("project_output"))
        out["task_list"] = res[0].splitlines()[:2] if res else None

        def preview():
            for _ in range(20):
                try:
                    return ws.fetch(5173, "/", tid=tid)
                except WorkspaceError:
                    time.sleep(1)
            return ws.fetch(5173, "/", tid=tid)

        page = step(out, "preview_public_domain", preview)
        out["preview"] = {"status": page["status"], "root": b'id="root"' in page["body"], "ms": page["ms"]} if page else None
        res = step(out, "screenshot_360", lambda: call("screenshot_page", url="http://127.0.0.1:5173/", width=360))
        if res:
            img = base64.b64decode(res[1]["widget"]["images"][0]["data"])
            out["screenshot"] = {"size": png_size(img), "bytes": len(img), "said": res[0].split("\n")[0][:200]}
            if a.save_shot:
                Path(a.save_shot).write_bytes(img)
        step(out, "task_stop", lambda: call("task_stop", task_id=tid))

        # a long command in the foreground: streamed to the console hook, the machine kept by the heartbeat
        chunks: list = []
        live_hooks["on_output"] = lambda ev: chunks.append((round(time.monotonic(), 2), len(ev.get("text") or "")))
        before = len(beats)
        t = time.monotonic()
        res = step(out, "long_command", lambda: call("run_shell_command", timeout=100000, command=(
            "python3 -u -c \"import time\nfor i in range(14):\n    print('étape', i + 1, 'sur 14', flush=True)\n"
            "    time.sleep(5)\""))) # fmt: skip
        live_hooks.pop("on_output", None)
        out["long_command"] = {"s": round(time.monotonic() - t, 1), "exit": (res[0].split("Exit code: ")[1][:3].strip() if res and "Exit code: " in res[0] else None),
                               "heartbeats_while_running": len([b for b in beats[before:] if b <= t + 75]),
                               "console_chunks": len(chunks), "slow_hint": bool(res and "is_background" in res[0])}  # fmt: skip
        mid = by_url[ws.target().runner_url]

        def stream_inside():  # the runner's stream timed where it runs: chunks must arrive while the command runs
            prog = ("import json,os,time,urllib.request as u\n"
                    "b=json.dumps({'session':'streamprobe','kind':'shell','code':'for i in 1 2 3 4; do echo tick$i; sleep 1; done',"
                    "'timeout':30,'stream':True}).encode()\n"
                    "r=u.Request('http://127.0.0.1:8080/v1/exec',data=b,headers={'Content-Type':'application/json',"
                    "'Authorization':'Bearer '+os.environ['RUNNER_TOKEN']})\n"
                    "t=time.time();seen=[];res={}\n"
                    "for ln in u.build_opener(u.ProxyHandler({})).open(r,timeout=30):\n"
                    "    d=json.loads(ln)\n"
                    "    if d.get('stream'): seen.append([round(time.time()-t,2),d['text'].strip()])\n"
                    "    else: res=d\n"
                    "print('BIRD-STREAM '+json.dumps({'chunks':seen,'exit':res.get('exit_code')}))\n")  # fmt: skip
            b64 = base64.b64encode(prog.encode()).decode()
            got = drv.exec(mid, f"echo {b64} | base64 -d | python3 -I -", 45)
            line = next((ln for ln in got["stdout"].splitlines() if ln.startswith("BIRD-STREAM ")), "")
            return json.loads(line.split(" ", 1)[1]) if line else {"raw": got["stdout"][-200:]}

        out["stream_inside"] = step(out, "stream_inside", stream_inside)

        def other_token():  # one account's runner answers its own token only (the pool's token proof, again here)
            got = drv.exec(mid, "curl -s -o /dev/null -w '%{http_code}' -m 10 -H 'Authorization: Bearer not-this-one' "
                                "-H 'content-type: application/json' -d '{}' http://127.0.0.1:8080/v1/exec; echo; "
                                "curl -s -o /dev/null -w '%{http_code}' -m 10 -H \"Authorization: Bearer $RUNNER_TOKEN\" "
                                "http://127.0.0.1:8080/healthz", 30)  # fmt: skip
            codes = got["stdout"].split()
            if codes[:2] != ["401", "200"]:
                raise RuntimeError(f"tokens: {codes}")
            return codes

        out["tokens"] = step(out, "other_token_refused", other_token)
        res = step(out, "convert_pdf", lambda: call("convert_document", source="README.md", output="README.pdf"))
        pdf = repo.files_at(None).get("README.pdf", b"")
        out["pdf"] = {"bytes": len(pdf), "magic": pdf[:5].decode("latin-1")}
        # the machine is lost under the project: the next command starts from git again
        lost = ws.target()
        step(out, "machine_destroyed", lambda: drv.destroy(by_url[lost.runner_url]))
        try:
            call("run_shell_command", command="ls")
        except Exception as e:  # noqa: BLE001
            out["first_after_loss"] = str(e)[:160]
        res = step(out, "after_loss", lambda: call("run_shell_command", command="ls && cat result.txt && ls app | head -5"))
        out["after_loss"] = {"pushed_full": state["atelier"]["sync"]["machine"] != lost.machine,
                             "output": (res[0].split("Output (stdout and stderr):\n")[1].split("\nExit code")[0][:200] if res else None)}  # fmt: skip
        out["commits"] = [c.subject for c in repo.log(limit=12)]
        out["stats"] = ws.stats
        out["provider_calls"] = dict(counts)
        out["runner_calls"] = {"railway_calls": transport.calls, "median_ms": round(statistics.median(transport.ms)) if transport.ms else None,
                               "n": len(transport.ms)}  # fmt: skip
    finally:
        out["destroyed"] = m.destroy(owner, key)
        m.pool = 0
        out["pool_emptied"] = m.refill(wait_s=1)["dropped"]
        for mid in list(by_url.values()):
            m._destroy_quietly(mid)
        time.sleep(3)
        out["after"] = len(live(drv))
        out["mine_left"] = len(set(live(drv)) & set(by_url.values()))
    sys.stdout.write("ATELIER-AGENT " + json.dumps(out, separators=(",", ":"), ensure_ascii=False, default=str) + "\n")
    return 0 if all(s["ok"] for s in out["steps"].values()) and out["mine_left"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
