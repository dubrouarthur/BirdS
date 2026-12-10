"""Drive Bird like the web page does: multi-turn conversations, history (memo, chart, drawing), made files, canvas.

The pilot of the live end-to-end battery (docs/measures/e2e-live-2026-12-09.md). It talks only to a local Bird server
(scripts/serve.py --from-env, pointed at the real model), never to a model endpoint itself.

usage: drive.py BATTERY.json OUT.jsonl [--port 9655] [--only id1,id2] [--jobs 3]
"""
import base64, io, json, sys, time, urllib.request, urllib.error, argparse, concurrent.futures as cf, threading

LOCK = threading.Lock()


def fixtures():
    from PIL import Image, ImageDraw
    out = {}
    im = Image.new("RGB", (800, 500), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((40, 40, 760, 460), outline="navy", width=6)
    d.text((60, 200), "Fete du village - samedi 14 juin - 18 h - salle des fetes", fill="black")
    b = io.BytesIO(); im.save(b, "JPEG"); out["affiche.jpg"] = ("image", "image/jpeg", b.getvalue())
    im2 = Image.new("RGB", (1600, 1200), (30, 120, 200))
    ImageDraw.Draw(im2).ellipse((500, 300, 1100, 900), fill=(250, 220, 40))
    b = io.BytesIO(); im2.save(b, "PNG"); out["photo.png"] = ("image", "image/png", b.getvalue())
    csv = "mois,ventes,retours\njanvier,1200,30\nfevrier,1350,42\nmars,980,25\navril,1610,51\nmai,1720,38\njuin,1490,47\n"
    out["ventes.csv"] = ("text", None, csv.encode())
    notes = ("Compte rendu de la reunion du 3 novembre.\nPresents : Paul, Lea, Karim.\n"
             "1. Budget 2027 : enveloppe de 42 000 euros, en hausse de 5 %.\n"
             "2. Le site web sera refait d'ici mars ; Lea pilote.\n3. Prochaine reunion le 12 janvier a 14 h.\n")
    out["notes.txt"] = ("text", None, notes.encode())
    try:
        import openpyxl
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Depenses"
        for r in [["poste", "montant"], ["loyer", 850], ["courses", 420], ["transport", 95], ["loisirs", 130]]:
            ws.append(r)
        b = io.BytesIO(); wb.save(b); out["budget.xlsx"] = ("binary", None, b.getvalue())
    except Exception as e:  # noqa
        print("no xlsx fixture", e)
    out["contrat.pdf"] = ("binary", None, make_pdf([
        [f"Contrat de location - page {p + 1}", "Loyer mensuel : 780 euros. Depot de garantie : 1560 euros.", "Preavis : trois mois."]
        for p in range(3)]))
    return out


FX = None


def make_pdf(pages):
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for lines in pages:
        text = "BT /F1 12 Tf 72 760 Td " + " ".join(f"({l}) Tj 0 -20 Td" for l in lines) + " ET"
        objs.append(f"<< /Length {len(text)} >>\nstream\n{text}\nendstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objs)} 0 R /Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    return out


def doc_text(doc):
    out = []
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("text", "title", "heading", "items", "rows", "sub", "name", "code", "bullets", "label") and isinstance(v, (str, list)):
                    out.append(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
                else:
                    walk(v)
        elif isinstance(x, list):
            for y in x: walk(y)
    walk(doc)
    return " | ".join(out)[:2500]


def post(port, body, timeout=400):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Accept": "text/event-stream"})
    for attempt in range(4):
        try:
            raw = urllib.request.urlopen(req, timeout=timeout).read().decode()
            return [json.loads(l[6:]) for l in raw.split("\n\n") if l.startswith("data: ")]
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:300]
            if e.code in (429, 503) and attempt < 3:
                time.sleep(8 * (attempt + 1)); continue
            return [{"type": "error", "code": f"http_{e.code}", "message": detail}]
        except Exception as e:  # noqa
            if attempt < 2:
                time.sleep(5); continue
            return [{"type": "error", "code": "client", "message": repr(e)[:300]}]


def run_conv(port, conv):
    lang = conv.get("lang", "fr")
    messages, made, canvas, attachments = [], [], None, []
    cid_lang, cid_src = None, None
    turns_out = []
    import uuid
    cid = str(uuid.uuid4())
    for ti, turn in enumerate(conv["turns"]):
        if isinstance(turn, str):
            turn = {"text": turn}
        images = []
        for a in attachments:
            a["fresh"] = False
        for name in turn.get("files", []):
            kind, mime, data = FX[name]
            if kind == "image":
                images.append({"name": name, "url": f"data:{mime};base64," + base64.b64encode(data).decode()})
            elif kind == "text":
                attachments.append({"name": name, "content": data.decode(), "encoding": "text", "fresh": True})
            else:
                attachments.append({"name": name, "content": base64.b64encode(data).decode(), "encoding": "base64", "fresh": True})
        body = {"messages": messages + [{"role": "user", "content": turn["text"]}], "lang": lang,
                "conversation_id": cid, "tz": "Europe/Paris", "agent": conv.get("agent", "auto"),
                "attachments": attachments, "images": images, "temporary": True, "fresh": True}
        if cid_lang:
            body["conv_lang"] = cid_lang
            if cid_src: body["conv_lang_src"] = cid_src
        if made:
            body["made"] = made[-8:]
        if canvas:
            body["canvas"] = canvas
        for k in ("thinking", "reflexion"):
            if k in turn: body[k] = turn[k]
        t0 = time.time()
        ev = post(port, body)
        dt = round(time.time() - t0, 1)
        sent = turn["text"]
        steps, ans, errs, others = [], None, [], {}
        for e in ev:
            ty = e.get("type")
            if ty == "step":
                if e.get("status") != "running":
                    steps.append({k: e.get(k) for k in ("tool", "arguments", "status", "summary", "seconds", "flags", "repairs", "preview")})
            elif ty == "answer":
                ans = e
            elif ty == "error":
                errs.append({k: e.get(k) for k in ("code", "message", "detail")})
            elif ty == "user":
                sent = e.get("content") or sent
                cid_lang = e.get("conv_lang") or cid_lang
                cid_src = e.get("conv_lang_src") or cid_src
            elif ty == "canvas" and e.get("phase") == "final" and isinstance(e.get("doc"), dict):
                same = canvas and canvas.get("aid") == e.get("aid")
                vs = (canvas.get("versions") if same else []) or []
                n = (vs[-1]["n"] + 1) if vs else 1
                canvas = {"aid": e.get("aid"), "version": n, "doc": e["doc"], "open": True,
                          "versions": (vs + [{"n": n, "label": str(e.get("label") or "")[:80]}])[-30:]}
            elif ty == "suggestions":
                others["suggestions"] = e.get("items") or e.get("suggestions") or e
            elif ty in ("delta", "token", "heartbeat", "ping", "thinking", "final", "done", "usage", "status"):
                if ty == "usage":
                    others["usage"] = {k: e.get(k) for k in ("prompt_tokens", "completion_tokens", "seconds", "tool_calls")}
            else:
                others.setdefault("types", []).append(ty)
        rec = {"id": conv["id"], "turn": ti, "user": turn["text"], "files_in": turn.get("files", []), "seconds": dt,
               "steps": steps, "errors": errs, "others": others}
        rec["canvas_text"] = None
        if ans:
            c = ans.get("canvas")
            if isinstance(c, dict) and isinstance(c.get("doc"), dict):
                n = c.get("version") or 1
                canvas = {"aid": c.get("aid"), "version": n, "doc": c["doc"], "open": True,
                          "versions": [{"n": k, "label": ""} for k in range(1, n + 1)][-30:]}
            elif isinstance(c, dict) and canvas and c.get("aid") == canvas.get("aid") and isinstance(c.get("version"), int):
                if canvas["version"] != c["version"]:
                    canvas["version"] = c["version"]
                    canvas["versions"] = [{"n": k, "label": ""} for k in range(1, c["version"] + 1)][-30:]
            ws = ans.get("widgets") or []
            rec.update(answer=ans.get("content") or "", stop=ans.get("stop_reason"),
                       widgets=[{"type": w.get("type"), **{k: w.get(k) for k in ("title", "version", "kind", "label") if w.get(k)}} for w in ws],
                       widgets_raw=json.dumps(ws, ensure_ascii=False)[:1500],
                       charts=[{k: c.get(k) for k in ("title", "type", "columns", "rows", "unit", "version")} for c in ans.get("charts") or []],
                       files=[{"name": f.get("name"), "size": len(f.get("data") or "")} for f in ans.get("files") or []],
                       draft_email=ans.get("draft_email"), fallback=ans.get("fallback"),
                       sources=[s.get("url") for s in ans.get("sources") or []],
                       canvas={k: v for k, v in (ans.get("canvas") or {}).items() if k != "doc"} or None,
                       images=len(ans.get("images") or []), web_images=len(ans.get("web_images") or []),
                       keys=sorted(k for k in ans if ans[k] not in (None, [], "", {})))
            for f in ans.get("files") or []:
                if f.get("data"):
                    made.append({"name": f["name"], "content": f["data"], "turn": 2 * ti + 1})
            for img in images:
                made.append({"name": img["name"], "content": img["url"].split(",", 1)[1], "turn": 2 * ti})
            m = {"role": "assistant", "content": ans.get("content") or ""}
            if ans.get("memo"): m["memo"] = ans["memo"]
            ch = (ans.get("charts") or [None])[0]
            if ch and isinstance(ch.get("columns"), list) and isinstance(ch.get("rows"), list):
                m["chart"] = {"title": ch.get("title"), "type": ch.get("type"), "columns": ch["columns"], "rows": ch["rows"],
                              "unit": ch.get("unit"), "source": ch.get("source"), "colors": ch.get("colors"),
                              "horizontal": True if ch.get("horizontal") is True else None, "version": ch.get("version"),
                              "data_source": None}
            dr = next((w for w in ws if w and w.get("type") == "draw" and w.get("scene")), None)
            if dr:
                m["drawing"] = {"scene": dr["scene"], "version": dr.get("version") or 1, "history": (dr.get("history") or [])[-19:]}
            if ans.get("stop_reason") in ("length", "stopped", "cancelled"):
                m["interrupted"] = True
            if m["content"]:
                messages = messages + [{"role": "user", "content": sent}, m]
        if canvas and (rec.get("canvas") or "canvas" in (others.get("types") or [])):
            rec["canvas_text"] = f"[v{canvas.get('version')}] " + doc_text(canvas["doc"])
        turns_out.append(rec)
        with LOCK:
            print(f"[{conv['id']}#{ti}] {dt}s » {turn['text'][:70]!r}\n    steps={[(s['tool'], s['status']) for s in steps]} widgets={[w['type'] for w in rec.get('widgets', [])]} charts={len(rec.get('charts', []))} files={[f['name'] for f in rec.get('files', [])]} err={errs[:1]}\n    « {(rec.get('answer') or '')[:230]!r}", flush=True)
    return turns_out


def main():
    global FX
    ap = argparse.ArgumentParser()
    ap.add_argument("battery"); ap.add_argument("out")
    ap.add_argument("--port", type=int, default=9655); ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    FX = fixtures()
    convs = json.load(open(a.battery))
    if a.only:
        keep = set(a.only.split(","))
        convs = [c for c in convs if c["id"] in keep]
    with open(a.out, "a") as fh, cf.ThreadPoolExecutor(a.jobs) as ex:
        for recs in ex.map(lambda c: run_conv(a.port, c), convs):
            for r in recs:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            fh.flush()


if __name__ == "__main__":
    main()
