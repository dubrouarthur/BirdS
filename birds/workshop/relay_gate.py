"""Upgrade the Atelier v10 checkpoint's existing Bird HTTPS gate at boot.

The package gate normally stops a process after it sends 256 KiB through one tunnel
or 1 MiB across the session. A conversation sends the whole tool catalogue and
history again on each generation, often reusing one TLS connection. Only the
existing Bird host gets a separate allowance. The shared runner is untouched.

The driver sends a fixed, self-contained script. There are no variables from the
project, prompt or account in the command. The source hash is that of runner.py
after deploy/atelier/engine/relay_gate.py, before the first task on a new VM.
"""

VERSION = 2
PREPARE = '''
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

path = Path("/opt/bird-runner/runner.py")
old = "513d0ecdef73ef48fb619d105531f933b2e28d218eec8ef0160cfd3ffaf5dae4"
new = "5153e37bc8cfb2ba8e097bbce21733d74c1bd90558d4be909aacca68acf97bed"
data = path.read_bytes()
digest = sha256(data).hexdigest()
if digest == new:
    raise SystemExit(0)
if digest != old:
    raise SystemExit("unexpected Atelier runner revision")

source = data.decode()
source = source.replace(
    "a.settimeout(60)  # a tunnel silent for a minute is closed",
    """relay = host == "www.askbird.io" and host in PKG_HOSTS
        a.settimeout(360 if relay else 60)""",
).replace(
    """if outbound:
                        u["up"] += len(data)""",
    """if outbound and relay:
                        # Keep-alive can carry many generations. Still bound the session.
                        u["relay_up"] = u.get("relay_up", 0) + len(data)
                        over = "model upload quota spent" if u["relay_up"] > 32 * 1024 * 1024 else ""
                    elif outbound:
                        u["up"] += len(data)""",
).replace(
    '"packages": list(PACKAGES) if SEPARATE else [],',
    """"packages": list(PACKAGES) if SEPARATE else [],
                             "bird_relay": 2 if SEPARATE and "www.askbird.io" in PKG_HOSTS else 0,""",
)
if sha256(source.encode()).hexdigest() != new:
    raise SystemExit("unexpected Atelier gate revision")
compile(source, str(path), "exec")
with NamedTemporaryFile(dir=path.parent, delete=False) as f:
    f.write(source.encode())
tmp = Path(f.name)
tmp.chmod(path.stat().st_mode & 0o777)
tmp.replace(path)
'''


def prepare(command: str) -> str:
    """One idempotent install before the runner starts. Refuse an unknown image."""
    return "/usr/bin/python3 -I - <<'BIRD_GATE' && " + command + "\n" + PREPARE + "\nBIRD_GATE"
