"""Upgrade the Atelier v10 checkpoint's existing Bird HTTPS gate at boot.

The package gate normally stops a process after it sends 256 KiB through one tunnel
or 1 MiB across the session. A conversation sends the whole tool catalogue and
history again on each generation, often reusing one TLS connection. Only the
existing Bird host gets a separate allowance. The shared runner is untouched.
Disabling registry access leaves only the explicit Bird relay in the HTTPS
allowlist. Browser checks and unseparated sessions still have no proxy.

The driver sends a fixed, self-contained script. There are no variables from the
project, prompt or account in the command. The source hash is that of runner.py
after deploy/atelier/engine/relay_gate.py, before the first task on a new VM.
"""

import base64
import zlib

VERSION = 2

# Each pinned migration is a triple (original, intermediate, independent).
# Rows 1 and 2 are the pre-after_shot images of rows 0 and 3 respectively.
# Their check_request drops the opt-in flag even with a current Chromium pilot.
# Send only the packed digest bytes to leave room for the browser driver in the 15 kB command.
_PINS = (
    # Repository image built from deploy/runner/runner.py at 1e564442.
    ("84ba0b1d5d1dad09dfa0dadfdb1f15e23c13f0c83824b61fa6ddc618f60c218a",
     "88aea9e8507746a3fcc63de99632a0b6d0f21b68a7d6771bab1ac99f1a4aab20",
     "d91b6b004d85f828efb3125e5c8d7f7236467a25969497266ebd175b42cbd57b"),
    ("513d0ecdef73ef48fb619d105531f933b2e28d218eec8ef0160cfd3ffaf5dae4",
     "5153e37bc8cfb2ba8e097bbce21733d74c1bd90558d4be909aacca68acf97bed",
     "619d3dfdbc3f82d6e468f6b0d56e57fb5a1ac99e1efa8f55b8cb5564cc884b89"),
    ("36823be1bed4248089b39cedbc1100a4c12c1eea2aa9e7ae252acdb1ea832de7",
     "448f9c089f12ddd216b99300faa0cb418789cdfc984f8476ee37d2947c5a3793",
     "f8cd3cec7b3db50fe808f3cd837ed033b26469c89f1aad7f95d0705928e401b3"),
    # 6ad610ae adds the validated after_shot flag in check_request.
    ("6d5a09d1fe54d56048c0f6db62dd144f7659fae7a591bd60d37004da7e0dd386",
     "665bae3e0eadb1af5253123ece98249b5881a66d146d5430237c2f3a83f5f729",
     "ac6c2db4e4146afc5b8efdb3b59e32d4fbc7571f0dbc0f722691dc65fa7e43d4"),
    ("e91c91d87752b340676c8eb92413bc30644d91cc2e9bf819930b3f31513fe1bd",
     "08f5f7f1e70896a6661717bd9fb26c75955436befea6b9ee0d2d01fd73de17e6",
     "c9666159c9ac83d8e896a081c35f1483395dc615670df4a2b8ddc0f8fd76cf5b"),
    ("ac2207f52ae589211a511065b6e96e292815ae5e0ab5ded1af9ee33be215df8c",
     "190ddaf411ccbbee39454d94b8b5ebd715a4db271d6285a05e663dda3ad23e3e",
     "c504b3c2e4973450d8d37991f6d51055fb4feda1e36184edef59eade5f5fe8c3"),
)
_DATA = base64.b85encode(b''.join(bytes.fromhex(h) for triple in _PINS for h in triple)).decode()
PREPARE = f'''
import base64
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

pins = base64.b85decode('{_DATA}').hex()
steps = [pins[i:i+64] for i in range(0,len(pins),64)]
revisions = dict(zip(steps[::3],steps[1::3]))
independent = dict(zip(steps[1::3],steps[2::3]))
data = path.read_bytes()
digest = sha256(data).hexdigest()
if digest in independent.values():
    raise SystemExit(0)
new = revisions.get(digest, digest)
if new not in independent:
    raise SystemExit("unexpected Atelier runner revision")

source = data.decode()
source = source if digest == new else source.replace(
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
source = source.replace(
    'if PACKAGES and os.environ.get("RUNNER_BIRD_RELAY") == "1":',
    'if os.environ.get("RUNNER_BIRD_RELAY") == "1":',
).replace(
    "if PACKAGES and SEPARATE and not", "if PKG_HOSTS and SEPARATE and not",
).replace(
    '"packages": gate is not None', '"packages": bool(PACKAGES) and gate is not None',
)
if sha256(source.encode()).hexdigest() != independent[new]:
    raise SystemExit("unexpected Atelier relay-only revision")
target = {{steps[5]:steps[2],steps[8]:steps[11]}}.get(independent[new])
if target:
    source = source.replace(
        'if not isinstance(dark, bool):',
        'after_shot = req.get("after_shot", False)\\n    if not isinstance(dark, bool) or not isinstance(after_shot, bool):',
    ).replace(
        '"accept": accept_request(',
        '**({{"after_shot": True}} if after_shot and 1280 in shots else {{}}),\\n            "accept": accept_request(',
    )
    if sha256(source.encode()).hexdigest() != target:
        raise SystemExit("unexpected Atelier capture revision")
compile(source, str(path), "exec")
with NamedTemporaryFile(dir=path.parent, delete=False) as f:
    f.write(source.encode())
tmp = Path(f.name)
tmp.chmod(path.stat().st_mode & 0o777)
tmp.replace(path)
'''


def prepare(command: str) -> str:
    """One idempotent install before the runner starts. Refuse an unknown image."""
    # Pack only the fixed migration above, never the command, credentials or user data.
    # Keep the target path explicit so the offline test can substitute a temporary runner.
    packed = base64.b85encode(zlib.compress(PREPARE.encode(), 9)).decode()
    return f"""/usr/bin/python3 -I - <<'BIRD_GATE' && {command}
import base64, zlib
from pathlib import Path
path = Path("/opt/bird-runner/runner.py")
exec(zlib.decompress(base64.b85decode('{packed}')))
BIRD_GATE"""
