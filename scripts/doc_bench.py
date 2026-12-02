"""Bird Documents bench (docs/API.md, docs/measures/api-documents.md).

Runs evals/documents/*.jsonl through the real API route and the real harness (HarnessBackend), with the model's
outputs scripted in each case (offline, CI) or the live model (``--live``, outside the sandbox: BIRD_BASE_URL...).
Reports, per case and in total: exact match per field (extract), share of verified citations, page coverage,
validity before / after the repair turn, usage and credits per task and level.

``--profile before`` runs with the chat's limits (max_result_chars 6000, max_context_chars 24000) instead of the
documents profile, so a change of profile is measured before / after on the same fixed set.

Run: .venv/bin/python scripts/doc_bench.py [--profile before|after] [--json out.json] [--live]
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROFILES = {
    "before": {"allowed_tools": ("read_file",), "max_result_chars": 6000, "max_context_chars": 24000},
    "after": None,  # birds.harness.config.DOCUMENTS_PROFILE as it is
}


def text_pdf(pages: list[str]) -> bytes:
    """A real PDF with a text layer, one ASCII line per page (no PDF library needed)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 9 Tf 20 700 Td ({esc}) Tj ET"
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objs)} 0 R "
                    "/Resources << /Font << /F1 3 0 R >> >> >>")  # fmt: skip
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


class _Tok:
    def apply_chat_template(self, messages, tools=None, **_):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages})


def run_case(case: dict, live: bool) -> dict:
    from fastapi.testclient import TestClient

    from birds.harness.llm import FakeClient
    from birds.web.api_keys import KeyChecker, MemoryKeyStore, key_hash, new_key, prefix_of
    from birds.web.backends import HarnessBackend
    from birds.web.server import build_server_backend, create_app
    from birds.web.settings import Settings
    from birds.web.wallet import MemoryWallet

    if live:
        s = Settings.from_env()
        s.api_enabled, s.api_key_pepper, s.signing = True, "bench", "configured"
        backend = build_server_backend(s)
    else:
        s = Settings(rate_limit=0, signing="configured", signing_secret=b"b" * 32, api_enabled=True,
                     api_key_pepper="bench")  # fmt: skip
        backend = HarnessBackend(FakeClient(list(case["outputs"])), _Tok())
    app = create_app(s, server_backend=backend)
    api = app.state.api
    api.key_store, api.wallet = MemoryKeyStore(beta={"bench"}), MemoryWallet({"bench": 10**6})
    api.checker = KeyChecker(api.key_store, "bench")
    key = new_key()
    api.key_store.issue("bench", key_hash("bench", key), prefix_of(key), "bench", "live", None)
    files = [{"name": f["name"], "data": base64.b64encode(text_pdf(f["pages"])).decode()} for f in case["files"]]
    body = {"files": files, "reasoning": case.get("reasoning", "colibri")}
    if case["task"] == "extract":
        body["schema"] = case["schema"]
    if case["task"] == "ask":
        body["question"] = case["question"]
    with contextlib.redirect_stdout(io.StringIO()), TestClient(app) as c:
        r = c.post(f"/api/v1/documents/{case['task']}", json=body, headers={"Authorization": f"Bearer {key}"})
    out = r.json()
    row = {"id": case["id"], "task": case["task"], "status": r.status_code}
    if r.status_code != 200:
        row["error"] = out.get("error", {}).get("code")
        return row
    docs = out.get("documents") or []
    total = sum(d.get("pages_total") or 0 for d in docs)
    row["coverage"] = round(sum(len(d.get("pages_read") or []) for d in docs) / total, 3) if total else None
    row["usage"] = {k: out["usage"][k] for k in ("input_tokens", "output_tokens")}
    row["credits"], row["level"] = out["credits"]["charged"], out["reasoning"]["level"]
    if case["task"] == "extract":
        exp = case["expected"]
        got = {p: _at(out["data"], p) for p in exp}
        row["exact"] = round(sum(got[p] == v for p, v in exp.items()) / len(exp), 3)
        cites = [c for cs in out["citations"].values() for c in cs]
        row["verified"] = round(sum(c["verified"] for c in cites) / len(cites), 3) if cites else None
        row["valid"], row["repaired"] = out["validation"]["valid"], out["validation"]["repaired"]
        row["unverified"], row["missing"] = out["unverified"], out["missing"]
    elif case["task"] == "ask":
        row["found_ok"] = out["found"] == case["expected_found"]
        row["verified"] = 1.0 if out["citations"] else 0.0
    elif case["task"] == "summarize":
        row["points_ok"] = len(out["key_points"]) == case["expected_points"]
    return row


def _at(doc, ptr: str):
    cur = doc
    for p in ptr.split("/")[1:]:
        cur = (cur or {}).get(p) if isinstance(cur, dict) else None
    return cur


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", choices=sorted(PROFILES), default="after")
    ap.add_argument("--json", help="write the rows and the totals here")
    ap.add_argument("--live", action="store_true", help="the configured model instead of the scripted outputs")
    a = ap.parse_args(argv)
    import birds.harness.config as cfg

    if PROFILES[a.profile] is not None:
        cfg.DOCUMENTS_PROFILE = PROFILES[a.profile]
    cases = [json.loads(line) for f in sorted((ROOT / "evals/documents").glob("*.jsonl"))
             for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]  # fmt: skip
    rows = [run_case(c, a.live) for c in cases]
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    ok = [r for r in rows if r["status"] == 200]
    ext = [r for r in ok if r["task"] == "extract"]
    totals = {
        "profile": a.profile, "cases": len(rows), "answered": len(ok),
        "exact_match": round(sum(r["exact"] for r in ext) / len(ext), 3) if ext else None,
        "valid_first": sum(r["valid"] and not r["repaired"] for r in ext), "repaired": sum(r["repaired"] for r in ext),
        "coverage": round(sum(r["coverage"] for r in ok) / len(ok), 3) if ok else None,
        "ask_found_ok": sum(r.get("found_ok", False) for r in ok if r["task"] == "ask"),
        "credits": sum(r["credits"] for r in ok),
        "mode": "live" if a.live else "scripted",
    }  # fmt: skip
    print(json.dumps(totals, ensure_ascii=False))
    if a.json:
        Path(a.json).write_text(json.dumps({"rows": rows, "totals": totals}, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
