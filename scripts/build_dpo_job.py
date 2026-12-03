"""Build the self-contained DPO job: jobs/bird_dpo.py with the `birds` package and jobs/bird_job.py embedded.

  python scripts/build_dpo_job.py            # writes dist/bird_dpo.py
"""

import base64
import io
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted((ROOT / "birds").rglob("*.py")):
        z.write(f, f.relative_to(ROOT))
    z.write(ROOT / "jobs" / "bird_job.py", "bird_job.py")
src = (ROOT / "jobs" / "bird_dpo.py").read_text(encoding="utf-8")
marker = 'PAYLOAD = ""'
assert src.count(marker) == 1
out = ROOT / "dist" / "bird_dpo.py"
out.parent.mkdir(exist_ok=True)
out.write_text(src.replace(marker, f'PAYLOAD = "{base64.b64encode(buf.getvalue()).decode()}"', 1), encoding="utf-8")
print(f"wrote {out} ({out.stat().st_size // 1024} KiB)")
