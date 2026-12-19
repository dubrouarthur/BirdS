"""Small pinned development import. Run outside the agent, never in its sandbox."""

import argparse
import base64
import hashlib
import io
import json
import re
import urllib.request
from pathlib import Path
from zipfile import ZipFile

REVISION = "f6af880165628ee53ff3423dd45af20b043c3e23"
URL = ("https://datasets-server.huggingface.co/rows?dataset=baidu-frontier-research%2F"
       "OfficeRL-500&config=default&split=train&offset={}&length=1")
# Zero-based train index -> app, canonical row hash (including prompt and private metadata), seed hash.
PINS = {
    3: ("Word", "61e7f714cf1c11e7e7df7d07b7e36f81d9802e872673460baa11a97cf4505ac6",
        "c55c3ced62a2269effa93a93f4cd978b0349b2c4951b02294262be962be959df"),
    4: ("PPT", "72002562d9f2980a75dd89dc336e5058baf816ca1821a3fe178f711300a810f4",
        "1420049378997c3b94d72fd69a6e91122727f9ccc46824aa0abf2f769773f700"),
    5: ("PPT", "5a2617c60d6eee02bcf9b4b4b38b45eebf02153a9f82ccac2415917606f1efab",
        "6e0a24c8ed61b336e655f38539e74942f8a943ee7e96516be111af712938d7de"),
    12: ("Word", "8417aac5de3e181c9e579711865782fe7a456122eb66d91701bc0aedd305d16f",
         "3f16807e829ce5204ed8f191b8a6cab002cdd1663a84900a1b72d8b82f1c29f8"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_seed(name, encoded, app, expected):
    suffix, main = {"Word": ("docx", "word/document.xml"), "PPT": ("pptx", "ppt/presentation.xml")}[app]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,90}[.]" + suffix, name):
        raise ValueError("Unsafe target or unexpected format")
    if not isinstance(encoded, str) or not 1 <= len(encoded) <= 100_000:
        raise ValueError("Invalid seed size")
    data = base64.b64decode(encoded, validate=True)
    if base64.b64encode(data).decode("ascii") != encoded or digest(data) != expected:
        raise ValueError("Seed mismatch")
    with ZipFile(io.BytesIO(data)) as package:
        parts = package.infolist()
        names = set(package.namelist())
        if (len(parts) != len(names) or len(parts) > 160 or sum(p.file_size for p in parts) > 2_000_000
                or not {main, "[Content_Types].xml", "_rels/.rels"} <= names):
            raise ValueError("Unexpected Office package")
        for p in parts:
            if (p.flag_bits & 1 or "\\" in p.filename or set(p.filename.split("/")) & {"", "..", "."}
                    or p.filename.lower().endswith((".exe", "vbaproject.bin"))):
                raise ValueError("Unsafe package member")
        if package.testzip():
            raise ValueError("Corrupt seed")
    return data


def verify(index, revision, response):
    app, row_hash, seed_hash = PINS[index]
    if revision != REVISION or len(response) > 120_000:
        raise ValueError("Unexpected dataset revision or response size")
    item, = json.loads(response)["rows"]
    row = item["row"]
    if item["row_idx"] != index or item["truncated_cells"] != []:
        raise ValueError("Unexpected or truncated training row")
    canonical = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    if digest(canonical) != row_hash:
        raise ValueError("Training row digest mismatch")
    task = row["extra_info"]["tools_kwargs"]["task"]
    meta = task["metadata"]
    message, = row["prompt"]
    seed, = meta["seed_files"]
    if (meta["app"] != app or message["role"] != "user" or task["prompt"] != row["prompt"]
            or meta["target_name"] != seed["name"] or not message["content"].strip()):
        raise ValueError("Unexpected training schema")
    return meta, validate_seed(seed["name"], seed["content_b64"], app, seed_hash), message["content"]


def fetch(index):
    """Trusted side only. Metadata is private and is never serialised by the importer."""
    if index not in PINS:
        raise ValueError("Not a development row")
    with urllib.request.urlopen(URL.format(index), timeout=20) as reply:
        return verify(index, reply.headers.get("X-Revision"), reply.read(120_001))


def prepare():
    # Allowlist the two public inputs. Never serialise the response, metadata or judge.
    tasks = {}
    for index in PINS:
        meta, seed, prompt = fetch(index)
        tasks[f"train-{index:03d}"] = (meta["target_name"], seed, prompt)
    return tasks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="new directory, omit for in-memory verification only")
    output = parser.parse_args().output
    tasks = prepare()
    if output:
        output.mkdir(mode=0o700, exist_ok=False)
    for label, (name, data, prompt) in tasks.items():
        if output:
            case = output / label
            workspace = case / "workspace"
            workspace.mkdir(parents=True)
            (workspace / name).write_bytes(data)
            (case / "instruction.txt").write_bytes(prompt.encode("utf-8"))
        print(label, name, len(data), digest(data))


if __name__ == "__main__":
    main()
