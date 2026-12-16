"""Bring the known old browser checker up to date at the first boot of a fresh Atelier VM.

One command with the usual boot and relay. No external download, per-session code or service restart.
The provider accepts 15k commands but not 34k (scripts/atelier_golden.py). Send only changed lines.
Remove this migration once all golden images have the new pilot. Never downgrade other images.
"""
from __future__ import annotations

import base64
import json
import lzma
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

CHECKER = Path(__file__).resolve().parents[2] / "deploy/runner/check_page.cjs"
OLD = "83cabc3cb85dcfaabc6b67f63d192d982956561376e193730b53e84bc2c67192"
PREVIOUS = "2d31b0f3e2c3a587b00a8e51a59adc5c2651eda63896d3d61d6358145a41e31b"
GEOMETRY = "986c1c1f372c0af25d881cb3af4a85f4ee1c6a4c29a7661647d1385b3af0f2e6"
NEW = "6d8f3a443fd3fbdfe8e318da2c59b8da548d786576c48fe4812afcb1b5f8210b"
PROBE = "a84bbe111e554a5166e656cb95d322d6e85f30dbde3f84fe64dd19641ce52c90"

# (old start, new start, length), zero-based. Regenerate from the pinned checkers:
# [tuple(m) for m in SequenceMatcher(None, old.splitlines(True), new.splitlines(True),
#                                    autojunk=False).get_matching_blocks() if m.size >= 2]
# git show 42746d28dd65:deploy/runner/check_page.cjs
_COPY = (
    (0, 0, 6), (7, 7, 10), (17, 19, 5), (22, 26, 5), (27, 32, 6),
    (33, 41, 7), (41, 56, 87), (131, 146, 15), (147, 162, 4), (158, 179, 5),
    (165, 186, 3), (185, 190, 2), (188, 193, 28), (216, 222, 2), (221, 320, 2),
    (225, 328, 2), (227, 331, 4), (237, 344, 2), (245, 353, 6), (252, 361, 20),
    (273, 382, 20), (293, 479, 65), (359, 556, 13), (376, 574, 21), (412, 620, 2),
    (414, 623, 2), (417, 629, 3), (422, 653, 11), (434, 666, 21), (456, 691, 5),
    (466, 726, 14), (481, 740, 33), (514, 775, 14), (529, 791, 27), (556, 820, 15),
    (573, 837, 7), (582, 847, 4), (587, 852, 6), (601, 863, 8), (612, 873, 3),
    (616, 907, 5), (621, 919, 5),
)
# git show f40cd064d5fd:deploy/runner/check_page.cjs
_PREVIOUS_COPY = (
    (0, 0, 221), (221, 222, 2), (226, 318, 12), (238, 331, 28), (267, 361, 563),
)
# git show 6179eeee:deploy/runner/check_page.cjs
_GEOMETRY_COPY = (
    (0, 0, 221), (221, 222, 2), (224, 227, 51), (277, 312, 47), (325, 361, 563),
)


@lru_cache(maxsize=1)
def prepare(start: str) -> str:
    """Use the same checker in the preview tool and /v1/check-page. Pin both hashes before replacing."""
    try:
        target = CHECKER.read_bytes()
    except FileNotFoundError:
        # A minimal distribution without the web driver keeps the image as installed.
        return start
    if sha256(target).hexdigest() != NEW:
        return start
    lines = target.decode().splitlines(True)
    patches = {}
    for digest, ranges in ((OLD, _COPY), (PREVIOUS, _PREVIOUS_COPY), (GEOMETRY, _GEOMETRY_COPY)):
        parts = []
        pos = 0
        for old, new, count in ranges:
            parts.extend(("".join(lines[pos:new]), (old, old + count)))
            pos = new + count
        parts.append("".join(lines[pos:]))
        patches[digest] = parts
    raw = json.dumps(patches, separators=(",", ":"), ensure_ascii=False).encode()
    encoded = base64.b85encode(lzma.compress(raw)).decode()
    return f"""/usr/bin/python3 -I - <<'BIRD_BROWSER' || exit 1
import base64, json, lzma
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

path = Path('/opt/bird-runner/check_page.cjs')
probe = path.with_name('page_probe.cjs')
if not path.is_file() or path.is_symlink() or not probe.is_file() or probe.is_symlink():
    raise SystemExit(0)
raw = path.read_bytes()
if sha256(probe.read_bytes()).hexdigest() != '{PROBE}':
    raise SystemExit(0)
lines = raw.splitlines(True)
parts = json.loads(lzma.decompress(base64.b85decode('{encoded}'))).get(sha256(raw).hexdigest())
if not parts:
    raise SystemExit(0)
out = b''.join(p.encode() if isinstance(p,str) else b''.join(lines[p[0]:p[1]]) for p in parts)
if sha256(out).hexdigest() != '{NEW}':
    raise SystemExit('unexpected browser checker revision')
with NamedTemporaryFile(dir=path.parent, delete=False) as f:
    f.write(out)
tmp = Path(f.name)
tmp.chmod(path.stat().st_mode & 0o777)
tmp.replace(path)
BIRD_BROWSER
""" + start
